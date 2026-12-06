import json
import sqlite3
import unittest

from tour_reference_store import list_name_observations, persist_name_observations



class TourReferenceStoreTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("""CREATE TABLE warehouse_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
            payload_json TEXT NOT NULL, status TEXT NOT NULL,
            created_by INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")

    def tearDown(self):
        self.connection.close()

    def test_reuses_existing_warehouse_without_creating_parallel_table(self):
        names = {
            row["name"] for row in self.connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        self.assertIn("warehouse_records", names)
        self.assertNotIn("tour_reference_observations", names)

    def test_persists_only_name_and_system_provenance(self):
        result = persist_name_observations(
            self.connection,
            source_company_id="company-01",
            created_by=7,
            source_url="https://example.vn/tour/a?tracking=1#top",
            place_names=["Bà Nà Hills", "Phố cổ Hội An"],
            observed_at="2026-12-06T00:00:00Z",
        )
        self.assertEqual(result, {"received": 2, "inserted": 2, "duplicates": 0})
        rows = list_name_observations(self.connection)
        self.assertEqual(len(rows), 2)
        self.assertEqual(set(rows[0]), {
            "observation_id", "observed_place_name", "normalized_name",
            "source_company_id", "source_domain", "source_url", "observed_at",
            "extraction_version", "status", "verification_status",
        })
        encoded = json.dumps(rows, ensure_ascii=False)
        for forbidden in ("itinerary", "content", "price", "image", "map", "tracking=1"):
            self.assertNotIn(forbidden, encoded)

    def test_repeat_submission_is_idempotent(self):
        args = {
            "source_company_id": "company-01",
            "source_url": "https://example.vn/tour/a",
            "place_names": ["Hội An", "Huế"],
            "observed_at": "2026-12-06T00:00:00Z",
            "created_by": 7,
        }
        first = persist_name_observations(self.connection, **args)
        second = persist_name_observations(self.connection, **args)
        self.assertEqual(first["inserted"], 2)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["duplicates"], 2)
        self.assertEqual(len(list_name_observations(self.connection)), 2)

    def test_same_place_from_different_source_pages_keeps_lineage(self):
        common = {
            "source_company_id": "company-01",
            "place_names": ["Suối Tiên"],
            "created_by": 7,
            "observed_at": "2026-12-06T00:00:00Z",
        }
        persist_name_observations(
            self.connection, source_url="https://example.vn/tour/a", **common
        )
        persist_name_observations(
            self.connection, source_url="https://example.vn/tour/b", **common
        )
        self.assertEqual(len(list_name_observations(self.connection)), 2)

    def test_listing_never_promotes_active_or_published_observations(self):
        self.connection.execute(
            "INSERT INTO warehouse_records (kind, payload_json, status, created_by, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("tour_reference_observations", json.dumps({"observation_id": "tro:published", "observed_place_name": "Không được hiện"}),
             "PUBLISHED", 7, "2026-12-06T00:00:00Z", "2026-12-06T00:00:00Z"),
        )
        persist_name_observations(
            self.connection,
            source_company_id="company-01",
            source_url="https://example.vn/tour/a",
            place_names=["Hội An"],
            created_by=7,
            observed_at="2026-12-06T00:00:00Z",
        )
        rows = list_name_observations(self.connection)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["observed_place_name"], "Hội An")
        self.assertNotIn("tro:published", {row["observation_id"] for row in rows})

    def test_rejects_page_content_objects_before_any_write(self):
        with self.assertRaisesRegex(ValueError, "Chỉ chấp nhận chuỗi"):
            persist_name_observations(
                self.connection,
                source_company_id="company-01",
                source_url="https://example.vn/tour/a",
                place_names=[{"name": "Hội An", "content": "copied page text"}],
                created_by=7,
            )
        tables = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='tour_reference_observations'"
        ).fetchall()
        self.assertEqual(tables, [])


if __name__ == "__main__":
    unittest.main()
