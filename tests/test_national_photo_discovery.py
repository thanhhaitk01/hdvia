"""Offline search, rotation, permission, attribution and revocation controls."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import national_photo_discovery as d
from selfqa_feedback_loop import offline


def item(n=1, **fields):
    return {"title": "Dragon Bridge in Da Nang", "filetype": "jpg", "mature": False,
            "width": 2400, "height": 1600, "creator": "QA", "source": "flickr", "provider": "flickr",
            "license": "by-sa", "license_version": "4.0", "url": f"https://img.example.org/{n}.jpg",
            "foreign_landing_url": f"https://photos.example.org/{n}", "created_on": "2026-12-30",
            "id": f"ffffffff-abcd-0001-0002-{n:012d}", **fields}


def commons(year="2024-01-02", title="File:Cầu Rồng Đà Nẵng.jpg"):
    return {"title": title, "imageinfo": [{"url": "https://upload.wikimedia.org/qa/image.jpg",
            "width": 1200, "height": 800, "mime": "image/jpeg", "extmetadata": {
                "Artist": {"value": "Photographer QA"}, "LicenseShortName": {"value": "CC BY-SA 4.0"},
                "DateTimeOriginal": {"value": year}}}]}


class NationalDiscovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = d.inventory()
        cls.bridge = dict(next(x for x in cls.rows if x["name"] == "Cầu Rồng"), provider="openverse")

    def setUp(self):
        self.enterContext(offline())

    def test_current_index_has_stable_identities_and_no_commune_guess(self):
        self.assertEqual(len(set(x["entity_id"] for x in self.rows)), len(self.rows))
        self.assertEqual({r["admin_code"] for r in self.rows}, set(d.PROVINCES))
        self.assertGreaterEqual(len(self.rows), 250)
        self.assertFalse(any(r["entity_id"].startswith("adm") for r in self.rows))
        self.assertEqual(self.bridge["priority"], "REFRESH")
        self.assertEqual(d._queries(self.bridge, 1), "Dragon Bridge da nang Vietnam")
        self.assertIn("Cầu Rồng", d._queries(self.bridge, 0))

    def test_one_pass_over_targets_and_sources_without_exporting_user_text(self):
        by_source = {s: set() for s in d.SOURCES}
        with patch.object(d, "inventory", return_value=self.rows):
            for day in range(len(self.rows)):
                jobs = d.plan(date(2026, 12, 30) + timedelta(days=day))
                self.assertLessEqual(len(jobs), 5)
                self.assertEqual(sum(r["provider"] == "openverse" for r in jobs), 1)
                self.assertEqual(jobs[0]["entity_id"], jobs[1]["entity_id"])
                self.assertEqual(len(set((r["entity_id"],r["provider"]) for r in jobs)), len(jobs))
                for r in jobs:
                    self.assertFalse(r["publication_authorized"])
                    by_source[r["provider"]].add(r["entity_id"])
        for keys in by_source.values():
            self.assertEqual(keys, {x["entity_id"] for x in self.rows})

    def test_independent_origin_and_capture_are_not_assumed(self):
        leads = d.shortlist(self.bridge, {"results": [item(1), item(2), item(3),
                   item(4, foreign_landing_url="https://other.example.org/x")]})
        self.assertEqual([x["source_url"].split("/")[-1] for x in leads], ["1", "x", "2"])
        for row in leads:
            self.assertIsNone(row["capture_hint"])
            self.assertFalse(row["identity_verified"] or row["rights_verified"] or row["publication_authorized"])
            self.assertNotIn("url", row)
            self.assertNotIn("title", row)
        self.assertEqual(d.shortlist(self.bridge, {"results": [item(), item()]}, {item()["url"]}), [])

    def test_malformed_low_resolution_mismatch_and_unsafe_rows_are_held(self):
        for change in ({"mature": True}, {"title": "Dragon Bridge in Hue"},
                       {"title": "Ga Đà Nẵng Dragon Bridge"}, {"title": "Dragon Bridge Da Nang Map"},
                       {"title": "Dragon Bridge Da Nang AI-generated"}, {"title": "Cầu Rồng Đà Nẵng ở Hà Nội"},
                       {"width": 180}, {"height": True}, {"height": 50001}, {"creator": "unknown"},
                       {"source": "wikimedia"}, {"license": "by-nc"}, {"license_version": None},
                       {"foreign_landing_url": "https://photos.example.org/x?key=1"}):
            with self.subTest(change=change):
                self.assertFalse(d.shortlist(self.bridge, {"results": [item(**change)]}))

    def test_commons_original_dates_order_and_existing_source_holds(self):
        target = dict(self.bridge, provider="wikimedia_commons")
        data = {"query": {"pages": {"1": commons("2004-01-01"),
                "2": commons("2025-01-01", "File:Dragon Bridge Da Nang 2.jpg")}}}
        results = d.shortlist(target, data)
        self.assertEqual([x["capture_hint"] for x in results], ["2025-01-01", "2004-01-01"])
        self.assertEqual(d.shortlist(target, data, {results[0]["reference_id"]}), results[1:])
        self.assertIsNone(d._date_hint("2025-02-29"))
        self.assertIsNone(d._date_hint("2999-01-01"))

    def test_stop_and_missing_scope_do_not_create_files(self):
        with TemporaryDirectory() as tmp, patch.object(d, "_search") as search:
            with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1"}):
                self.assertEqual(d.discover(tmp)["state"], "HOLD_AUTOMATION")
            with patch.dict(os.environ, {}, clear=True):
                self.assertFalse(d._allowed())
                self.assertEqual(d.discover(tmp)["state"], "HOLD_AUTOMATION")
            search.assert_not_called()
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_exact_transport_uses_one_no_redirect_call_per_search(self):
        with patch.object(d, "_allowed", return_value=True), patch.object(d.PublicProvider, "get") as get, \
                patch.dict(os.environ, {"HDVIA_LIVE_WIKIDATA": "1"}):
            for source in d.SOURCES:
                get.reset_mock()
                d._search(dict(self.bridge, provider=source, query="Dragon Bridge Da Nang Vietnam"))
                get.assert_called_once()
                self.assertEqual(get.call_args.kwargs["max_attempts"], 1)
                self.assertIs(get.call_args.kwargs["follow_redirects"], False)
                if source == "openverse":
                    self.assertEqual(get.call_args.args[1]["excluded_source"], "wikimedia")
            with patch.object(d, "route_candidates", return_value=([], [])):
                get.reset_mock()
                self.assertTrue(d._search(self.bridge)["disabled"])
                get.assert_not_called()

    def test_metadata_handoff_uses_independent_fallback_and_no_download(self):
        target = dict(self.bridge, provider="wikimedia_commons")
        responses = [{"ok": False, "status_code": 429}, {"ok": True, "provider": "wikimedia_commons",
                     "status_code": 200, "data": {"query": {"pages": {"1": commons()}}}}]
        with TemporaryDirectory() as tmp, patch.object(d, "_allowed", return_value=True), \
                patch.object(d, "plan", return_value=[self.bridge, target]), \
                patch.object(d, "_search", side_effect=responses) as fetch, \
                patch.object(d.warehouse, "upsert_records") as store:
            result = d.discover(tmp)
            self.assertEqual(result["state"], "PARTIAL_SEARCH")
            self.assertEqual(result["leads_for_review"], 1)
            self.assertEqual(result["asset_downloads"], 0)
            file, = Path(tmp).glob("data/acquisition/photo_review_*.json")
            saved = json.loads(file.read_text())
            self.assertFalse(saved["searches"][1]["leads"][0]["publication_authorized"])
            self.assertEqual(d.discover(tmp)["state"], "HOLD_ALREADY_ATTEMPTED")
            self.assertEqual(fetch.call_count, 2)
            store.assert_not_called()

    def test_refusal_and_stop_are_checked_across_requests(self):
        target = dict(self.bridge, provider="wikimedia_commons")
        with patch.object(d, "_allowed", return_value=True), patch.object(d, "_search",
                return_value={"ok": False, "status_code": 403}) as search:
            report = d._collect([target] * 5, set())
            self.assertEqual(report[0]["status"], "HOLD_PROVIDER")
            search.assert_called_once()
        with patch.object(d, "_allowed", side_effect=[True, False]), patch.object(d, "_search",
                return_value={"ok": False}) as search:
            self.assertIsNone(d._collect([target, target], set()))
            search.assert_called_once()

    def test_candidate_cli_shares_the_original_slots_and_stops_with_the_worker(self):
        import media_acquisition as runner
        from io import StringIO
        with patch.dict(os.environ, {"HDVIA_LEARNING_CANDIDATE_ONLY": "1"}), \
                patch("sys.argv", ["media_acquisition.py"]), patch("sys.stdout", new_callable=StringIO) as output, \
                patch("research_task_admission.research_stopped", return_value=True) as stopped, \
                patch.object(d, "_allowed", return_value=True), patch.object(d, "discover") as search, \
                patch.object(runner, "run", return_value={}) as legacy:
            runner.main()
            search.assert_not_called()
            legacy.assert_not_called()
            self.assertIn("HOLD_AUTOMATION_STOPPED", output.getvalue())
            stopped.return_value = False
            search.return_value = {"state": "PARTIAL_SEARCH"}
            runner.main()
            self.assertEqual(len(legacy.call_args.args[0]) + len(d.plan()), 10)
            self.assertIn("photo_discovery", output.getvalue())
            search.return_value = {"state": "HOLD_ALREADY_ATTEMPTED"}
            runner.main()
            legacy.assert_called_once()

    def test_no_metadata_on_broken_or_ambiguous_rows(self):
        for envelope in ({"error": "quota", "results": [item()]}, None, {"results": "abc"},
                         {"results": [None, {}, {"name": []}]}):
            self.assertEqual(d.shortlist(self.bridge, envelope), [])
