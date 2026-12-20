from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import self_qa_engine
from conversation_engine import ConversationIntelligenceEngine, _clean_user_answer, INTENTS, _has_term, _norm
from self_qa_loop import evaluate_case, _domain_aliases, SelfQALoop
from coverage_registry import resolve_known_place
from question_brain import QuestionBrain
from smart_knowledge_acquisition import _mapping, _provider_rows
from research_completion_ledger import ResearchCompletionLedger
from scripts.refresh_data_manifest import build_manifest
import source_research_engine as source_research_module


class ConversationRoutingRegressionTests(unittest.TestCase):
    def test_history_formation_question_routes_to_history(self):
        engine = ConversationIntelligenceEngine()
        query = "Các mốc hình thành và biến đổi quan trọng của Việt Nam là gì?"
        intents = engine.detect_intents(query)
        self.assertIn("HISTORY", intents)
        self.assertEqual(engine._primary_intent(query, intents), "HISTORY")

    def test_thoi_diem_does_not_false_match_religion_tho(self):
        engine = ConversationIntelligenceEngine()
        query = "Du khách nên tham quan Việt Nam vào thời điểm nào?"
        normalized = _norm(query)
        religion_matches = [term for term in INTENTS["RELIGION"] if _has_term(normalized, term)]
        self.assertEqual(religion_matches, [], f"Unexpected religion matches: {religion_matches}; query={normalized!r}")
        intents = engine.detect_intents(query)
        self.assertNotIn("RELIGION", intents)

    def test_public_answer_removes_bare_discovery_term(self):
        lines = _clean_user_answer([
            "Danh mục này dùng làm nguồn discovery cho hệ thống.",
            "Huế nổi bật với Quần thể di tích Cố đô Huế.",
        ])
        self.assertEqual(lines, ["Huế nổi bật với Quần thể di tích Cố đô Huế."])

    def test_general_vietnam_answer_may_name_major_cities(self):
        result = evaluate_case(
            "Việt Nam là gì?",
            "GENERAL_QA",
            {
                "intent": "GENERAL_QA",
                "answer": "Việt Nam là một quốc gia có các trung tâm lớn như Hà Nội, Huế và Đà Nẵng.",
            },
        )
        self.assertNotIn("unrelated_context", result["failures"])

    def test_event_and_service_domain_aliases(self):
        self.assertIn("FESTIVAL", _domain_aliases("EVENT"))
        self.assertIn("ACCOMMODATION", _domain_aliases("SERVICE"))


