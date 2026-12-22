import unittest

from comparison_weights import BIAS, WEIGHTS
from knowledge_recognition import recognize
from qa.train_comparison_intent import examples
from qa.train_comparison_100m import matrix, export
import hashlib


class ComparisonModelTests(unittest.TestCase):
    def test_reproduce(self):
        self.assertEqual(len(examples()), 1000)
        keys, data = matrix()
        self.assertEqual(len(data.splitlines()), 8001)
        self.assertEqual(keys, sorted(WEIGHTS))
        result = "\n".join(map(str, [BIAS, *(WEIGHTS[k] for k in keys)]))
        digest = hashlib.sha256(export(keys, result).encode()).hexdigest()
        self.assertEqual(digest, "d0b4aaf3fb7646be162b0787726ff61bef6e912e3867154139981b227cc91350")

    def test_two_places(self):
        for q in ("Phân biệt giúp tôi Hà Nội và Huế",
                  "Có thể đối chiếu Cần Thơ cùng Vĩnh Long giúp tôi chứ?",
                  "Bắc Ninh và Phú Thọ khác nhau thế nào về văn hóa?",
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
