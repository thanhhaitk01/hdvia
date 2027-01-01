"""A comparison must use the requested field independently for both sides."""
from unittest import TestCase
from unittest.mock import patch

from comparison_detail import comparison_plan
from knowledge_cognition import plan_query, _synthesize_facets
from knowledge_recognition import recognize
from test_request_envelopes import CLAIM
from test_hdvia_automation_heritage_recovery import ROW


class ComparisonDetailTests(TestCase):
    def answer(self, question, *rows):
        index = {(r["entity_id"], r["topic_id"]): [r] for r in rows}
        plan = plan_query(question, recognize(question), "GENERAL_QA", typed_view=(set(), index))
        self.assertEqual(plan["scope_mode"], "EXACT_DETAIL")
        self.assertEqual(plan["action"], "COMPARE")
        with patch.dict("os.environ", {"HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            return _synthesize_facets(plan, index, allow_catalog=True)

    def test_a_city_does_not_supply_an_inscription(self):
        question = ("Năm mấy UNESCO ghi danh Quần thể di tích Cố đô Huế "
                    "vào danh sách Di sản thế giới và so sánh với Hà Nội?")
        answer = self.answer(question, CLAIM, ROW)
        self.assertEqual(answer["data_status"], "PARTIAL")
        self.assertEqual(answer["cognition"]["fulfilled"], 1)
        self.assertFalse(answer["cognition"]["complete"])
        self.assertIn("1993", answer["answer"])
        self.assertNotIn("1999", answer["answer"])
        self.assertEqual(answer["knowledge_evidence"][0]["claim_ids"], [CLAIM["knowledge_id"]])

    def test_two_exact_inscriptions_are_comparable(self):
        question = "So sánh năm UNESCO ghi danh Phố cổ Hội An và Quần thể di tích Cố đô Huế"
        answer = self.answer(question, CLAIM, ROW)
        self.assertEqual(answer["data_status"], "VERIFIED")
        self.assertTrue(answer["cognition"]["complete"])
        self.assertEqual([row["claim_ids"] for row in answer["knowledge_evidence"]],
                         [[ROW["knowledge_id"]], [CLAIM["knowledge_id"]]])
        withdrawn = self.answer(question, CLAIM, {**ROW, "publication_authorized": False})
        self.assertEqual(withdrawn["data_status"], "PARTIAL")
        self.assertNotIn("1999", withdrawn["answer"])

    def test_named_event_cannot_use_city_overviews(self):
        for prep, word in (("tại", "gì"), ("ở", "nào")):
            question = f"Núi Bân {prep} Huế gắn với sự kiện {word} của Nguyễn Huệ và so sánh với Hà Nội?"
            answer = self.answer(question)
            self.assertEqual(answer["data_status"], "UNKNOWN")
            self.assertEqual(answer["knowledge_evidence"], [])
            self.assertEqual(answer["cognition"]["topics"], ["topic:12"])
            self.assertTrue(answer["answer_scope_gaps"])

    def test_generic_comparisons_stay_on_existing_path(self):
        for query in ("So sánh dân số Huế và Hà Nội", "So sánh sự kiện lịch sử Huế và Hà Nội",
                      "So sánh tổng quan Đà Nẵng với Huế", "So sánh lịch sử Huế và Hội An"):
            self.assertIsNone(comparison_plan(query, recognize(query)))
