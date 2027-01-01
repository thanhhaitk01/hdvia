"""Fictional data exercises approved cross-entity context and strict holds."""
import os
from unittest import TestCase
from unittest.mock import patch

from guide_structure import guide_delivery_review
from knowledge_cognition import plan_query, synthesize
from knowledge_recognition import recognize


CITY = ("dst:hoi-an", "Hội An")
SITE = ("rec:a88e364283ff0feb5bd6", "Phố cổ Hội An")


def row(pair, topic, value, url="https://example.org/history"):
    eid, name = pair
    overview = topic == "overview"
    return dict(knowledge_id="whc:unesco-948:overview" if overview else "qa:" + topic,
                revision=2, entity=name, entity_id=eid, topic_id=topic,
                domain="DESTINATION" if overview else "HISTORY", value=value,
                status="VERIFIED", publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                sources=[url], provenance=[dict(url=url, source="QA", status="VERIFIED",
                    locator="QA", revision=2, topic_id=topic, entity_id=eid, accessed_at="2026-12-22")])


class HistoricalContextTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0",
                          "HDVIA_ANSWER_RECOVERY": "1", "HDVIA_TASK_CHECKPOINT_BACKEND": "file"}))
        self.anchor = row(CITY, "topic:09", "Năm 1719, tư liệu mẫu ghi tên một cây cầu ở Hội An.")
        self.site = row(SITE, "overview", "Từ thế kỷ XV đến XIX, Hội An là một cảng trong ví dụ.",
                        "https://whc.unesco.org/en/list/948")
        self.event = row(CITY, "topic:12", "Đầu thế kỷ XVII, Hội An có hai phố trong ví dụ.")
        self.index = {(r["entity_id"], r["topic_id"]): [r] for r in (self.anchor, self.event, self.site)}
        self.enterContext(patch("knowledge_cognition._typed_index", return_value=({CITY[0], SITE[0]}, self.index)))
        self.shared = self.enterContext(patch("knowledge_cognition.shared_knowledge_authority", return_value=True))

    def ask(self, q="Lịch sử Hội An", primary="HISTORY"):
        plan = plan_query(q, recognize(q), primary)
        return synthesize(plan)

    def test_links_keep_actual_identity_and_do_not_buy_coverage(self):
        for q in ("Lịch sử Hội An", "Lich su Hoi An", "Giới thiệu lịch sử của Hội An"):
            result = self.ask(q)
            self.assertEqual(result["answer"], "\n\n".join(r["value"] for r in (self.site, self.event, self.anchor)))
            self.assertEqual(result["cognition"]["total"], 1)
            self.assertEqual(result["cognition"]["topics"], ["topic:09"])
            for e, r in zip(result["knowledge_evidence"], (self.site, self.event, self.anchor), strict=True):
                self.assertEqual((e["entity_id"], e["claim_key"]), (r["entity_id"], r["topic_id"]))
                self.assertEqual(e["source_urls"], r["sources"])
                self.assertEqual(e["claim_revisions"], [{"knowledge_id": r["knowledge_id"], "revision": 2}])

    def test_no_confusion_with_narrow_questions_or_unrelated_entities(self):
        for q in ("Lịch sử Hội An năm 1719", "Lịch sử Huế", "Lịch sử Phố cổ Hội An",
                  "Lịch sử Hội An và ẩm thực", "Lịch sử Chùa Cầu ở Hội An"):
            plan = plan_query(q, recognize(q), "HISTORY")
            self.assertFalse(any(j.get("broad_history") for j in (plan or {}).get("jobs", ())
                                 if j["entity"]["entity_id"] == CITY[0]), q)
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1"}):
            self.assertNotIn(self.site["value"], self.ask()["answer"])
        self.shared.return_value = False
        self.assertNotIn(self.site["value"], self.ask()["answer"])

    def test_unconfirmed_or_ambiguous_context_never_passes(self):
        for delta in ({"entity": "Đà Nẵng"}, {"entity_id": "dst:other"}, {"status": "REVOKED"},
                      {"provenance": []}, {"publication_authorized": False}, {"revision": 3},
                      {"synthetic": True}, {"knowledge_id": "whc:unesco-000:overview"},
                      {"related_entity_id": "dst:other"}, {"value": "Thông tin không có mốc."}):
            self.index[SITE[0], "overview"] = [{**self.site, **delta}]
            self.assertNotIn("overview", self.ask()["cognition"].get("additional_context_topics", []), delta)
        self.index[SITE[0], "overview"] = [self.site, self.site]
        self.index[CITY[0], "topic:12"] = [self.event, self.event]
        self.assertEqual(len(self.ask()["knowledge_evidence"]), 1)
        self.index[SITE[0], "overview"] = [self.site]
        with patch("knowledge_sync_engine.confirm_cognition_selection", side_effect=lambda eid, *args: eid == CITY[0]):
            self.assertEqual(len(self.ask()["knowledge_evidence"]), 1)
        del self.index[CITY[0], "topic:09"]
        self.assertFalse(self.ask()["knowledge_evidence"])

    def test_longform_keeps_trace_and_no_duration_padding(self):
        q = "Viết lời thuyết minh 30 phút về lịch sử Hội An."
        result = self.ask(q, "GUIDE_SCRIPT")
        report = result["cognition"]["guide_quality"]
        self.assertEqual(report["duration_target"]["state"], "BELOW_TARGET")
        self.assertEqual(report["fact_count"], 3)
        audit = guide_delivery_review(q, ["script"], result)
        self.assertEqual(audit["gaps"], ["DURATION_NOT_CONFIRMED"])
        self.assertEqual(audit["source_coverage"]["matched_claim_ids"], 3)
        self.assertEqual(result["data_status"], "PARTIAL")