class PlaceContextRegressionTests(unittest.TestCase):
    def test_hoi_an_resolves_to_current_admin_parent(self):
        places = resolve_known_place("Hội An")
        place = next(item for item in places if item.get("name") == "Hội An")
        self.assertEqual(place["admin_unit"], "Thành phố Đà Nẵng")
        self.assertEqual(place["admin_type"], "thành phố")
        self.assertEqual(place["admin_region"], "Miền Trung")

    def test_hcm_alias_resolves_to_destination_catalog_coordinates(self):
        places = resolve_known_place("Thành phố Hồ Chí Minh")
        place = next(item for item in places if item.get("name") == "TP. Hồ Chí Minh")
        catalog = place.get("catalog") or {}
        self.assertIsNotNone(catalog.get("lat"))
        self.assertIsNotNone(catalog.get("lon"))
        self.assertEqual(place["admin_unit"], "Thành phố Hồ Chí Minh")

    def test_route_place_resolution_preserves_origin_destination_order(self):
        places = resolve_known_place("Từ Đà Nẵng đến Hội An")
        self.assertEqual([item["name"] for item in places[:2]], ["Đà Nẵng", "Hội An"])

    @patch.dict("os.environ", HDVIA_LIVE_GEOCODING="1")
    def test_geocode_fallback_is_cached_for_places_without_coordinates(self):
        from api_adapters import OpenAPIAdapter
        engine = ConversationIntelligenceEngine()
        with patch("conversation_engine.OPEN_API_ADAPTER", OpenAPIAdapter()), patch("api_adapters.open_meteo_geocode", return_value={
            "ok": True,
            "data": {"results": [{"name": "Quảng Ngãi", "country_code": "VN", "latitude": 15.12, "longitude": 108.80}]},
        }) as geocode_mock:
            first = engine._coordinates_for_place({"name": "Quảng Ngãi"})
            second = engine._coordinates_for_place({"name": "Quảng Ngãi"})
        self.assertEqual(first, (15.12, 108.80))
        self.assertEqual(second, first)
        geocode_mock.assert_called_once()

    @patch.dict("os.environ", HDVIA_LIVE_GEOCODING="1")
    def test_geocode_incomplete_identity_is_not_cached_as_a_location(self):
        from api_adapters import OpenAPIAdapter
        engine = ConversationIntelligenceEngine()
        adapter=OpenAPIAdapter()
        adapter_patch=patch("conversation_engine.OPEN_API_ADAPTER",adapter)
        adapter_patch.start()
        self.addCleanup(adapter_patch.stop)
        place = {"name": "Quảng Ngãi"}
        with patch("api_adapters.open_meteo_geocode", return_value={
            "ok": True, "data": {"results": [{"latitude": 15.12, "longitude": 108.80}]},
        }):
            self.assertEqual(engine._coordinates_for_place(place), (None, None))
        with patch("api_adapters.open_meteo_geocode", return_value={
            "ok": True, "data": {"results": [{"name": "Quảng Ngãi", "country_code": "VN",
                                              "latitude": 15.12, "longitude": 108.80}]},
        }) as lookup:
            self.assertEqual(engine._coordinates_for_place(place), (15.12, 108.80))
            lookup.assert_called_once()

    @patch.dict("os.environ", HDVIA_LIVE_GEOCODING="1")
    def test_weather_uses_geocoding_when_place_has_no_cached_coordinates(self):
        from api_adapters import OpenAPIAdapter
        engine = ConversationIntelligenceEngine()
        today = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
        with patch.dict("os.environ", {
            "HDVIA_AUTO_ENTITY_RESOLVE": "0",
            "HDVIA_AUTO_KNOWLEDGE_ENRICH": "0",
            "HDVIA_LIVE_WEATHER": "1",
        }):
            adapter = OpenAPIAdapter()
            with patch("conversation_engine.OPEN_API_ADAPTER", adapter), \
                 patch("api_adapters.open_meteo_geocode", return_value={
                     "ok": True,
                     "data": {"results": [{"name": "Quảng Ngãi", "country_code": "VN", "latitude": 15.12, "longitude": 108.80}]},
                 }) as geocode_mock, \
                 patch("api_adapters.open_meteo_weather", return_value={
                     "ok": True,
                     "data": {"daily": {
                         "time": [today],
                         "temperature_2m_min": [24],
                         "temperature_2m_max": [31],
                         "precipitation_probability_max": [20],
                         "wind_speed_10m_max": [18],
                     }},
                 }) as weather_mock:
                result = engine.answer("Thời tiết hiện tại và dự báo sắp tới tại Quảng Ngãi thế nào?")
        self.assertEqual(result["data_status"], "LIVE")
        self.assertIn("31°C", result["answer"])
        geocode_mock.assert_called_once()
        weather_mock.assert_called_once_with(15.12, 108.8, 7)

    def test_generated_questions_always_include_their_place(self):
        questions = QuestionBrain().generate(
            {"name": "Đà Nẵng", "entity_id": "test-danang"},
            limit=80,
        )
        self.assertTrue(questions)
        missing_context = [
            row["question"] for row in questions
            if "đà nẵng" not in row["question"].lower()
        ]
        self.assertEqual(missing_context, [])

    def test_geography_answer_uses_current_admin_parent_and_pois(self):
        engine = ConversationIntelligenceEngine()
        with patch.dict("os.environ", {
            "HDVIA_AUTO_ENTITY_RESOLVE": "0",
            "HDVIA_AUTO_KNOWLEDGE_ENRICH": "0",
        }):
            result = engine.answer("Địa điểm Hội An nằm chính xác ở đâu và thuộc đơn vị hành chính nào?")
            poi_result = engine.answer("Các địa danh/POI quan trọng lân cận Hội An là gì?")
        answer = result["answer"].lower()
        self.assertIn("thành phố đà nẵng", answer)
        self.assertIn("đơn vị hành chính", answer)
        self.assertTrue(poi_result["answer"].strip())
        self.assertIn("poi", poi_result["answer"].lower())

    def test_safety_and_service_gaps_never_return_empty_answers(self):
        engine = ConversationIntelligenceEngine()
        with patch.dict("os.environ", {
            "HDVIA_AUTO_ENTITY_RESOLVE": "0",
            "HDVIA_AUTO_KNOWLEDGE_ENRICH": "0",
        }):
            safety = engine.answer("Tại Đà Nẵng, có hạn chế, quy định hoặc thay đổi vận hành nào cần kiểm tra trước chuyến đi?")
            service = engine.answer("Gần Đà Nẵng, có nhà hàng, lưu trú, mua sắm hoặc dịch vụ hỗ trợ đáng tin cậy nào?")
        self.assertTrue(safety["answer"].strip())
        self.assertTrue(service["answer"].strip())


