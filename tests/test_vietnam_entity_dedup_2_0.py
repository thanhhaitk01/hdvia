import unittest
from entity_resolution import deduplicate_places, canonical_place_key

class TestVietnamEntityDedup20(unittest.TestCase):
    def test_phong_nha_aliases_collapse(self):
        rows = [
            {"name": "Phong Nha"},
            {"name": "Phong Nha - Kẻ Bàng"},
            {"name": "Phong Nha Ke Bang"},
        ]
        out = deduplicate_places(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["name"], "Phong Nha - Kẻ Bàng")

    def test_same_entity_id_collapses_different_labels(self):
        rows = [
            {"name": "Phong Nha", "entity_id": "Q47476", "overview": "A"},
            {"name": "Phong Nha-Ke Bang", "entity_id": "Q47476", "image_url": "x"},
        ]
        out = deduplicate_places(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["overview"], "A")
        self.assertEqual(out[0]["image_url"], "x")

    def test_distinct_pois_are_not_collapsed(self):
        rows = [
            {"name": "Phong Nha Cave", "lat": 17.556, "lon": 106.150},
            {"name": "Phong Nha Tourism Center", "lat": 17.565, "lon": 106.150},
        ]
        self.assertEqual(len(deduplicate_places(rows)), 2)

    def test_same_name_keeps_distinct_coordinate_scopes(self):
        rows = [
            {"name": "An Bình", "lat": 11, "lon": 108},
            {"name": "An Bình", "lat": 16, "lon": 108},
            {"name": "An Binh", "lat": 11.001, "lon": 108},
        ]
        self.assertEqual([item["lat"] for item in deduplicate_places(rows)], [11, 16])

if __name__ == "__main__":
    unittest.main()
