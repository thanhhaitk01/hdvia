import json
import unittest
from pathlib import Path

from knowledge_health import KnowledgeHealth


class WarehouseSeedHealthRegressionTests(unittest.TestCase):
    def test_health_normalizes_persisted_legacy_and_linked_records(self):
        rows = [
            {
                "kind": "knowledge",
                "status": "ACTIVE",
                "updated_at": "2026-12-05T00:00:00Z",
                "payload_json": json.dumps({
                    "knowledge_id": "kn:hoi-an",
                    "destination_id": "dst:hoi-an",
                    "place": "Hội An",
                    "content": "Hội An là đô thị di sản và thương cảng cổ.",
                    "source": "HDVIA curated seed",
                    "status": "ACTIVE",
                }),
            },
            {
                "kind": "guide_scripts",
                "status": "PUBLISHED",
                "updated_at": "2026-12-04T00:00:00Z",
                "payload_json": json.dumps({
                    "title": "Thuyết minh Chùa Cầu",
                    "place": "Hội An",
                    "content": "Chùa Cầu là công trình kiến trúc tiêu biểu của phố cổ.",
                    "source": "HDVIA guide seed",
                }),
            },
            {
                "kind": "knowledge",
                "status": "CANDIDATE",
                "payload_json": json.dumps({"place": "Huế", "content": "Chưa được duyệt."}),
            },
            {
                "kind": "knowledge",
                "status": "ACTIVE",
                "payload_json": "{malformed",
            },
        ]
        records = KnowledgeHealth.normalize_records(rows)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["entity_id"], "dst:hoi-an")
        self.assertEqual(records[1]["entity_id"], "Hội An")
        score = KnowledgeHealth().score(records)
        self.assertEqual(score["records"], 2)
        self.assertEqual(score["coverage"], 1.0)
        self.assertEqual(score["provenance"], 1.0)

    def test_shared_warehouse_seed_bootstrap_uses_stable_ids_not_kind_counts(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        core_start = source.index("core_seed_data = core_seed()")
        core_end = source.index("# Additive autonomous knowledge/media bootstrap", core_start)
        core_block = source[core_start:core_end]
        self.assertIn("CORE_ID_FIELDS[kind]", core_block)
        self.assertIn("existing_ids", core_block)
        self.assertNotIn("COUNT(*)", core_block)
        legacy_start = source.index("seed = warehouse_seed()")
        legacy_end = source.index("# Additive bootstrap for the linked 8-domain data core", legacy_start)
        legacy_block = source[legacy_start:legacy_end]
        self.assertIn("legacy_id_fields", legacy_block)
        self.assertIn("existing_ids", legacy_block)
        self.assertNotIn("COUNT(*)", legacy_block)

    def test_health_endpoint_scores_real_active_warehouse_rows(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        route_start = source.index("def hdvia_intelligence_health():")
        route_end = source.index('@app.route("/api/hdvia/intelligence/learning-loop"', route_start)
        block = source[route_start:route_end]
        self.assertIn("SELECT kind,payload_json,status,updated_at FROM warehouse_records", block)
        self.assertIn("normalize_records(rows)", block)
        self.assertIn("hdvia21_orchestrator.health(health_records)", block)


if __name__ == "__main__":
    unittest.main()


    def test_auto_seed_tracks_ids_within_each_import_batch(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        assert source.count("_existing.add(_rid)") == 2
        assert source.count("if _rid and _rid not in _existing:") == 2
