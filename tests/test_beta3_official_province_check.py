import unittest
from scripts.beta3_official_province_check import reference_at

class ProvinceReferenceDateTests(unittest.TestCase):
    def test_2025_base_preserved(self):
        rows,applied=reference_at("2025-07-01")
        self.assertEqual(len(rows),34)
        self.assertEqual(rows["75"],"Tỉnh Đồng Nai")
        self.assertEqual(rows["22"],"Tỉnh Quảng Ninh")
        self.assertEqual(rows["24"],"Tỉnh Bắc Ninh")
        self.assertEqual(applied,{})

    def test_effective_date_boundaries(self):
        self.assertEqual(reference_at("2026-04-29")[0]["75"],"Tỉnh Đồng Nai")
        self.assertEqual(reference_at("2026-04-30")[0]["75"],"Thành phố Đồng Nai")
        self.assertEqual(reference_at("2026-08-31")[0]["22"],"Tỉnh Quảng Ninh")
        self.assertEqual(reference_at("2026-09-01")[0]["22"],"Thành phố Quảng Ninh")
        self.assertEqual(reference_at("2026-09-19")[0]["24"],"Tỉnh Bắc Ninh")
        rows,applied=reference_at("2026-09-20")
        self.assertEqual(rows["24"],"Thành phố Bắc Ninh")
        self.assertEqual(len(applied),3)
        self.assertEqual(len(rows),34)
