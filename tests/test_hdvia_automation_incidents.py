import os
import unittest
from unittest.mock import patch
from guide_cycle import places
from guide_language import canonical
from guide_incidents import incident_guidance


class IncidentRouting(unittest.TestCase):
    def test_guide_requests(self):
        prompts = (
            ("Đoàn ở {} thất lạc một khách, xử lý thế nào?", "Kiểm đếm"),
            ("Khách mất giấy tờ ở {} thì làm sao?", "giấy tờ"),
            ("Đoàn ở {} bị trễ chuyến, xử lý sao?", "vé"),
            ("Lạc hành lý tại {} cần liên hệ ai?", "thẻ hành lý"),
            ("Khách đi lạc ở {} rồi, giờ tính sao?", "Kiểm đếm"),
            ("Ở {} xe không nổ máy, làm sao giờ?", "tài xế"),
            ("Bị mất balo ở {} thì báo ai?", "thẻ hành lý"),
            ("Hành lý không ra băng chuyền ở {}, phải làm sao?", "thẻ hành lý"),
            ("Xe đoàn ở {} bị hỏng thì làm gì?", "tài xế"),
        )
        for name, _ in places():
            for pattern, fragment in prompts:
                q = pattern.format(name)
                self.assertIn(fragment, incident_guidance(q) or "", q)

    def test_exclusions(self):
        for q in ("Làm sao tránh lạc hành lý?", "Khách bị thương và lạc đoàn, xử lý sao?",
                  "Xe đoàn không hỏng, làm gì?", "Khách mất hộ chiếu và lạc hành lý thì làm sao?",
                  "Khách mất giấy tờ, đã tìm thấy rồi, xử lý sao?", "Lịch sử ở Huế thế nào?"):
            self.assertIsNone(incident_guidance(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_dish(self):
        self.assertEqual(canonical("Món nào nên thử khi đến Đà Nẵng?"), "ẩm thực ở Đà Nẵng")
        q = "Món nào nên thử khi đến Đà Nẵng nếu dị ứng đậu?"
        self.assertEqual(canonical(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_keep_context(self):
        q = "Cho hỏi, Đà Nẵng có gì ngon? Nêu nguồn nếu có."
        self.assertEqual(canonical(q), "Ẩm thực. " + q)
        for q in ("Đà Nẵng có gì ngon dưới 50k", "Đà Nẵng có gì ngon cho người dị ứng tôm", "Đà Nẵng có gì ngon mở cửa lúc này"):
            self.assertEqual(canonical(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_price_homographs(self):
        for name in ("Gia Lai", "Huế"):
            q = name + " có gì ngon? Kiểm tra lại giả định của khách."
            self.assertEqual(canonical(q), "Ẩm thực. " + q)
            price = name + " có gì ngon giá rẻ?"
            self.assertEqual(canonical(price), price)
