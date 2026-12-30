"""Search identity only, scoped by the source-reviewed place name.

Sources identify the craft village independently of Chùa Thiên Ấn:
https://baovanhoa.vn/lang-duc-dong-chu-tuong-con-ai-giu-lua-258679.html
https://baotintuc.vn/tran-tro-giu-hon-lua-lang-duc-dong-chu-tuong-post539957.html
No geographic assignment or publication follows from a search alias.
"""
import unittest
from coverage_registry import current_province_for_place
from knowledge_recognition import recognize


class ChuTuongIdentityScopeTests(unittest.TestCase):
    def test_explicit_craft_village_names_resolve_only_search_identity(self):
        for name in ("Làng đúc đồng Chú Tượng", "Làng Chú Tượng",
                     "Làng nghề đúc đồng Chú Tượng", "Lang duc dong Chu Tuong"):
            with self.subTest(name=name):
                result = recognize(name + " ở đâu?")
                self.assertEqual(len(result["entities"]), 1)
                entity = result["entities"][0]
                self.assertEqual(entity["entity_id"], "poi:chu-tuong-craft-village")
                self.assertEqual(entity["recognition_status"], "NAME_REFERENCE")
                self.assertFalse(entity.get("province"))
                self.assertFalse(entity.get("admin_code"))
                self.assertIsNone(current_province_for_place(entity))
                self.assertIn("topic:25", result["topics"])

    def test_qualified_village_and_province_are_not_merged(self):
        result = recognize("Làng Chú Tượng ở tỉnh Quảng Ngãi có nghề truyền thống nào?")
        self.assertEqual({e["entity_id"] for e in result["entities"]},
                         {"poi:chu-tuong-craft-village", "adm:51"})
        self.assertFalse(result["ambiguities"])
        self.assertFalse(result["unresolved_specific"])
        village = next(e for e in result["entities"] if e["entity_id"] == "poi:chu-tuong-craft-village")
        self.assertIsNone(current_province_for_place(village))

    def test_bare_province_and_temple_ids_remain_distinct(self):
        for query, expected in (("Quảng Ngãi có nghề truyền thống nào?", "rec:447e8be38c9a259a1644"),
                                ("Tỉnh Quảng Ngãi có nghề truyền thống nào?", "adm:51"),
                                ("Chùa Thiên Ấn ở đâu?", "poi:thien-an-pagoda-quang-ngai")):
            with self.subTest(query=query):
                self.assertEqual([e["entity_id"] for e in recognize(query)["entities"]], [expected])

if __name__ == "__main__":
    unittest.main()
