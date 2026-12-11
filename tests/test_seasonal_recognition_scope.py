"""Seasonal intent classification only: no new facts or provider requests."""
import unittest
from knowledge_recognition import classify_topics, recognize


class SeasonalRecognitionScopeTest(unittest.TestCase):
    def test_eight_selfqa_subjects(self):
        for name in ("Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Hạ Long", "Đà Lạt",
                     "Thành phố Hồ Chí Minh", "Quảng Ngãi"):
            with self.subTest(subject=name):
                result = recognize(f"Du khách nên tham quan {name} vào thời điểm nào?")
                self.assertIn("topic:03", result["topics"])

    def test_unaccented_and_month_intent(self):
        for query in ("Du khach nen tham quan Hue vao thoi diem nao?",
                      "Tháng nào nên đi du lịch Hội An?",
                      "Mùa nào nên đi du lịch Đà Lạt?"):
            with self.subTest(query=query):
                self.assertIn("topic:03", classify_topics(query))

    def test_opening_hours_and_specific_days_not_seasonal(self):
        for query in ("Nên tham quan Huế vào thời điểm nào trong ngày?",
                      "Nên tham quan Hội An vào thời điểm nào hôm nay?",
                      "Nên tham quan Huế vào thời điểm nào tuần tới?",
                      "Nên tham quan Đại Nội vào thời điểm nào để tránh giờ đóng cửa?",
                      "Nen tham quan Hue vao thoi diem nao ngay mai?"):
            with self.subTest(query=query):
                self.assertNotIn("topic:03", classify_topics(query))

    def test_historical_and_unrelated_time_not_seasonal(self):
        for query in ("Đà Nẵng trở thành thành phố trực thuộc Trung ương vào thời điểm nào?",
                      "Yersin đến cao nguyên Lâm Viên vào thời điểm nào?",
                      "Đại Nội mở cửa vào thời điểm nào?"):
            with self.subTest(query=query):
                self.assertNotIn("topic:03", classify_topics(query))

if __name__ == "__main__":
    unittest.main()
