"""A reporting clause must keep the evidence and the limits of the entire question."""
import os
from unittest import TestCase
from unittest.mock import patch

from guide_language import unwrap_question_envelope
from knowledge_recognition import normalize
from provider_budget import provider_budget
from qa.adaptive_training import Manifest, isolated_engine
from test_reviewed_overview import TOPICS, fixture


class GuidePrefaceTests(TestCase):
    def test_single_neutral_reporting_clause_preserves_every_body_character(self):
        for prefix in ("Một vị khách hỏi", "Du khách trong đoàn thắc mắc", "Khách tham quan muốn biết",
                       "Một du khách đặt câu hỏi", "Cả đoàn muốn biết", "Anh chị trong đoàn hỏi",
                       "Xin giải thích và cho biết nguồn tham khảo"):
            for raw in (prefix, normalize(prefix, fold=True)):
                for question in ("Giá vé vào Huế hôm nay là bao nhiêu?",
                                 "Giới thiệu về Huế và Đà Nẵng, trừ ẩm thực.",
                                 "So sánh ở hai mốc 1900 và 1950. Xin dẫn nguồn.",
                                 "Khách hỏi: Huế có gì đặc biệt?"):
                    with self.subTest(prefix=raw, body=question):
                        self.assertEqual(unwrap_question_envelope(raw + ": " + question), question)

    def test_do_not_erase_a_place_date_condition_or_negation_in_the_prefix(self):
        for prefix in ("Du khách ở Hội An hỏi", "Một vị khách không hỏi", "Đoàn năm 2026 muốn biết",
                       "Khách hỏi giá vé", "Cả đoàn muốn biết trừ món ăn", "Khách đang hỏi giờ mở cửa",
                       "Người lớn dị ứng muốn biết", "Khách! hỏi", "Khách\u200b hỏi", "Không trả lời"):
            query = prefix + ": Giới thiệu về Huế"
            self.assertEqual(unwrap_question_envelope(query), query)
        for query in ("Một vị khách hỏi: ", "Một vị khách hỏi: Huế?\nGiá vé?", "Cả đoàn hỏi: " + "a"*260):
            self.assertEqual(unwrap_question_envelope(query), query)

    def test_reported_partial_answer_keeps_gaps_sources_and_public_query(self):
        intro = {**fixture("overview", "Dữ kiện tổng quan dùng cho kiểm thử.", "DESTINATION"),
                 "question": "Giới thiệu về Huế"}
        with isolated_engine(Manifest([intro], "c"*40)) as engine:
            def ask(query):
                with provider_budget(.05):
                    return engine.answer(query, allow_inline_research=False)
            for stop in ("0", "1"):
                with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": stop}):
                    for body in ("Giới thiệu về Huế", "Gioi thieu ve Hue"):
                        direct = ask(body)
                        self.assertEqual(direct["data_status"], "PARTIAL")
                        for prefix in ("Du khách đang tham quan thắc mắc: ", "Mot vi khach hoi: ",
                                       "Cả đoàn muốn biết: ", "Anh chị trong đoàn muốn biết: "):
                            with self.subTest(stop=stop, body=body, prefix=prefix):
                                response = ask(prefix + body)
                                self.assertEqual(response["query"], prefix + body)
                                self.assertEqual(response["data_status"], "PARTIAL")
                                self.assertEqual(response["answer"], direct["answer"])
                                self.assertEqual(response["knowledge_evidence"], direct["knowledge_evidence"])
                                coverage = response["cognition"]["coverage"]
                                self.assertEqual(coverage, direct["cognition"]["coverage"])
                                self.assertEqual([r["topic_id"] for r in coverage], TOPICS)
                                self.assertEqual([r["status"] for r in coverage], ["AVAILABLE"] + 5*["MISSING"])
