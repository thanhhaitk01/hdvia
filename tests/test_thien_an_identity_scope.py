"""Search-only identities for separately named Thiên Ấn landmarks.

The Trương Quang Trọng ward portal explicitly names both the mountain and
pagoda: https://truongquangtrong.quangngai.gov.vn/tin-tuc/phuong-truong-quang-trong-trien-khai-cong-tac-bao-dam-an-ninh-trat-tu-tap-trung-nguoi-lang-thang-xin-an-dip-ram-thang-gi2.html
A recognition seed is not an approved geographic or operational claim.
"""
import unittest

from coverage_registry import current_province_for_place
from knowledge_recognition import recognize


class ThienAnIdentityScopeTests(unittest.TestCase):
    def test_pagoda_is_a_distinct_search_only_identity(self):
        entity = recognize("Chùa Thiên Ấn ở đâu?")["entities"]
        self.assertEqual(len(entity), 1)
        entity = entity[0]
        self.assertEqual(entity["entity_id"], "poi:thien-an-pagoda-quang-ngai")
        self.assertEqual(entity["name"], "Chùa Thiên Ấn")
        self.assertEqual(entity["recognition_status"], "NAME_REFERENCE")
        self.assertFalse(entity.get("province"))
        self.assertFalse(entity.get("admin_code"))
        self.assertIsNone(current_province_for_place(entity))

    def test_existing_mountain_identity_not_reassigned(self):
        entity = recognize("Núi Thiên Ấn ở đâu?")["entities"]
        self.assertEqual(len(entity), 1)
        self.assertEqual(entity[0]["entity_id"], "poi:thien-an-mountain-quang-ngai")
        self.assertIsNone(current_province_for_place(entity[0]))

    def test_distinct_explicit_names_in_one_query(self):
        result = recognize("Chùa Thiên Ấn và núi Thiên Ấn khác nhau thế nào?")
        self.assertEqual({e["entity_id"] for e in result["entities"]},
                         {"poi:thien-an-pagoda-quang-ngai", "poi:thien-an-mountain-quang-ngai"})
        self.assertFalse(result["ambiguities"])


if __name__ == "__main__":
    unittest.main()
