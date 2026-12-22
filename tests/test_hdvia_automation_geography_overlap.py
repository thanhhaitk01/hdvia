import unittest
from knowledge_recognition import recognize


class GeographyOverlap(unittest.TestCase):
    def test_overlap(self):
        for q, place in [
            ("Địa lý Sơn La ảnh hưởng ra sao đến giao thông?", "Sơn La"),
            ("Dia ly Son La", "Sơn La"),
            ("Địa lý Lý Sơn", "Lý Sơn"),
            ("Đảo Lý Sơn là nơi nào?", "Lý Sơn"),
        ]:
            self.assertEqual([e["name"] for e in recognize(q)["entities"]], [place])
