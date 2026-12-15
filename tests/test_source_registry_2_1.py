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


    def test_adaptive_followups_do_not_collide_across_places_or_domains(self):
        from adaptive_research_engine import AdaptiveResearchEngine
        engine = AdaptiveResearchEngine()
        questions = []
        for name, eid in [("Cái Răng", "poi-name:cai-rang"), ("Làng rau Trà Quế", "96d635b3b9053bd6aa45")]:
            questions.extend(engine.followups(
                {"entity": name, "entity_id": eid, "domain": "CURRENT"},
                {"status": "UNVERIFIED"}))
        tasks = ResearchBrain().plan(questions)
        self.assertEqual(len(tasks), 6)
        self.assertEqual(len({t["task_id"] for t in tasks}), 6)
        self.assertEqual([t["task_id"] for t in tasks],
                         [t["task_id"] for t in ResearchBrain().plan(questions)])
        q = dict(questions[0])
        q["domain"] = "HISTORY"
        self.assertNotEqual(tasks[0]["task_id"], ResearchBrain().plan([q])[0]["task_id"])

    def test_explicit_question_id_remains_compatible(self):
        from research_brain import tid
        row = {"question_id":"q:existing", "question":"Câu hỏi", "entity_id":"place-a"}
        self.assertEqual(ResearchBrain().plan([row])[0]["task_id"], tid("q:existing"))

    def test_registry_status(self):
        st = status()
        self.assertTrue(st["ok"])
        self.assertGreaterEqual(st["source_count"], 10)

if __name__ == "__main__":
    unittest.main()


def test_duplicate_wikimedia_endpoint_not_planned_twice():
    from source_registry import SOURCES,source_keys_for
    assert "wikimedia_vi" in SOURCES
    keys=source_keys_for("HISTORY")
    assert "wikipedia" in keys and "wikimedia_vi" not in keys
