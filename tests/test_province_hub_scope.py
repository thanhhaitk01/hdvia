"""Keep destination-hub membership within the documented current province.

Mỹ Sơn: https://bana.danang.gov.vn/vi/web/xa-thu-bon/w/khu-den-thap-my-son-di-san-van-hoa-the-gioi
Phong Nha: https://www.quangtri.gov.vn/tin-tuc/cong-bo-khu-du-lich-cap-tinh-phong-nha-ke-bang
The historical snapshot is not rewritten. Multi-province tourism complexes
need separate scope review rather than a blanket uniqueness restriction.
"""
import unittest

from coverage_registry import current_province_for_place
from knowledge_recognition import recognize
from province_data import CURRENT_BY_CODE


class ProvinceHubScopeTests(unittest.TestCase):
    def test_current_canonical_hub_membership(self):
        for name, code in (("Mỹ Sơn", "48"), ("Phong Nha", "44")):
            with self.subTest(name=name):
                actual = {k for k, p in CURRENT_BY_CODE.items()
                          if name in p.get("tourism_hubs", [])}
                self.assertEqual(actual, {code})

    def test_wrong_province_hub_does_not_leak_into_recognition(self):
        for q, wrong, code in (
            ("Những nhân vật hoặc cộng đồng quan trọng nào gắn với Quảng Ngãi?", "Mỹ Sơn", "51"),
            ("Huế có những điểm du lịch nào?", "Phong Nha", "46"),
        ):
            with self.subTest(q=q):
                entities = recognize(q)["entities"]
                self.assertEqual(len(entities), 1)
                self.assertEqual(entities[0]["admin_code"], code)
                self.assertNotIn(wrong, entities[0].get("tourism_hubs", []))
                self.assertNotIn(wrong, CURRENT_BY_CODE[code]["tourism_hubs"])

    def test_positive_recognition_keeps_correct_province(self):
        for name, code in (("Mỹ Sơn", "48"), ("Phong Nha", "44")):
            with self.subTest(name=name):
                entities = recognize(name + " ở đâu?")["entities"]
                self.assertEqual(len(entities), 1)
                self.assertEqual(entities[0]["admin_code"], code)
                self.assertEqual(current_province_for_place(entities[0])["code"], code)


if __name__ == "__main__":
    unittest.main()
