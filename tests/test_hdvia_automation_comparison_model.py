import unittest

from comparison_weights import BIAS, WEIGHTS
from knowledge_recognition import recognize
from qa.train_comparison_intent import train, examples


class ComparisonModelTests(unittest.TestCase):
    def test_reproduce(self):
        self.assertEqual(len(examples()), 1000)
        self.assertEqual(train(), (BIAS, WEIGHTS))

    def test_two_places(self):
        for q in ("Bắc Ninh và Phú Thọ khác nhau thế nào về văn hóa?",
                  "Đối chiếu ẩm thực Hà Nội với Huế",
                  "Cần Thơ và Vĩnh Long có điểm gì chung?"):
            self.assertEqual(recognize(q)["purpose"], "COMPARE", q)

    def test_preserve_other_requests(self):
        for q in ("Thông tin chung về Hà Nội và Huế",
                  "Giá vé Hà Nội và Huế khác biệt ra sao?",
                  "Từ Huế đi Đà Nẵng bằng xe riêng",
                  "Hà Nội có gì khác?", "Đừng đối chiếu Huế và Hà Nội",
                  "Thuyết minh về Huế và Hà Nội"):
            self.assertNotEqual(recognize(q)["purpose"], "COMPARE", q)
