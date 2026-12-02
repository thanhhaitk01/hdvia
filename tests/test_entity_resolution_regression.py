import unittest
from entity_resolution import EntityResolver


class FakeAdapter:
    def __init__(self, rows):
        self.rows = rows

    def wikidata(self, query, limit=5):
        return {"ok": True, "data": {"search": self.rows.get(query, [])}}


class TestEntityResolutionRegression(unittest.TestCase):
    def test_hanoi_prefers_vietnam_destination_over_unrelated_alias(self):
        adapter = FakeAdapter({
            "Hà Nội": [
                {"id": "Q55333364", "label": "Hong Linh Ha Tinh F.C.", "description": "Vietnamese football club", "match": {"language": "en", "text": "Hà Nội B F.C."}},
                {"id": "Q1858", "label": "Hanoi", "description": "capital city of Vietnam"},
            ]
        })
        r = EntityResolver(adapter).resolve("Hà Nội")
        self.assertEqual(r["wikidata"]["id"], "Q1858")
        self.assertIn("vietnam", (r["wikidata"]["description"] or "").lower())

    def test_unrelated_entity_does_not_beat_vietnam_place(self):
        adapter = FakeAdapter({
            "Quy Nhơn": [
                {"id": "Q999", "label": "Quy Nhon FC", "description": "football club"},
                {"id": "Q3768", "label": "Quy Nhon", "description": "city in Vietnam"},
            ]
        })
        r = EntityResolver(adapter).resolve("Quy Nhơn")
        self.assertEqual(r["wikidata"]["id"], "Q3768")


if __name__ == "__main__":
    unittest.main()
