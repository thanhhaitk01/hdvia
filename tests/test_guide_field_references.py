import unicodedata
import unittest
from unittest.mock import patch

from guide_field_references import field_reference_answer
from knowledge_claims import has_public_evidence, public_source_url


CASES = (
    ("Tại làng tranh Đông Hồ ở Bắc Ninh, khách thấy nền giấy óng ánh. Nghệ nhân dùng vật liệu gì để tạo hiệu ứng ấy trên giấy dó? Xin dẫn nguồn cụ thể.",
     "CULTURE", "vỏ sò điệp", "bacninh.nssc.gov.vn"),
    ("Một vị khách nghĩ lễ mừng lúa mới của người Ê Đê ở Đắk Lắk diễn ra trước lúc gieo hạt. Hướng dẫn viên nên giải thích lại thế nào trong hai câu? Xin kèm nguồn.",
     "FESTIVAL", "sau khi thu hoạch", "bvhttdl.gov.vn"),
    ("Khách đang xem bản đồ Huế và hỏi Kinh thành Huế nằm ở bờ bắc hay bờ nam sông Hương. Xin trả lời ngắn và dẫn nguồn cụ thể.",
     "DESTINATION", "bờ bắc", "csdl.vietnamtourism.gov.vn"),
    ("Khi thuyết minh tại đồi Tỉn Keo ở ATK Định Hóa, Thái Nguyên, tôi nên giải thích thế nào về quyết định của Bộ Chính trị ngày 6/12/1953? Xin dẫn nguồn cụ thể.",
     "HISTORY", "mở Chiến dịch Điện Biên Phủ", "phandinhphung.thainguyen.gov.vn"),
)


