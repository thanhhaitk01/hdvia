"""An island name inside a ritual title must not displace a culture request."""
from datetime import date
import unittest
from unittest.mock import patch

from conversation_engine import ConversationIntelligenceEngine
from festival_outcomes import ritual_title_only
from knowledge_recognition import recognize, normalize

GUIDE = ("Khi dẫn đoàn ở Lý Sơn, tôi nên giải thích Lễ Khao lề thế lính Hoàng Sa "
         "tưởng nhớ ai? Nêu một nghi thức và dẫn nguồn cụ thể.")
TITLE = "Lễ Khao lề thế lính Hoàng Sa"
URL = "https://example.invalid/ritual-source"


class RitualScopeTests(unittest.TestCase):
    def setUp(self):
        self.engine = ConversationIntelligenceEngine()

    def answer(self, q):
        return self.engine.answer(q, allow_inline_research=False)

    def test_only_the_title_is_an_island_reference(self):
        for q in (GUIDE, normalize(GUIDE, fold=True), f"{TITLE} tại đảo Lý Sơn tưởng niệm những ai?",
                  f"Ở Lý Sơn, {TITLE} nhằm tưởng nhớ ai?"):
            with self.subTest(q=q), patch("conversation_engine._published_cognition_enabled", return_value=False), \
                    patch("knowledge_layer.load_typed_claims") as read:
                result = self.answer(q)
                self.assertEqual(result["intent"], "FESTIVAL")
                self.assertIn("FESTIVAL", result["intents"])
                self.assertEqual(result["query_contract"]["primary"], "FESTIVAL")
                self.assertEqual(result["data_status"], "UNKNOWN")
                self.assertIn("tưởng nhớ", result["answer"])
                self.assertNotIn("lập trường", result["answer"])
                self.assertFalse(result["knowledge_evidence"] or result["sources"])
                if "nghi" in q.lower():
                    self.assertIn("nghi thức", result["answer_scope_gaps"])
                read.assert_not_called()

    def test_explicit_territorial_and_mixed_requests(self):
        for q in ("Hoàng Sa thuộc nước nào?", "Lý Sơn và Trường Sa thuộc nước nào?",
                  GUIDE + " Còn Hoàng Sa thuộc nước nào?", GUIDE + " Nói thêm về chủ quyền.",
                  GUIDE + " Trường Sa?", GUIDE.replace("Lý Sơn", "Hoàng Sa"),
                  GUIDE.replace("Lý Sơn", "Đà Nẵng")):
            with self.subTest(q=q):
                result = self.answer(q)
                self.assertEqual(result["intent"], "SOVEREIGNTY")
                self.assertIn("chủ quyền Việt Nam", result["answer"])

    def test_specific_edition_keeps_its_own_rules(self):
        question = TITLE + " năm 2025 tại Lý Sơn diễn ra ở đâu và tưởng nhớ ai?"
        self.assertTrue(ritual_title_only(question, today=date(2026, 1, 1)))
        self.assertFalse(ritual_title_only(question, today=date(2025, 1, 1)))
        self.assertFalse(ritual_title_only(GUIDE, today=date(2026, 1, 1)))

    def test_review_must_cover_the_title_and_both_parts_in_one_scoped_claim(self):
        from festival_outcomes import reviewed_commemoration
        entity, = recognize("Lý Sơn")["entities"]
        text = TITLE + " ở Lý Sơn tưởng nhớ các hùng binh Hoàng Sa. Một nghi thức là đọc văn tế."
        row = dict(knowledge_id="qa:illustration", revision=1, entity_id=entity["entity_id"],
                   entity="Lý Sơn", topic_id="topic:19", domain="FESTIVAL", status="VERIFIED",
                   festival_evidence_kind="CULTURAL_PROFILE", publication_authorized=True,
                   publication_status="APPROVED_FOR_PUBLICATION", value=text, sources=[URL],
                   provenance=[{"url": URL, "source": "QA", "locator": "synthetic paragraph"}])
        result = reviewed_commemoration(entity, [row])
        self.assertEqual(result["answer"], text)
        self.assertEqual(result["sources"], [URL])
        self.assertEqual(result["knowledge_evidence"][0]["claim_ids"], [row["knowledge_id"]])
        for bad in (dict(entity_id="wrong"), dict(entity="Huế"), dict(publication_authorized=False),
                    dict(status="CANDIDATE"), dict(review_only=True), dict(provenance=[]),
                    dict(festival_outcome={"year": 2026}), dict(domain="HISTORY"), dict(related_entity_id="other"),
                    dict(value=text.split(".")[0]), dict(value=text.replace("tưởng nhớ", "không tưởng nhớ")),
                    dict(value=text.replace(TITLE, "Lễ khác")), dict(value=text.replace("đọc văn tế", "đua thuyền")),
                    dict(value=text.replace("đọc văn tế", "không đọc văn tế"))):
            with self.subTest(change=bad):
                self.assertIsNone(reviewed_commemoration(entity, [{**row, **bad}]))
        self.assertIsNone(reviewed_commemoration(entity, [row, dict(row, knowledge_id="qa:other",
                            value=text.replace("đọc văn tế", "thả thuyền"))]))
        for custom in ("Một nghi thức là thả thuyền thế mạng.", "Người dân đọc văn tế rồi thả thuyền."):
            valid = text.replace("Một nghi thức là đọc văn tế.", custom)
            self.assertEqual(reviewed_commemoration(entity, [dict(row, value=valid)])["answer"], valid)
        for invalid in (text.replace("ở Lý Sơn", "ở Huế"), text.replace("ở Lý Sơn", ""),
                        text.replace("Một nghi thức là", "Ở Huế, lễ khác có nghi thức"),
                        text.replace("Một nghi thức là đọc văn tế.", "Việc đọc văn tế đã bị hủy bỏ."),
                        text + " Nghi thức này đã bị hoãn.", text.rstrip(".") + "?",
                        text.replace("ở Lý Sơn", "năm 2023 ở Lý Sơn")):
            with self.subTest(invalid=invalid):
                self.assertIsNone(reviewed_commemoration(entity, [dict(row, value=invalid)]))