class DomainScopedKnowledgeTests(unittest.TestCase):
    def test_history_answer_uses_history_catalog_field_only(self):
        engine = ConversationIntelligenceEngine()
        with patch.dict("os.environ", {"HDVIA_AUTO_KNOWLEDGE_ENRICH": "0"}):
            result = engine.answer("Lịch sử hình thành và các mốc quan trọng của Đà Nẵng là gì?")
        answer = result["answer"].lower()
        self.assertIn("lịch sử giao thương", answer)
        self.assertNotIn("mì quảng", answer)
        self.assertNotIn("khung điều hành hành trình", answer)

    def test_architecture_gap_does_not_fall_back_to_food_or_route_summary(self):
        engine = ConversationIntelligenceEngine()
        other_topics = [
            {"id": "food", "destination": "Đà Nẵng", "category": "Ẩm thực",
             "summary": "Mì Quảng", "status": "VERIFIED"},
            {"id": "religion", "destination": "Đà Nẵng", "domain": "RELIGION",
             "source_type": "curated_official_reference", "status": "VERIFIED",
             "summary": "Công trình Phật giáo gắn với lễ vía."},
            {"id": "route", "destination": "Đà Nẵng", "domain": "RELATIONSHIPS",
             "source_type": "curated_official_reference", "status": "VERIFIED",
             "summary": "Khung điều hành hành trình qua các công trình."},
            {"id": "untagged", "destination": "Đà Nẵng", "category": "Kiến trúc",
             "source_type": "curated_official_reference", "status": "VERIFIED",
             "summary": "Nội dung chưa được phân loại."},
        ]
        with patch.dict("os.environ", {"HDVIA_AUTO_KNOWLEDGE_ENRICH": "0", "HDVIA_AI_AUTO_ENRICH": "0"}), \
             patch.object(engine, "resolve_places", return_value=[{"name": "Đà Nẵng"}]), \
             patch("conversation_engine.search_knowledge", return_value=other_topics), \
             patch("conversation_engine.exact_place_claims", return_value=other_topics), \
             patch("conversation_engine.catalog_entries", return_value=[]):
            result = engine.answer("Những đặc điểm kiến trúc đáng chú ý của Đà Nẵng là gì?")
        answer = result["answer"].lower()
        self.assertEqual(result["data_status"], "UNKNOWN")
        self.assertIn("chưa có đủ bằng chứng chuyên đề", answer)
        for unrelated in ("mì quảng", "khung điều hành hành trình", "lễ vía", "nội dung chưa được phân loại"):
            self.assertNotIn(unrelated, answer)
        self.assertFalse(result.get("knowledge_evidence"))

    def test_architecture_uses_only_tagged_architecture_claim_when_available(self):
        engine = ConversationIntelligenceEngine()
        with patch.dict("os.environ", {"HDVIA_AUTO_KNOWLEDGE_ENRICH": "0", "HDVIA_AI_AUTO_ENRICH": "0"}):
            result = engine.answer("Những đặc điểm kiến trúc đáng chú ý của Đà Nẵng là gì?")
        answer = result["answer"].lower()
        self.assertEqual(result["intent"], "ARCHITECTURE")
        self.assertIn("không gian chùa và hang động ngũ hành sơn", answer)
        for unrelated in ("tín ngưỡng tại ngũ hành sơn", "lễ vía", "sơn trà và ngũ hành sơn", "mì quảng", "khung điều hành hành trình"):
            self.assertNotIn(unrelated, answer)
        self.assertTrue(result.get("knowledge_evidence"))

    def test_all_curated_official_claims_are_explicitly_scoped(self):
        from knowledge_layer import load_knowledge
        from conversation_engine import _knowledge_fact_for_domain
        for row in load_knowledge().get("entries", []):
            if row.get("source_type") != "curated_official_reference":
                continue
            self.assertTrue(row.get("domain"), row.get("id"))
            self.assertTrue(_knowledge_fact_for_domain(row, row["domain"]), row.get("id"))
            for domain in ("GEOGRAPHY", "ARCHITECTURE", "RELIGION", "PEOPLE", "RELATIONSHIPS", "FESTIVAL", "SERVICE", "CURRENT_STATUS"):
                if domain != row["domain"]:
                    self.assertEqual(_knowledge_fact_for_domain(row, domain), "", (row.get("id"), domain))

    def test_media_gap_does_not_return_unrelated_destination_text(self):
        engine = ConversationIntelligenceEngine()
        with patch.dict("os.environ", {"HDVIA_AUTO_KNOWLEDGE_ENRICH": "0"}):
            result = engine.answer("Ảnh/video đại diện nào xác thực đúng Đà Nẵng và có nguồn rõ ràng?")
        answer = result["answer"].lower()
        self.assertIn("hình ảnh và tư liệu truyền thông", answer)
        self.assertNotIn("mì quảng", answer)
        self.assertNotIn("ẩm thực hội an", answer)

