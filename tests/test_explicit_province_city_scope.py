"""Explicit province-level query scope must resolve its current admin entity.

A tourism identity remains separate; only the existing explicit suffix
grammar may select the same-named registered province-level unit.
"""
import unittest
from knowledge_recognition import recognize
from province_data import CURRENT_BY_CODE


class ExplicitProvinceCityScopeTests(unittest.TestCase):
    def test_centrally_governed_city_explicit_scope(self):
        for q, code in (
            ("Đà Nẵng (cấp tỉnh)", "48"),
            ("Huế (xét ở cấp tỉnh)", "46"),
            ("Hà Nội (phạm vi cấp tỉnh)", "01"),
            ("Hải Phòng, cấp tỉnh là gì?", "31"),
            ("Cần Thơ (cấp tỉnh)", "92"),
            ("Quảng Ninh (cấp tỉnh)", "22"),
            ("Bắc Ninh (cấp tỉnh)", "24"),
            ("Đồng Nai (cấp tỉnh)", "75"),
            ("TP.HCM (cấp tỉnh)", "79"),
            ("Da Nang (cap tinh)", "48"),
        ):
            with self.subTest(q=q):
                result = recognize(q)
                self.assertEqual([e["entity_id"] for e in result["entities"]], ["adm:" + code])
                self.assertEqual(result["entities"][0]["name"], CURRENT_BY_CODE[code]["name"])
                self.assertEqual(result["entities"][0]["entity_type"], "PROVINCE")
                self.assertFalse(result["ambiguities"])

    def test_existing_same_named_province_still_resolved(self):
        self.assertEqual(recognize("Quảng Ngãi (cấp tỉnh)")["entities"][0]["entity_id"], "adm:51")

    def test_no_scope_promotion_for_destination_or_subordinate_place(self):
        for q, expected in (
            ("Đà Nẵng có gì?", "dst:da-nang"),
            ("Huế ở đâu?", "dst:hue"),
            ("Điểm đến Đà Nẵng (cấp tỉnh)", "dst:da-nang"),
            ("Thành phố Quảng Ngãi (cấp tỉnh)", "rec:447e8be38c9a259a1644"),
            ("Hội An (cấp tỉnh)", "dst:hoi-an"),
            ("Chùa Thiên Ấn (cấp tỉnh)", "poi:thien-an-pagoda-quang-ngai"),
            ("TP.HCM có gì?", "dst:ho-chi-minh-city"),
        ):
            with self.subTest(q=q):
                entities = recognize(q)["entities"]
                self.assertEqual([e["entity_id"] for e in entities], [expected])
                self.assertNotEqual(entities[0]["entity_type"], "PROVINCE")

    def test_member_of_province_not_renamed(self):
        r = recognize("Măng Đen (cấp tỉnh)")
        self.assertEqual([e["entity_id"] for e in r["entities"]], ["dst:mang-den"])


if __name__ == "__main__":
    unittest.main()
