import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from question_brain import QuestionBrain
from research_brain import ResearchBrain
from source_research_engine import _resolve_coordinates


class ResearchCoordinateContextTest(unittest.TestCase):
    def test_coordinates_flow_from_entity_to_question_and_research_task(self):
        entity = {
            "entity_id": "dn-1", "name": "Đà Nẵng", "lat": 16.0544,
            "lon": 108.2022, "province": "Đà Nẵng", "entity_type": "CITY",
        }
        questions = QuestionBrain().generate(entity, domains=["WEATHER"], limit=80)
        weather_question = next(row for row in questions if row["domain"] == "WEATHER")
        self.assertEqual(weather_question["lat"], 16.0544)
        self.assertEqual(weather_question["lon"], 108.2022)
        tasks = ResearchBrain().plan([weather_question])
        self.assertEqual(tasks[0]["lat"], 16.0544)
        self.assertEqual(tasks[0]["lon"], 108.2022)
        self.assertEqual(tasks[0]["entity_id"], "dn-1")

    def test_external_geocoding_accepts_only_one_exact_vietnam_match(self):
        payload = {"ok": True, "data": {"results": [{
            "name": "Đà Nẵng", "country_code": "VN",
            "latitude": 16.0544, "longitude": 108.2022,
        }]}}
        with patch("source_research_engine._catalog_coordinates", return_value=None), patch("source_research_engine.geocode", return_value=payload):
            self.assertEqual(
                _resolve_coordinates("Đà Nẵng", {}),
                (16.0544, 108.2022, "OPEN_METEO_GEOCODING"),
            )

    def test_ambiguous_geocoding_is_rejected(self):
        payload = {"ok": True, "data": {"results": [
            {"name": "Đà Nẵng", "country_code": "VN", "latitude": 16.05, "longitude": 108.20},
            {"name": "Đà Nẵng", "country_code": "VN", "latitude": 15.95, "longitude": 108.10},
        ]}}
        with patch("source_research_engine._catalog_coordinates", return_value=None), patch("source_research_engine.geocode", return_value=payload):
            self.assertIsNone(_resolve_coordinates("Đà Nẵng", {}))

    @patch.dict("os.environ", HDVIA_LIVE_GEOCODING="1")
    def test_conversation_and_research_share_exact_geocode_gate(self):
        from conversation_engine import ConversationIntelligenceEngine
        from api_adapters import OpenAPIAdapter
        e=ConversationIntelligenceEngine()
        adapter_patch=patch("conversation_engine.OPEN_API_ADAPTER",OpenAPIAdapter())
        adapter_patch.start()
        self.addCleanup(adapter_patch.stop)
        place={"name":"Đà Nẵng","entity_id":"dst:da-nang"}
        good={"name":"Đà Nẵng","country_code":"VN","latitude":16.05,"longitude":108.20}
        foreign={**good,"country_code":"US","latitude":35,"longitude":-80}
        wrong={**good,"name":"Hội An"}
        duplicate={**good,"latitude":16.4}
        with patch("api_adapters.open_meteo_geocode",return_value={"ok":True,"data":{"results":[foreign,good,duplicate]}}):
            self.assertEqual(e._coordinates_for_place(place),(None,None))
        with patch("api_adapters.open_meteo_geocode",return_value={"ok":True,"data":{"results":[foreign,wrong,good]}}) as lookup:
            self.assertEqual(e._coordinates_for_place(place),(16.05,108.20))
            lookup.assert_called_once_with("Đà Nẵng",5,"vi")
        with patch("api_adapters.open_meteo_geocode",side_effect=AssertionError("unexpected request")):
            self.assertEqual(e._coordinates_for_place(place),(16.05,108.20))
        with patch("api_adapters.open_meteo_geocode",return_value={"ok":True,"data":{"results":[foreign]}}):
            self.assertEqual(e._coordinates_for_place({**place,"entity_id":"other"}),(None,None))

    def test_coordinate_index_joins_only_unique_high_confidence_records(self):
        import autonomous_learning_loop as loop
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            warehouse = root / "data" / "warehouse"
            acquisition = root / "data" / "acquisition"
            warehouse.mkdir(parents=True)
            acquisition.mkdir(parents=True)
            (warehouse / "entity_registry.json").write_text(json.dumps({
                "entities": [{"name": "Đà Nẵng"}, {"name": "Tràng An"}]
            }, ensure_ascii=False), encoding="utf-8")
            (warehouse / "coordinate_index.json").write_text(json.dumps({
                "records": {
                    "đà nẵng": {"name":"Đà Nẵng","lat":16.06814,"lon":108.222427,
                                "source":"open_meteo+osm","confidence":"HIGH"},
                    "tràng an": {"name":"Tràng An","lat":21.0994752,"lon":106.537342,
                                 "source":"osm_nominatim","confidence":"MEDIUM"},
                }
            }, ensure_ascii=False), encoding="utf-8")
            with patch.object(loop, "BASE", root):
                entities = {row["name"]: row for row in loop.discover_entities()}
            self.assertEqual(entities["Đà Nẵng"]["lat"], 16.06814)
            self.assertEqual(entities["Đà Nẵng"]["lon"], 108.222427)
            self.assertIsNone(entities["Tràng An"].get("lat"))
            self.assertIsNone(entities["Tràng An"].get("lon"))

    def test_partial_embedded_coordinates_are_not_silently_replaced(self):
        import autonomous_learning_loop as loop
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            warehouse = root / "data" / "warehouse"
            acquisition = root / "data" / "acquisition"
            warehouse.mkdir(parents=True)
            acquisition.mkdir(parents=True)
            (warehouse / "entity_registry.json").write_text(json.dumps({
                "entities": [{"name":"Đà Nẵng","lat":16.2}]
            }, ensure_ascii=False), encoding="utf-8")
            (warehouse / "coordinate_index.json").write_text(json.dumps({
                "records": {"đà nẵng":{"name":"Đà Nẵng","lat":16.06814,"lon":108.222427,
                                       "source":"open_meteo+osm","confidence":"HIGH"}}
            }, ensure_ascii=False), encoding="utf-8")
            with patch.object(loop, "BASE", root):
                entity = loop.discover_entities()[0]
            self.assertIsNone(entity.get("lat"))
            self.assertIsNone(entity.get("lon"))
            self.assertTrue(entity["coordinate_resolution_required"])


if __name__ == "__main__":
    unittest.main()
