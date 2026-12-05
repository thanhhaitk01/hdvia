import unittest

from continuous_knowledge_media_engine import resolve_core_linkage


class ContinuousKnowledgeLinkageTests(unittest.TestCase):
    def setUp(self):
        self.core = {
            "destinations": [
                {"destination_id": "dst:hoi-an", "name": "Hội An", "slug": "hoi-an", "admin_id": "adm:48"}
            ],
            "administrative": [
                {"admin_id": "adm:01", "name": "Thành phố Hà Nội", "slug": "ha-noi", "aliases": ["Hà Nội"]},
                {"admin_id": "adm:48", "name": "Thành phố Đà Nẵng", "slug": "da-nang",
                 "aliases": ["Đà Nẵng", "Quảng Nam", "Hội An"], "formed_from": ["Đà Nẵng", "Quảng Nam"]},
            ],
        }

    def test_existing_destination_uses_its_canonical_id(self):
        self.assertEqual(resolve_core_linkage("Hội An", self.core), ("dst:hoi-an", "adm:48"))

    def test_administrative_alias_uses_existing_admin_id(self):
        self.assertEqual(resolve_core_linkage("Hà Nội", self.core), (None, "adm:01"))

    def test_unknown_poi_does_not_get_a_fabricated_destination_id(self):
        self.assertEqual(resolve_core_linkage("Lăng Khải Định", self.core), (None, None))

    def test_ambiguous_admin_alias_is_not_linked(self):
        self.core["administrative"].append({
            "admin_id": "adm:99", "name": "Đơn vị thử nghiệm", "aliases": ["Hà Nội"]
        })
        self.assertEqual(resolve_core_linkage("Hà Nội", self.core), (None, None))


if __name__ == "__main__":
    unittest.main()
