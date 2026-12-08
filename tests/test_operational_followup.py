import unittest
from chat_context import operational_followup, relevant_suggestions


class OperationalFollowupTests(unittest.TestCase):
    def setUp(self):
        self.journey = {"intent":"ITINERARY", "answer":"Đã đọc chương trình.", "days":[{"day":1},{"day":2}],
                        "itinerary":"Chương trình gốc",
                        "operations":{"kind":"SUPPLIED_TOUR","days":[
                            {"day":1,"source_text":"Chặng A","operational_profile":{"services":[{"category":"Ăn uống","task":"Xác nhận suất ăn"}]}},
                            {"day":2,"source_text":"Chặng B","operational_profile":{"alternatives":[{"trigger":"Nếu tàu hoãn","plan_b":"Đối chiếu lịch tàu","plan_c":"Điều hành xác nhận lịch mới"}]}}
                        ],"issues":[]},
                        "weather_impact":[{"day":2,"action":"Dự báo trong hồ sơ","forecast_dates":["2027-01-01"]}]}

    def test_day_scoped_hypothetical(self):
        answer = operational_followup("Nếu ngày 2 mưa thì làm sao?", self.journey)["answer"]
        self.assertIn("giả định", answer)
        self.assertIn("lịch tàu", answer)
        self.assertNotIn("suất ăn", answer)
        self.assertNotIn("Dự báo trong hồ sơ", answer)

    def test_services_and_saved_forecast(self):
        self.assertIn("suất ăn", operational_followup("Ngày 1 cần xác nhận dịch vụ gì?", self.journey)["answer"])
        self.assertIn("đã lưu", operational_followup("Thời tiết ngày 2 thế nào?", self.journey)["answer"])
        self.assertIn("Không tìm thấy", operational_followup("Ngày 9 đi đâu?", self.journey)["answer"])

    def test_original_preserved(self):
        answer = operational_followup("Đổi ngày 2 sang Huế", self.journey)["answer"]
        self.assertIn("giữ nguyên bản gốc", answer)
        self.assertEqual(self.journey["itinerary"], "Chương trình gốc")

    def test_suggestions_from_available_day_evidence(self):
        suggestions = relevant_suggestions(self.journey, "phân tích")
        self.assertIn("Ngày 1 cần xác nhận dịch vụ gì?", suggestions)
        self.assertTrue(any("ngày 2" in s for s in suggestions))
        self.assertIsNone(operational_followup("Ngày 2 là ngày gì?", {}))
