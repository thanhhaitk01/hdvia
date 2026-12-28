"""Historical disjunction uses the admitted event scope; AND keeps both."""
import os
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from knowledge_recognition import recognize
from knowledge_cognition import plan_query, _synthesize_facets
from cognitive_evidence_bridge import typed_review

PERSON, EVENT = "topic:15", "topic:12"
ENTITY = "dst:da-nang"


def rows(topics):
    return {(ENTITY, t): [{"entity_id": ENTITY, "entity": "Đà Nẵng", "topic_id": t, "knowledge_id": f"qa:{t}",
                            "revision": 1, "value": f"Dữ kiện kiểm thử {t}.", "status": "VERIFIED",
                            "sources": ["https://example.org/qa"],
                            "provenance": [{"url": "https://example.org/qa", "source": "QA", "locator": "fixture"}]}]
            for t in topics}


class HistoricalChoiceTest(unittest.TestCase):
    def render(self, query, topics):
        plan = plan_query(query, recognize(query), "HISTORY", typed_view=(set(), {}))
        self.assertEqual({j["facet"] for j in plan["jobs"]},
                         {EVENT} if plan["historical_choice_scope"] else {PERSON, EVENT})
        with patch.dict(os.environ, {"HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            return _synthesize_facets(plan, rows(topics), allow_catalog=False)

    def test_approved_event_option_satisfies_explicit_or(self):
        for query in ("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?",
                      "nhung nhan vat hoac su kien lich su nao gan voi da nang",
                      "Sự kiện lịch sử hay nhân vật nào ở Đà Nẵng?"):
            with self.subTest(query=query):
                result = self.render(query, (EVENT,))
                self.assertEqual(result["data_status"], "VERIFIED")
                self.assertEqual(typed_review(result)["status"], "TRACEABLE_SCOPE")
                self.assertEqual({e["claim_key"] for e in result["knowledge_evidence"]}, {EVENT})
                self.assertEqual(result["cognition"]["alternative_scope"]["selected_topic"], EVENT)
                self.assertNotIn("chưa đủ thông tin về", result["answer"])

    def test_original_independent_evidence_assessor_accepts_event_scope(self):
        from qa.evidence_assessment import assess_evidence
        q = "Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?"
        claims = {row["knowledge_id"]: row for group in rows((EVENT,)).values() for row in group}
        result = self.render(q, (EVENT,))
        result.update(intent="HISTORY", subjects=[{"entity_id": ENTITY, "name": "Đà Nẵng"}])
        # Inject only the synthetic authoritative snapshot, not assessor logic.
        with patch("qa.frozen_answer_scope.review_claims", return_value=claims):
            self.assertIsNone(assess_evidence(q, "HISTORY", result, "STABLE_KNOWLEDGE",
                                             datetime.now(timezone.utc)))

    def test_person_only_does_not_falsely_satisfy_event_contract(self):
        result = self.render("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?", (PERSON,))
        self.assertEqual(result["data_status"], "UNKNOWN")
        self.assertFalse(result["cognition"]["complete"])

    def test_and_requires_both(self):
        r = self.render("Những nhân vật và sự kiện lịch sử nào gắn với Đà Nẵng?", (EVENT,))
        self.assertEqual(r["data_status"], "PARTIAL")
        self.assertEqual(typed_review(r)["status"], "NEEDS_REVIEW")

    def test_no_evidence_is_unknown_event_remains_open(self):
        r = self.render("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?", ())
        self.assertEqual(r["data_status"], "UNKNOWN")
        self.assertFalse(r["cognition"]["complete"])
        self.assertEqual({x["topic_id"] for x in r["cognition"]["coverage"]}, {EVENT})

    def test_both_available_selects_only_admitted_event(self):
        r = self.render("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?", (PERSON, EVENT))
        self.assertEqual(r["data_status"], "VERIFIED")
        self.assertEqual(typed_review(r)["status"], "TRACEABLE_SCOPE")
        self.assertEqual(len(r["knowledge_evidence"]), 1)
