"""A real disjunction requires one verified option, not two."""
import os
import unittest
from unittest.mock import patch

from knowledge_recognition import recognize
from knowledge_cognition import plan_query, _synthesize_facets
from cognitive_evidence_bridge import typed_review

PERSON, EVENT = "topic:15", "topic:12"
ENTITY = "dst:da-nang"


def rows(topics):
    return {(ENTITY, t): [{"entity_id": ENTITY, "topic_id": t, "knowledge_id": f"qa:{t}",
                            "revision": 1, "value": f"Dữ kiện kiểm thử {t}.", "status": "VERIFIED",
                            "sources": ["https://example.org/qa"],
                            "provenance": [{"url": "https://example.org/qa", "source": "QA", "locator": "fixture"}]}]
            for t in topics}


class HistoricalChoiceTest(unittest.TestCase):
    def render(self, query, topics):
        plan = plan_query(query, recognize(query), "HISTORY", typed_view=(set(), {}))
        self.assertEqual({j["facet"] for j in plan["jobs"]}, {PERSON, EVENT})
        with patch.dict(os.environ, {"HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            return _synthesize_facets(plan, rows(topics), allow_catalog=False)

    def test_either_verified_option_satisfies_explicit_or(self):
        for query in ("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?",
                      "nhung nhan vat hoac su kien lich su nao gan voi da nang",
                      "Sự kiện lịch sử hay nhân vật nào ở Đà Nẵng?"):
            for topic in (PERSON, EVENT):
                with self.subTest(query=query, topic=topic):
                    result = self.render(query, (topic,))
                    self.assertEqual(result["data_status"], "VERIFIED")
                    self.assertEqual(typed_review(result)["status"], "TRACEABLE_SCOPE")
                    self.assertEqual({e["claim_key"] for e in result["knowledge_evidence"]}, {topic})
                    self.assertNotIn("chưa đủ thông tin về", result["answer"])

    def test_and_requires_both(self):
        r = self.render("Những nhân vật và sự kiện lịch sử nào gắn với Đà Nẵng?", (EVENT,))
        self.assertEqual(r["data_status"], "PARTIAL")
        self.assertEqual(typed_review(r)["status"], "NEEDS_REVIEW")

    def test_no_evidence_is_unknown_both_alternatives_remain_open(self):
        r = self.render("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?", ())
        self.assertEqual(r["data_status"], "UNKNOWN")
        self.assertFalse(r["cognition"]["complete"])
        self.assertEqual({x["topic_id"] for x in r["cognition"]["coverage"]}, {PERSON, EVENT})

    def test_both_available_can_be_rendered(self):
        r = self.render("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?", (PERSON, EVENT))
        self.assertEqual(r["data_status"], "VERIFIED")
        self.assertEqual(typed_review(r)["status"], "TRACEABLE_SCOPE")
        self.assertEqual(len(r["knowledge_evidence"]), 2)
