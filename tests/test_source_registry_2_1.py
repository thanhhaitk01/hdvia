import unittest
from source_registry import list_sources, source_keys_for, status
from research_brain import ResearchBrain

class TestSourceRegistry21(unittest.TestCase):
    def test_registry_has_tourism_sources(self):
        keys = {x["key"] for x in list_sources(domain="TOURISM")}
        for required in {"openstreetmap", "wikidata", "wikipedia", "opentripmap", "traveltype", "unesco"}:
            self.assertIn(required, keys)

    def test_weather_and_media_sources_are_routed(self):
        self.assertIn("open_meteo", source_keys_for("WEATHER"))
        self.assertIn("wikimedia_commons", source_keys_for("MEDIA"))
        self.assertIn("openverse", source_keys_for("MEDIA"))

    def test_research_brain_uses_registry(self):
        task = {"domain":"HISTORY","question":"Lịch sử Hội An là gì?","entity":"Hội An","entity_id":"e1"}
        planned = ResearchBrain().plan([task], max_tasks=1)[0]
        self.assertIn("wikidata", planned["sources"])
        self.assertIn("wikipedia", planned["sources"])
        self.assertIn("unesco", planned["sources"])

    def test_registry_status(self):
        st = status()
        self.assertTrue(st["ok"])
        self.assertGreaterEqual(st["source_count"], 10)

if __name__ == "__main__":
    unittest.main()
