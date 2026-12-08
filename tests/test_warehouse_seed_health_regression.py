import json
import unittest
import sqlite3
from warehouse_bootstrap import insert_missing_warehouse_records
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
        core_end = source.index("# Bootstrap curated legacy records", core_start)
        core_block = source[core_start:core_end]
        self.assertIn("CORE_ID_FIELDS[kind]", core_block)
        self.assertIn("insert_missing_warehouse_records", core_block)
        self.assertNotIn("COUNT(*)", core_block)
        legacy_start = source.index("seed = warehouse_seed()")
        legacy_end = source.index("# Additive autonomous knowledge/media bootstrap", legacy_start)
        legacy_block = source[legacy_start:legacy_end]
        self.assertIn("legacy_identity_groups", legacy_block)
        self.assertIn("insert_missing_warehouse_records", legacy_block)
        self.assertNotIn("COUNT(*)", legacy_block)

    def test_health_endpoint_scores_real_active_warehouse_rows(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        route_start = source.index("def hdvia_intelligence_health():")
        route_end = source.index('@app.route("/api/hdvia/intelligence/learning-loop"', route_start)
        block = source[route_start:route_end]
        self.assertIn("SELECT kind,payload_json,status,updated_at FROM warehouse_records", block)
        self.assertIn("normalize_records(rows)", block)
        self.assertIn("hdvia21_orchestrator.health(health_records)", block)



    def test_seed_batch_deduplicates_stable_ids_and_is_idempotent(self):
        connection = sqlite3.connect(":memory:")
        connection.execute(
            "CREATE TABLE warehouse_records(kind TEXT, payload_json TEXT, status TEXT, "
            "created_by INTEGER, created_at TEXT, updated_at TEXT)"
        )
        batch = [
            {"knowledge_id": "kn:repeat", "content": "first"},
            {"knowledge_id": "kn:repeat", "content": "duplicate"},
            {"knowledge_id": "kn:unique", "content": "second"},
            {"content": "missing stable id"},
        ]
        now = lambda: "2026-12-06T00:00:00Z"
        inserted = insert_missing_warehouse_records(
            connection, kind="knowledge", id_field="knowledge_id",
            records=batch, admin_id=1, now=now
        )
        self.assertEqual(inserted, 2)
        stored = connection.execute(
            "SELECT payload_json FROM warehouse_records WHERE kind='knowledge'"
        ).fetchall()
        self.assertEqual(len(stored), 2)
        self.assertEqual(
            insert_missing_warehouse_records(
                connection, kind="knowledge", id_field="knowledge_id",
                records=batch, admin_id=1, now=now
            ),
            0,
        )
        connection.close()

    def test_legacy_and_core_records_share_natural_identity_without_overwrite(self):
        connection = sqlite3.connect(":memory:")
        connection.execute(
            "CREATE TABLE warehouse_records(kind TEXT, payload_json TEXT, status TEXT, "
            "created_by INTEGER, created_at TEXT, updated_at TEXT)"
        )
        now = lambda: "2026-12-06T00:00:00Z"
        self.assertEqual(
            insert_missing_warehouse_records(
                connection, kind="destinations", id_field="slug",
                identity_groups=(("slug",), ("destination_id",)),
                records=[{"slug": "hoi-an", "overview": "Legacy curated"}],
                admin_id=1, now=now, default_status="DRAFT"
            ),
            1,
        )
        self.assertEqual(
            insert_missing_warehouse_records(
                connection, kind="destinations", id_field="destination_id",
                identity_groups=(("destination_id",), ("slug",)),
                records=[{"destination_id": "dst:hoi-an", "slug": "hoi-an", "overview": "Core copy"}],
                admin_id=1, now=now
            ),
            0,
        )
        rows = connection.execute(
            "SELECT payload_json FROM warehouse_records WHERE kind='destinations'"
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(rows[0][0])["overview"], "Legacy curated")
        connection.close()

    def test_same_title_and_place_with_distinct_auto_revision_ids_is_preserved(self):
        connection = sqlite3.connect(":memory:")
        connection.execute(
            "CREATE TABLE warehouse_records(kind TEXT, payload_json TEXT, status TEXT, "
            "created_by INTEGER, created_at TEXT, updated_at TEXT)"
        )
        rows = [
            {"knowledge_id": "kn:revision-a", "title": "Cao Bằng", "place": "Cao Bằng", "content": "Bản A"},
            {"knowledge_id": "kn:revision-b", "title": "Cao Bằng", "place": "Cao Bằng", "content": "Bản B"},
        ]
        inserted = insert_missing_warehouse_records(
            connection, kind="knowledge", id_field="knowledge_id",
            identity_groups=(("knowledge_id",), ("title", "place")), records=rows,
            admin_id=1, now=lambda: "2026-12-06T00:00:00Z"
        )
        self.assertEqual(inserted, 2)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM warehouse_records").fetchone()[0],
            2,
        )
        connection.close()

    def test_same_title_at_different_places_is_not_collapsed(self):
        connection = sqlite3.connect(":memory:")
        connection.execute(
            "CREATE TABLE warehouse_records(kind TEXT, payload_json TEXT, status TEXT, "
            "created_by INTEGER, created_at TEXT, updated_at TEXT)"
        )
        now = lambda: "2026-12-06T00:00:00Z"
        groups = (("knowledge_id",), ("title", "place"))
        rows = [
            {"knowledge_id": "kn:hue", "title": "Lịch sử địa phương", "place": "Huế"},
            {"knowledge_id": "kn:hoi-an", "title": "Lịch sử địa phương", "place": "Hội An"},
        ]
        inserted = insert_missing_warehouse_records(
            connection, kind="knowledge", id_field="knowledge_id",
            identity_groups=groups, records=rows, admin_id=1, now=now
        )
        self.assertEqual(inserted, 2)
        duplicate = insert_missing_warehouse_records(
            connection, kind="knowledge", id_field="knowledge_id",
            identity_groups=groups,
            records=[{"knowledge_id": "kn:hue", "title": "Lịch sử địa phương bản cập nhật", "place": "Huế"}],
            admin_id=1, now=now
        )
        self.assertEqual(duplicate, 0)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM warehouse_records").fetchone()[0],
            2,
        )
        connection.close()

    def test_natural_key_only_deduplicates_when_legacy_record_has_no_stable_id(self):
        connection = sqlite3.connect(":memory:")
        connection.execute(
            "CREATE TABLE warehouse_records(kind TEXT, payload_json TEXT, status TEXT, "
            "created_by INTEGER, created_at TEXT, updated_at TEXT)"
        )
        groups = (("knowledge_id",), ("title", "place"))
        now = lambda: "2026-12-06T00:00:00Z"
        self.assertEqual(
            insert_missing_warehouse_records(
                connection, kind="knowledge", id_field="knowledge_id",
                identity_groups=groups,
                records=[{"title": "Lịch sử địa phương", "place": "Huế", "content": "Legacy"}],
                admin_id=1, now=now
            ),
            1,
        )
        self.assertEqual(
            insert_missing_warehouse_records(
                connection, kind="knowledge", id_field="knowledge_id",
                identity_groups=groups,
                records=[{"knowledge_id": "kn:hue", "title": "Lịch sử địa phương", "place": "Huế", "content": "Core"}],
                admin_id=1, now=now
            ),
            0,
        )
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM warehouse_records").fetchone()[0],
            1,
        )
        connection.close()

    def test_active_open_source_reference_is_not_scored_as_verified(self):
        rows = [{
            "kind": "knowledge",
            "status": "ACTIVE",
            "updated_at": "2026-12-05T00:00:00Z",
            "payload_json": json.dumps({
                "knowledge_id": "kn:reference",
                "title": "Tham khảo mở",
                "place": "Hà Nội",
                "content": "Nội dung tham khảo được thu thập từ nguồn mở, cần rà soát trước khi nâng cấp.",
                "source": "https://vi.wikipedia.org/wiki/H%C3%A0_N%E1%BB%99i",
                "evidence_status": "AUTO_SELECTED_OPEN_SOURCE",
                "publication_policy": "ACTIVE_REFERENCE; human review can promote/override",
                "confidence": 0.92,
            }),
        }]
        records = KnowledgeHealth.normalize_records(rows)
        score = KnowledgeHealth().score(records)
        self.assertEqual(score["verification"], 0.5)
        self.assertEqual(score["provenance"], 1.0)
        self.assertEqual(score["freshness"], 1.0)

    def test_stale_knowledge_is_not_given_full_freshness_credit(self):
        record = {
            "status": "PUBLISHED",
            "source": "https://example.gov.vn/reference",
            "updated_at": "2024-01-01T00:00:00Z",
        }
        self.assertEqual(KnowledgeHealth._freshness_score(record), 0.55)

if __name__ == "__main__":
    unittest.main()


class WarehouseBatchPerformanceTests(unittest.TestCase):
    def test_batch_is_bounded_and_duplicate_safe(self):
        from unittest.mock import Mock
        raw = sqlite3.connect(":memory:")
        raw.execute("CREATE TABLE warehouse_records(kind TEXT,payload_json TEXT,status TEXT,created_by INTEGER,created_at TEXT,updated_at TEXT)")
        conn = Mock(wraps=raw)
        rows = [{"knowledge_id": f"kn:{i}"} for i in range(251)]
        rows += [rows[0], rows[-1]]
        kw = dict(kind="knowledge", id_field="knowledge_id", records=rows, admin_id=1, now=lambda: "2026-12-08")
        self.assertEqual(insert_missing_warehouse_records(conn, **kw), 251)
        self.assertEqual([len(call.args[1]) for call in conn.executemany.call_args_list], [100, 100, 51])
        conn.executemany.reset_mock()
        self.assertEqual(insert_missing_warehouse_records(conn, **kw), 0)
        conn.executemany.assert_not_called()
        self.assertEqual(raw.execute("SELECT count(*) FROM warehouse_records").fetchone()[0], 251)
        raw.close()
