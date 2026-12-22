import os
import unittest
from unittest.mock import patch
from guide_language import canonical
from knowledge_recognition import recognize


class FoodAudience(unittest.TestCase):
    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_audience(self):
        for q in ("Đà Nẵng có gì ngon", "Đặc sản Huế", "Tới Cà Mau ăn chi rứa?"):
            for suffix in (" cho khách yêu lịch sử?", " Dành cho đoàn khách thích lịch sử."):
                self.assertIn("topic:26", recognize(canonical(q + suffix))["topics"])
        for q in ("Huế cho khách yêu lịch sử?", "Đà Nẵng có gì ngon cho khách yêu lịch sử và dị ứng cá?",
                  "Lịch sử ẩm thực Huế", "Món ngon cho khách yêu lịch sử triều Nguyễn"):
            self.assertIn("lịch sử", canonical(q).lower())

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1")
    def test_stop(self):
        q = "Đà Nẵng có gì ngon cho khách yêu lịch sử?"
        self.assertEqual(canonical(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_separate_audience_instruction(self):
        for q in ("Địa hình Huế thế nào?", "Lễ hội Hà Nội mùa nào?",
                  "Văn hóa của Đà Nẵng.", "Huế có mưa không?"):
            for extra in ("", " Nêu ý chính trước."):
                self.assertEqual(canonical(q + " Cho khách yêu lịch sử." + extra), canonical(q + extra))
        for q in ("Huế có gì cho khách yêu lịch sử?", "Huế. Cho khách yêu lịch sử triều Nguyễn."):
            self.assertIn("lịch sử", canonical(q).lower())
