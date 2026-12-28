"""Independent diagnostics do not award scores or widen publication scope."""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from qa.retrieval_diagnostics import diagnose_topics, diagnose, inventory_context

NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)
EID = "dst:hue"
BASE = {"knowledge_id": "qa:position", "revision": 1, "entity_id": EID,
        "topic_id": "topic:01", "status": "VERIFIED", "domain": "GEOGRAPHY",
        "publication_authorized": True, "publication_status": "APPROVED_FOR_PUBLICATION",
        "sources": ["https://example.invalid/geo"],
        "provenance": [{"url": "https://example.invalid/geo", "source": "QA", "locator": "fixture"}]}
AUDIT = {"topics": [], "reasons": [], "state": "INCOMPLETE"}

class ScopeProbeDiagnosticsTest(unittest.TestCase):
    def test_specialist_questions_no_longer_have_no_probe(self):
        for q, t in (
            ("Những câu hỏi du khách thường hỏi về Huế và cách HDV giải thích chính xác là gì?", "topic:36/site_interpretation"),
            ("Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm tại Huế?", "topic:27"),
            ("Các địa danh/POI quan trọng lân cận Huế là gì?", "topic:01"),
        ):
            with self.subTest(q=q):
                self.assertIn(t, diagnose_topics(q, ()))

    def test_optional_architecture_not_mandatory_and_negation_preserved(self):
        self.assertNotIn("topic:27", diagnose_topics("Đặc điểm kiến trúc hoặc cảnh quan nổi bật của Huế là gì?", ()))
        self.assertNotIn("topic:27", diagnose_topics("Không hỏi chi tiết kiến trúc của Huế.", ()))
        d = diagnose("Đặc điểm kiến trúc hoặc cảnh quan nổi bật của Huế là gì?",
                     "STABLE_KNOWLEDGE", AUDIT, [], NOW)
        self.assertEqual(d["alternative_scope_hint"], "ARCHITECTURE_OR_LANDSCAPE_REVIEW")
        self.assertNotEqual(d["stage"], "NO_CANDIDATE")

    def test_location_fact_does_not_fill_nearby_relation_probe(self):
        q = "Các địa danh/POI quan trọng lân cận Huế là gì?"
        with patch("qa.frozen_answer_scope.stopped_review_enabled", return_value=True), patch("qa.frozen_answer_scope.review_claims", return_value={"qa:position": BASE}), inventory_context():
            d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [], NOW)
            self.assertEqual(d["availability"], "OBSERVED")
            self.assertEqual(d["pairs_present"], 0)
            self.assertEqual(d["stage"], "NO_CANDIDATE")
        relation = dict(BASE, knowledge_id="qa:nearby", claim_scope="NEARBY_POI_RELATION", related_entity_id="dst:da-nang", as_of="2026-12-01", provenance=[{**BASE["provenance"][0], "related_entity_id": "dst:da-nang"}])
        with patch("qa.frozen_answer_scope.stopped_review_enabled", return_value=True), patch("qa.frozen_answer_scope.review_claims", return_value={"qa:nearby": relation}), inventory_context():
            d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [{"entity_id": EID, "claim_key": "topic:01"}], NOW)
            self.assertEqual(d["pairs_present"], 1)
            self.assertEqual(d["pairs_shown"], 0)
            self.assertEqual(d["stage"], "CANDIDATE_NOT_SHOWN")
            d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [{"entity_id": EID, "claim_key": "topic:01", "related_entity_id": "dst:da-nang", "as_of": "2026-12-01"}], NOW)
            self.assertEqual(d["pairs_shown"], 1)

    def test_nearby_requires_valid_date_distinct_place_and_approval(self):
        q = "Các địa danh/POI quan trọng lân cận Huế là gì?"
        relation = dict(BASE, claim_scope="NEARBY_POI_RELATION",
                        related_entity_id="dst:da-nang", as_of="2026-12-01",
                        provenance=[{**BASE["provenance"][0], "related_entity_id": "dst:da-nang"}])
        for change in ({"as_of": "2027-01-01"}, {"as_of": "20261201"},
                       {"related_entity_id": ""}, {"related_entity_id": EID},
                       {"publication_authorized": False}, {"domain": "CULTURE"}):
            with self.subTest(change=change), patch("qa.frozen_answer_scope.stopped_review_enabled", return_value=True), patch("qa.frozen_answer_scope.review_claims", return_value={"qa:nearby": dict(relation, **change)}), inventory_context():
                self.assertEqual(diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [], NOW)["pairs_present"], 0)

    def test_without_snapshot_never_attributes_missing_content(self):
        q = "Các địa danh/POI quan trọng lân cận Huế là gì?"
        d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [], NOW)
        self.assertEqual(d["availability"], "NO_SNAPSHOT")
        self.assertNotEqual(d["stage"], "NO_CANDIDATE")


class NearbyNameRecognitionTest(unittest.TestCase):
    def test_source_reviewed_names_are_recognition_only_not_other_places(self):
        from knowledge_recognition import recognize
        names = {
            "Bãi biển An Bàng": "poi:an-bang-beach-hoi-an",
            "Làng gốm Bát Tràng": "poi:bat-trang-pottery-village",
            "Đảo Tuần Châu": "poi:tuan-chau-island",
            "Hồ Tuyền Lâm": "poi:tuyen-lam-lake",
            "Khu du lịch sinh thái Bình Quới": "poi:binh-quoi-eco-tourism",
            "Núi Thiên Ấn": "poi:thien-an-mountain-quang-ngai",
        }
        for name, eid in names.items():
            with self.subTest(name=name):
                result = recognize(name)
                self.assertFalse(result["ambiguities"])
                self.assertEqual([(row["entity_id"], row["name"], row["recognition_status"])
                                  for row in result["entities"]], [(eid, name, "NAME_REFERENCE")])
                self.assertTrue(result["entities"][0]["is_geographic"])
                self.assertNotIn("catalog", result["entities"][0])