class FieldReferences(unittest.TestCase):
    def test_engine_exact_scope_and_public_source(self):
        from conversation_engine import ConversationIntelligenceEngine
        engine = ConversationIntelligenceEngine()
        for q, intent, fact, host in CASES:
            with self.subTest(intent=intent):
                result = engine.answer(q, allow_inline_research=False)
                self.assertEqual(result["intent"], intent)
                self.assertEqual(result["data_status"], "REFERENCE")
                self.assertIn(fact, result["answer"])
                row, = result["knowledge_evidence"]
                self.assertEqual(row["status"], "REFERENCE")
                self.assertFalse(has_public_evidence(row))
                self.assertEqual(row["source_urls"], result["guide_sources"])
                url, = row["source_urls"]
                self.assertTrue(public_source_url(url))
                self.assertTrue(url.startswith("https://" + host + "/"))
                self.assertEqual(field_reference_answer(unicodedata.normalize("NFD", q))["answer"], result["answer"])
                if intent == "FESTIVAL":
                    self.assertEqual(result["answer"].count("."), 2)
                    self.assertIn("tạ ơn", result["answer"])

    def test_short_queries(self):
        for q, case in zip(("Giấy điệp Đông Hồ có chất liệu gì?",
                            "Le mung lua moi cua nguoi E De to chuc khi nao?",
                            "Kinh thành Huế ở bờ nào sông Hương?",
                            "Đồi Tỉn Keo ngày 06-12-1953 có sự kiện gì?"), CASES):
            with self.subTest(q=q):
                self.assertIn(case[2], field_reference_answer(q)["answer"])

    def test_location_note_does_not_answer_year_or_reason(self):
        for q in ("Kinh thành Huế nằm bên bờ sông Hương từ năm nào?",
                  "Kinh thành Huế nằm ở bờ bắc sông Hương từ năm nào?",
                  "Từ năm nào Kinh thành Huế nằm bên bờ sông Hương?",
                  "Vì sao Kinh thành Huế nằm ở bờ bắc sông Hương?",
                  "Tại sao Kinh thành Huế nằm bên bờ bắc sông Hương?",
                  "Vi sao Kinh thanh Hue o bo bac song Huong?",
                  "Kinh thanh Hue nam o bo bac song Huong tu nam nao?",
                  "Kinh thành Huế nằm bên bờ sông Hương"):
            with self.subTest(q=q):
                self.assertIsNone(field_reference_answer(q))
        for q in ("Kinh thành Huế nằm bên bờ nào của sông Hương?",
                  "Kinh thanh Hue nam o bo bac hay bo nam song Huong?"):
            self.assertIn("bờ bắc", field_reference_answer(q)["answer"])

    def test_time_and_second_facet_stay_on_normal_route(self):
        for q in ("Tranh Đông Hồ làm bằng chất liệu gì và có từ khi nào?",
                  "Giấy điệp Đông Hồ làm bằng chất liệu gì và có từ khi nào?",
                  "Kinh thành Huế nằm ở bờ nào sông Hương và có từ năm nào?",
                  "Tranh Đông Hồ có từ khi nào và làm bằng vật liệu gì?",
                  "Vì sao Kinh thành Huế ở bờ bắc sông Hương và từ năm nào?"):
            with self.subTest(q=q):
                self.assertIsNone(field_reference_answer(q))

    def test_clock_is_not_the_dong_ho_printmaking_village(self):
        for q in ("Tranh đồng hồ làm bằng chất liệu gì?", "Tranh đồng hồ có chất liệu gì?",
                  "Tranh đồng hồ làm bằng vật liệu gì?", "Tranh ĐỒNG-HỒ có chất liệu gì?"):
            for form in ("NFC", "NFD"):
                with self.subTest(q=q, form=form):
                    self.assertIsNone(field_reference_answer(unicodedata.normalize(form, q)))
        for q in ("Vì sao giấy điệp Đông Hồ óng ánh?", "Tranh Dong Ho lam bang chat lieu gi?"):
            self.assertIn("vỏ sò điệp", field_reference_answer(q)["answer"])

    def test_distinct_facets_and_compound_queries_stay_on_normal_route(self):
        for q in ("Quan họ Bắc Ninh có nguồn gốc thế nào?", "Tranh Đông Hồ có từ khi nào?",
                  "Kinh thành Huế ở bờ nào sông Hương và giá vé hôm nay?",
                  "Kinh thành Huế cách sông Hương bao xa?", "Cầu Trường Tiền ở bờ nào sông Hương?",
                  "Ảnh Kinh thành Huế ở bờ bắc sông Hương", "Lễ mừng lúa mới của người Mạ diễn ra khi nào?",
                  "Ê Đê có lễ mừng lúa mới khi nào năm 2027?", "Đồi Tỉn Keo 6/12/1954 có sự kiện gì?",
                  "Chỉ đường tới ATK Định Hóa để xem nơi họp Bộ Chính trị ngày 6/12/1953",
                  "Lễ mừng lúa mới của người Ê Đê khi nào và tranh Đông Hồ làm bằng vật liệu gì?",
                  "Cho biết về bờ bắc sông Hương", "Hãy tìm dịch vụ hướng dẫn viên tại Đắk Lắk",
                  "Huế hôm nay mưa, tới Kinh thành Huế ở bờ bắc sông Hương có an toàn không?"):
            with self.subTest(q=q):
                self.assertIsNone(field_reference_answer(q))

    def test_flask_adapter_avoids_operational_lookup_and_does_not_promote_sources(self):
        import app as web
        with web.app.test_request_context("/"), patch.object(web, "_safe_journey_analyze", side_effect=AssertionError):
            for q, intent, fact, _ in CASES:
                with self.subTest(q=q):
                    result, error = web._ai_query_analyze(q, chat_context={})
                    self.assertFalse(error)
                    payload = web._conversation_reply(q, result, None, "", False).get_json()
                    self.assertEqual(payload["result"]["intent"], intent)
                    self.assertEqual(payload["result"]["field_task"], "FIELD_REFERENCE")
                    self.assertEqual(payload["answer_basis"]["data_status"], "REFERENCE")
                    self.assertNotIn("verified_sources", payload["answer_basis"])
                    self.assertIn(fact, payload["answer"])
                    self.assertEqual(payload["answer_illustrations"], [])
