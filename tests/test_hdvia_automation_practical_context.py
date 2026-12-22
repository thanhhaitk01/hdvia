import os
import unittest
from unittest.mock import patch
from guide_language import canonical
from knowledge_recognition import recognize


class PracticalContext(unittest.TestCase):
    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_distinguish_hypothesis_from_price(self):
        for city in ("Hà Nội", "Gia Lai", "Huế"):
            for qualifier in ("Phân biệt dữ kiện với giả thuyết.", "Liên hệ với trải nghiệm thực tế."):
                q = f"{city} có gì ngon? {qualifier}"
                self.assertIn("topic:26", recognize(canonical(q))["topics"])
            q = f"{city} có gì ngon giá dưới 50 nghìn?"
            self.assertEqual(canonical(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_leave_real_relationships_alone(self):
        for q in ("Huế có mối liên hệ với thực tế.", "Liên hệ với khách sạn ở Đà Nẵng",
                  "Mối liên hệ giữa Huế và Hà Nội?", "Liên hệ với trải nghiệm thực tế."):
            self.assertEqual(canonical(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1")
    def test_stop(self):
        q = "Huế có gì ngon? Liên hệ với trải nghiệm thực tế."
        self.assertEqual(canonical(q), q)