class MultiEntitySelfQATests(unittest.TestCase):
    def test_run_many_distributes_total_question_budget(self):
        class FakeBrain:
            def generate(self, entity, *, existing_questions=(), domains=None, limit=80):
                return [
                    {
                        "question": f"{entity['name']} là gì?",
                        "domain": "GENERAL_QA",
                    }
                    for _ in range(limit)
                ]

        class FakeEngine:
            def answer(self, query):
                return {
                    "answer": "Đây là một khái niệm.",
                    "intent": "GENERAL_QA",
                    "places": [],
                }

        loop = SelfQALoop(engine=FakeEngine(), brain=FakeBrain())
        report = loop.run_many(
            [
                {"name": "Đà Nẵng", "entity_id": "danang"},
                {"name": "Huế", "entity_id": "hue"},
            ],
            limit=3,
            save_report=False,
        )
        self.assertEqual(report["question_budget"], 3)
        self.assertEqual(report["questions_generated"], 3)
        self.assertEqual(report["questions_evaluated"], 3)
        self.assertEqual(report["passed"], 3)
        self.assertEqual(len(report["entity_reports"]), 2)

class SourceResearchCoordinateTests(unittest.TestCase):
    def test_catalog_coordinates_are_used_before_live_weather_fetch(self):
        engine = source_research_module.SourceResearchEngine()
        engine.connector_manager.can_collect = lambda _source: True
        seen = {}
        def fake_weather(lat, lon, days):
            seen.update({"lat": lat, "lon": lon, "days": days})
            return {"ok": True, "provider": "open_meteo", "data": {"daily": {"time": ["2026-12-05"]}}}
        with patch.object(source_research_module, "source_keys_for", return_value=["open_meteo"]), \
             patch.object(source_research_module, "weather", side_effect=fake_weather):
            result = engine.collect(
                {"entity": "Đà Nẵng", "question": "Thời tiết hiện tại thế nào?", "domain": "WEATHER"},
                limit=1,
            )
        self.assertEqual(result["coordinate_resolution"], "DESTINATION_CATALOG")
        self.assertAlmostEqual(seen["lat"], 16.0544)
        self.assertAlmostEqual(seen["lon"], 108.2022)
        self.assertEqual(result["observation_count"], 1)

    def test_external_geocoding_is_fallback_for_uncatalogued_entity(self):
        with patch.object(source_research_module, "_catalog_coordinates", return_value=None), \
             patch.object(source_research_module, "geocode", return_value={
                 "ok": True,
                 "data": {"results": [{
                     "name": "Địa danh thử nghiệm", "country_code": "VN",
                     "latitude": 10.123, "longitude": 106.456,
                 }]},
             }):
            result = source_research_module._resolve_coordinates("Địa danh thử nghiệm", {})
        self.assertEqual(result, (10.123, 106.456, "OPEN_METEO_GEOCODING"))


