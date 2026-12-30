"""Qualified explanation requests must not fall through to generic assertions."""
import unittest
from unittest.mock import patch
from knowledge_recognition import recognize, normalize
from knowledge_cognition import plan_query, _synthesize_facets

PLACES = ("Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Hạ Long", "Đà Lạt",
          "Thành phố Hồ Chí Minh", "Quảng Ngãi")

class ArchitectureFocusGapScopeTests(unittest.TestCase):
    def plan(self, q, primary="ARCHITECTURE", typed=()):
        return plan_query(q, recognize(q), primary, typed_view=(set(typed), {}))

    def test_missing_typed_subject_preserves_qualified_topic(self):
        with patch("knowledge_cognition.shared_knowledge_authority", return_value=True):
            for place in PLACES:
                for query in (
                    f"Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm tại {place}?",
                    f"Điểm kiến trúc nào ở {place} hay nhầm?",
                ):
                    for q in (query, normalize(query, fold=True)):
                        with self.subTest(q=q):
                            p = self.plan(q)
                            self.assertIsNotNone(p)
                            self.assertEqual(p["topics"], ["topic:27"])
                            self.assertTrue(p["shared_qualified_gap_scope"])
                            self.assertTrue(p["response_focus_gap"])
                            self.assertTrue(p["jobs"][0]["strict"])
                            r = _synthesize_facets(p, {}, allow_catalog=True)
                            self.assertEqual(r["data_status"], "UNKNOWN")
                            self.assertFalse(r["knowledge_evidence"])
                            self.assertFalse(r["cognition"]["complete"])

    def test_reviewed_background_is_not_promoted_into_explanation(self):
        q = "Những chi tiết kiến trúc nào dễ bị hiểu sai tại Huế?"
        eid = "dst:hue"
        row = {"knowledge_id": "qa:focus-fixture", "entity_id": eid, "topic_id": "topic:27",
               "value": "Mô hình kiến trúc giả lập để kiểm tra.",
               "status": "VERIFIED", "sources": ["https://example.org/qa"],
               "provenance": [{"url": "https://example.org/qa", "source": "QA", "locator": "fixture"}],
               "revision": 1}
        with patch("knowledge_cognition.shared_knowledge_authority", return_value=True):
            p = self.plan(q, typed=(eid,))
            self.assertTrue(p["response_focus_gap"])
            with patch("knowledge_sync_engine.confirm_cognition_selection", return_value=True):
                result = _synthesize_facets(p, {(eid, "topic:27"): [row]}, allow_catalog=False)
            self.assertEqual(result["data_status"], "PARTIAL")
            self.assertFalse(result["cognition"]["complete"])
            self.assertEqual(len(result["knowledge_evidence"]), 1)
            self.assertIn(row["value"], result["answer"])

    def test_other_topics_and_operational_requests_not_forced(self):
        with patch("knowledge_cognition.shared_knowledge_authority", return_value=True):
            self.assertIsNone(self.plan("Kiến trúc tại Huế có giá vé bao nhiêu?", primary="PRICE"))
            self.assertIsNone(self.plan("Những điều dễ hiểu sai về ẩm thực Huế?", primary="FOOD"))
        with patch("knowledge_cognition.shared_knowledge_authority", return_value=False):
            self.assertIsNone(self.plan("Những chi tiết kiến trúc nào dễ bị hiểu sai tại Huế?"))
