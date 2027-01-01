"""Synthetic fixtures for local examples, exact gaps and culinary follow-ups."""
import os
from unittest import TestCase
from unittest.mock import patch

from answer_recovery import broad_visit
from knowledge_cognition import plan_query, synthesize
from knowledge_recognition import recognize


def example(topic, domain, value, title="Huế có nghề gì?"):
    url = "https://example.org/fixture/" + topic
    return dict(knowledge_id="qa:" + topic, entity_id="dst:hue", entity="Huế", topic_id=topic,
                domain=domain, question=title, value=value, status="VERIFIED", revision=2,
                publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                provenance=[dict(source="QA", url=url, locator="Fixture", revision=2,
                                 topic_id=topic, entity_id="dst:hue", status="VERIFIED")],
                sources=[url], evidence_grade="AUTHORITATIVE_SOURCE_SCOPED",
                verification_method="MANUAL_AUTHORITATIVE_SOURCE_REVIEW")


class LocalEvidenceTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0", HDVIA_ANSWER_RECOVERY="1"))
        self.index = {}
        self.enterContext(patch("knowledge_cognition.shared_knowledge_authority", return_value=True))
        self.enterContext(patch("knowledge_cognition._typed_index", return_value=({"dst:hue"}, self.index)))
        self.confirm = self.enterContext(patch("knowledge_sync_engine.confirm_cognition_selection", return_value=True))
        self.craft = example("topic:25", "CULTURE", "Làng Mẫu ở Huế có nghề dệt vải.")
        self.art = example("topic:22", "CULTURE", "Điệu múa Mẫu ở Huế dùng quạt.", "Điệu múa Mẫu dùng gì?")
        self.menu = example("topic:26", "FOOD", "Món Mẫu là một món ăn của Huế.", "Huế có món gì?")
        self.origin = example("topic:26/origin", "FOOD", "Món Mẫu bắt nguồn từ xóm Mẫu ở Huế.")
        self.serving = example("topic:26/serving", "FOOD", "Món Mẫu ăn kèm rau.")

    def ask(self, q, intent, *rows):
        self.index.clear()
        for row in rows:
            self.index.setdefault((row["entity_id"], row["topic_id"]), []).append(row)
        plan = plan_query(q, recognize(q), intent)
        return synthesize(plan)

    def test_local_cultural_examples_retain_their_actual_topic_and_revision(self):
        q = "Có nét văn hóa địa phương nào ở Huế để giới thiệu cho du khách?"
        result = self.ask(q, "CULTURE", self.craft, self.art)
        self.assertEqual(result["data_status"], "VERIFIED")
        self.assertEqual(result["cognition"]["topics"], ["topic:22", "topic:25"])
        for ev, row in zip(result["knowledge_evidence"], (self.art, self.craft), strict=True):
            self.assertIn(row["value"], result["answer"])
            self.assertEqual(ev["source_urls"], row["sources"])
            self.assertEqual(ev["claim_revisions"], [dict(knowledge_id=row["knowledge_id"], revision=2)])
        for update in ({"entity": "Địa điểm khác"}, {"entity_id": "adm:46"},
                       {"value": "Một bản tin về Huế."}, {"publication_authorized": False},
                       {"status": "REVOKED"}, {"domain": "HISTORY"}, {"synthetic": True},
                       {"answer_scope": "REVIEWED_QUESTION_ONLY"}, {"revision": 3}, {"sources": []}):
            self.assertFalse(self.ask(q, "CULTURE", {**self.art, **update})["knowledge_evidence"])
        for query in ("Văn hóa địa phương ở Huế năm 1954?", "Văn hóa địa phương của người Chăm ở Huế?",
                      "Văn hóa địa phương và tín ngưỡng ở Huế?", "Vì sao văn hóa địa phương ở Huế đặc biệt?"):
            self.assertFalse(self.ask(query, "CULTURE", self.art)["knowledge_evidence"])
        self.confirm.return_value = False
        self.assertFalse(self.ask(q, "CULTURE", self.art)["knowledge_evidence"])

    def test_guide_examples_do_not_imply_frequency_or_override_a_conflict(self):
        q = "Câu hỏi du khách thường hỏi về Huế?"
        result = self.ask(q, "GUIDE_SCRIPT", self.craft, self.art)
        self.assertEqual(result["data_status"], "PARTIAL")
        self.assertFalse(result["cognition"]["complete"])
        self.assertEqual(result["cognition"]["fulfilled"], 0)
        self.assertTrue(result["answer_scope_gaps"])
        self.assertIn("tần suất", result["answer"])
        for row in (self.art, self.craft):
            self.assertIn(row["question"] + "\n" + row["value"], result["answer"])
        for change in (dict(question="Huế hôm nay có mưa không?"),
                       dict(answer_scope="REVIEWED_QUESTION_ONLY"), dict(revision=3)):
            self.assertFalse(self.ask(q, "GUIDE_SCRIPT", {**self.art, **change})["knowledge_evidence"])
        twin = dict(self.art, knowledge_id="qa:conflict", value="Điệu múa Mẫu ở Huế dùng đèn.")
        self.assertFalse(self.ask(q, "GUIDE_SCRIPT", self.art, twin)["knowledge_evidence"])

    def test_only_an_approved_menu_accepts_optional_regional_context(self):
        rows = self.menu, self.origin, self.serving
        for q in ("Ẩm thực ở Huế", "Am thuc Hue", "Cho tôi biết thêm về ẩm thực. về Huế"):
            result = self.ask(q, "FOOD", *rows)
            self.assertEqual(result["data_status"], "VERIFIED")
            self.assertEqual(result["cognition"]["topics"], ["topic:26"])
            self.assertEqual([e["claim_key"] for e in result["knowledge_evidence"]], [r["topic_id"] for r in rows])
        self.assertFalse(self.ask("Ẩm thực ở Huế", "FOOD", *rows[1:])["knowledge_evidence"])
        for change in (dict(status="REVOKED"), dict(answer_scope="REVIEWED_QUESTION_ONLY"),
                       dict(publication_authorized=False), dict(verification_method=None)):
            response = self.ask("Ẩm thực Huế", "FOOD", self.menu, self.origin, {**self.serving, **change})
            self.assertEqual([e["claim_key"] for e in response["knowledge_evidence"]], ["topic:26"])
        for q in ("Ẩm thực Huế có gây dị ứng không?", "Đặc sản Huế có giá bao nhiêu?"):
            result = self.ask(q, "FOOD", *rows)
            self.assertNotIn(self.origin["value"], result["answer"])
            self.assertNotIn(self.serving["value"], result["answer"])
        result = self.ask("Món ăn ở Huế nên thưởng thức ra sao?", "FOOD", self.menu)
        self.assertEqual(result["data_status"], "UNKNOWN")
        self.assertEqual(result["cognition"]["topics"], ["topic:26/serving"])

    def test_landscape_example_cannot_verify_the_whole_destination(self):
        q = "Kiến trúc hoặc cảnh quan nổi bật của Huế là gì?"
        row = example("overview", "DESTINATION", "Huế có cảnh quan đá vôi trong ví dụ.")
        result = broad_visit(q, recognize(q), "ARCHITECTURE", [row])
        self.assertEqual(result["data_status"], "PARTIAL")
        self.assertTrue(result["scope_incomplete"])
        self.assertIn(row["value"], result["answer"])
        self.assertIsNone(broad_visit(q, recognize(q), "ARCHITECTURE",
                                      [dict(row, answer_scope="REVIEWED_QUESTION_ONLY")]))
