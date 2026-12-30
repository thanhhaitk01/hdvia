"""National coverage checks and a complete Flask display round trip."""
import unittest
import unicodedata
from unittest.mock import patch

from answer_photos import CATALOGUE, illustrate, request_subject, reference_answer
from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import recognize
from qa.answer_photo_audit import audit


class NationalPhotos(unittest.TestCase):
    def test_national_asset_index_and_duplicate_review(self):
        review = audit()
        self.assertEqual(review["units_checked"], 34)
        self.assertFalse(review["missing_codes"])
        self.assertFalse(review["review"])
        self.assertFalse(review["publication_authorized"])
        self.assertEqual(review["renditions"], len(CATALOGUE))
        self.assertGreaterEqual(review["pairs"], 561)

    def test_engine_returns_exact_landmark_for_both_spellings(self):
        engine = ConversationIntelligenceEngine()
        for p in CATALOGUE:
            for form in ("NFD", "NFC"):
                q = unicodedata.normalize(form, "Cho xem ảnh " + p.name)
                with self.subTest(q=q, form=form):
                    r = engine.answer(q, allow_inline_research=False)
                    display, images = illustrate(q, r)
                    self.assertEqual(display["data_status"], "REFERENCE")
                    self.assertEqual(display["knowledge_evidence"], [])
                    self.assertEqual([i["asset_sha256"] for i in images], [p.asset_sha256])
                    self.assertEqual(images[0]["entity_id"], p.entity_id)

    def test_no_reuse_on_conflict_or_post_resolution_hold(self):
        p = CATALOGUE[0]
        q = "Cho xem ảnh " + p.name
        subject = request_subject(q, recognize)
        for conflict in ({"ambiguities": ["two"]}, {"entities": [{"name": p.name, "entity_id": "different"}]},
                         {"entities": [subject, subject]},
                         {"entities": [dict(subject, recognition_status="PENDING_OFFICIAL_RECONCILIATION")]}):
            self.assertIsNone(request_subject(q, lambda _: conflict))
        r = reference_answer(q, subject)
        with patch("answer_photos._available", return_value=False):
            display, images = illustrate(q, r)
        self.assertEqual(images, [])
        self.assertEqual(display["data_status"], "UNKNOWN")
        self.assertNotIn(p.caption, display["answer"])

    def test_no_picture_when_user_requests_current_conditions_or_multiple_places(self):
        for p in CATALOGUE:
            for pattern in ("Thời tiết tại {}", "Cho xem ảnh mới nhất {}", "Ảnh {} và Cầu Vàng",
                            "Ảnh {} hôm nay", "Đừng gửi ảnh {}", "Video {}"):
                self.assertIsNone(request_subject(pattern.format(p.name), recognize))

    def test_flask_integration_does_not_start_a_journey(self):
        import app as web
        with web.app.test_request_context("/"), patch.object(
                web, "_safe_journey_analyze", side_effect=AssertionError("unexpected journey")):
            for p in CATALOGUE:
                with self.subTest(subject=p.name):
                    q = "Cho xem ảnh " + p.name
                    result, error = web._ai_query_analyze(q, chat_context={})
                    self.assertFalse(error)
                    out = web._conversation_reply(q, result, None, "", False).get_json()
                    self.assertEqual(out["answer_basis"]["data_status"], "REFERENCE")
                    self.assertEqual([i["entity_id"] for i in out["answer_illustrations"]], [p.entity_id])
                    self.assertFalse(out["result"].get("days"))