class ProviderPayloadNormalizationTests(unittest.TestCase):
    def test_mapping_unwraps_nested_list(self):
        self.assertEqual(_mapping([[[{"ok": True, "data": {"value": 7}}]]]), {
            "ok": True, "data": {"value": 7}
        })

    def test_provider_rows_unwraps_nested_provider_envelopes(self):
        payload = [[{"data": {"results": [{"latitude": 16.05, "longitude": 108.2}]}}]]
        rows = _provider_rows(payload, "results", ("latitude", "longitude"))
        self.assertEqual(rows, [{"latitude": 16.05, "longitude": 108.2}])


class ManifestRegressionTests(unittest.TestCase):
    def test_manifest_includes_jsonl_records_and_skips_invalid_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data" / "warehouse"
            data.mkdir(parents=True)
            (data / "research_memory.jsonl").write_text(
                '{"memory_id":"a"}\nnot-json\n{"memory_id":"b"}\n',
                encoding="utf-8",
            )
            (data / "seed.json").write_text('{"records":[1,2,3]}', encoding="utf-8")
            manifest = build_manifest(root)
            stores = manifest["stores"]
            self.assertEqual(stores["data/warehouse/research_memory.jsonl"]["record_count"], 2)
            self.assertEqual(stores["data/warehouse/seed.json"]["record_count"], 3)
            self.assertEqual(manifest["schema_version"], "1.1.0")

    def test_missing_runtime_jsonl_is_warning_not_silent_pass(self):
        with tempfile.TemporaryDirectory(dir=self_qa_engine.ROOT / "data") as tmp:
            missing = Path(tmp) / "missing.jsonl"
            result = self_qa_engine.audit_jsonl(missing)
            self.assertIsNone(result["passed"])
            self.assertEqual(result["warning"], "store_not_materialized_in_repository")

class CompletionLedgerConcurrencyTests(unittest.TestCase):
    def test_concurrent_identical_marks_append_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = ResearchCompletionLedger(Path(tmp))
            task = {
                "task_id": "r:parallel",
                "entity": "Đà Nẵng",
                "entity_id": "danang",
                "question": "Lịch sử Đà Nẵng",
                "domain": "HISTORY",
            }
            with ThreadPoolExecutor(max_workers=12) as pool:
                results = list(pool.map(
                    lambda _: ledger.mark(
                        task,
                        {"decision": "RESEARCH_AGAIN"},
                        {"independent_sources": 1, "status": "CANDIDATE"},
                    ),
                    range(24),
                ))
            rows = [line for line in ledger.path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(sum(bool(row.get("idempotent")) for row in results), 23)

class ResearchMemoryAuditTests(unittest.TestCase):
    def _temp_jsonl(self, rows):
        temp_dir = tempfile.TemporaryDirectory(dir=self_qa_engine.ROOT / "data")
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / "research_memory.jsonl"
        path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
        return path

    def test_legacy_240_record_without_entity_is_valid(self):
        row = {
            "memory_id": "rm:legacy-1",
            "question": "Lịch sử hình thành địa danh này là gì?",
            "domain": "HISTORY",
            "decision": "RESEARCH_AGAIN",
            "source_stats": {"source_count": 1, "source_families": 1, "status": "CANDIDATE"},
            "version": "2.4.0",
        }
        result = self_qa_engine.audit_research_memory(self._temp_jsonl([row]))
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["failed_records"], 0)

    def test_current_repository_research_memory_passes_legacy_aware_audit(self):
        path = self_qa_engine.ROOT / "data" / "warehouse" / "research_memory.jsonl"
        result = self_qa_engine.audit_research_memory(path)
        self.assertTrue(result["exists"], result)
        self.assertGreaterEqual(result["records"], 36, result)
        self.assertTrue(result["passed"], result)

    def test_invalid_source_stats_is_rejected(self):
        row = {
            "memory_id": "rm:bad-1",
            "question": "Câu hỏi",
            "entity": "Đà Nẵng",
            "domain": "HISTORY",
            "decision": "RESEARCH_AGAIN",
            "source_stats": [],
        }
        result = self_qa_engine.audit_research_memory(self._temp_jsonl([row]))
        self.assertFalse(result["passed"])
        self.assertEqual(result["failed_records"], 1)

    def test_ledger_replay_ignores_observation_timestamp_but_checks_state(self):
        first = {
            "record_id": "rcr:stable",
            "completion_id": "rc:stable",
            "state_fingerprint": "state:same",
            "observed_at": "2026-12-02T00:00:00Z",
        }
        replay = {**first, "observed_at": "2026-12-03T00:00:00Z"}
        conflict = {**first, "state_fingerprint": "state:different"}
        path = self._temp_jsonl([first, replay])
        result = self_qa_engine.audit_unique_ids(
            path, "record_id", ("completion_id", "state_fingerprint")
        )
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["repeated_records"], 1)
        conflict_result = self_qa_engine.audit_unique_ids(
            self._temp_jsonl([first, conflict]),
            "record_id",
            ("completion_id", "state_fingerprint"),
        )
        self.assertFalse(conflict_result["passed"], conflict_result)

    def test_duplicate_id_only_fails_when_content_conflicts(self):
        row = {"memory_id": "rm:same", "question": "A"}
        identical = self_qa_engine.audit_unique_ids(self._temp_jsonl([row, row]), "memory_id")
        conflicting = self_qa_engine.audit_unique_ids(
            self._temp_jsonl([row, {"memory_id": "rm:same", "question": "B"}]),
            "memory_id",
        )
        self.assertTrue(identical["passed"], identical)
        self.assertFalse(conflicting["passed"], conflicting)


if __name__ == "__main__":
    unittest.main()


def test_source_research_geocoding_requires_exact_unique_vietnam_match():
    from unittest.mock import patch
    from source_research_engine import _resolve_coordinates

    valid = {"ok": True, "data": {"results": [{
        "name": "Da Nang", "country_code": "VN",
        "latitude": 16.0544, "longitude": 108.2022,
    }]}}
    # Exercise the external fallback explicitly; Đà Nẵng normally resolves
    # from the catalog before any geocoder request.
    with patch("source_research_engine._catalog_coordinates", return_value=None), \
         patch("source_research_engine.geocode", return_value=valid) as geocoder:
        assert _resolve_coordinates("Đà Nẵng", {}) == (
            16.0544, 108.2022, "OPEN_METEO_GEOCODING"
        )
        geocoder.assert_called_once_with("Đà Nẵng", count=5, language="vi")

    wrong_country = {"ok": True, "data": {"results": [{
        "name": "Địa danh thử nghiệm", "country_code": "US",
        "latitude": 35.0, "longitude": -80.0,
    }]}}
    with patch("source_research_engine._catalog_coordinates", return_value=None), \
         patch("source_research_engine.geocode", return_value=wrong_country):
        assert _resolve_coordinates("Địa danh thử nghiệm", {}) is None

    ambiguous = {"ok": True, "data": {"results": [
        {"name": "Địa danh thử nghiệm", "country_code": "VN", "latitude": 15.0, "longitude": 108.0},
        {"name": "Địa danh thử nghiệm", "country_code": "VN", "latitude": 15.1, "longitude": 108.1},
    ]}}
    with patch("source_research_engine._catalog_coordinates", return_value=None), \
         patch("source_research_engine.geocode", return_value=ambiguous):
        assert _resolve_coordinates("Địa danh thử nghiệm", {}) is None

    # A failed provider response or another Vietnamese place is not evidence.
    for payload in (
        {**valid, "ok": False},
        {"ok": True, "data": {"results": [{
            "name": "Huế", "country_code": "VN",
            "latitude": 16.4637, "longitude": 107.5909,
        }]}},
    ):
        with patch("source_research_engine._catalog_coordinates", return_value=None), \
             patch("source_research_engine.geocode", return_value=payload):
            assert _resolve_coordinates("Đà Nẵng", {}) is None


def test_source_research_prefers_catalog_before_external_geocoding():
    from unittest.mock import patch
    from source_research_engine import _resolve_coordinates

    with patch("source_research_engine.geocode", side_effect=AssertionError("geocoder should not run")) as geocoder:
        result = _resolve_coordinates("Đà Nẵng", {})
        geocoder.assert_not_called()
    assert result == (16.0544, 108.2022, "DESTINATION_CATALOG")
