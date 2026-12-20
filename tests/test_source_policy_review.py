import unittest
from datetime import date
import json

import pytest

from source_policy_review import classify_reference
from source_reference_catalog import reference_candidates
from source_independence_engine import SourceIndependenceEngine


class SourcePolicyReviewTest(unittest.TestCase):
    def test_licensed_data_does_not_authorize_fetch_or_claim(self):
        today = date(2026, 12, 11)
        cases = {
            "https://dumps.wikimedia.org/wikidatawiki/entities/": "OPEN_DATA_IMPORT_CANDIDATE",
            "https://download.geofabrik.de/asia/vietnam/": "OPEN_DATA_IMPORT_CANDIDATE",
            "https://nominatim.openstreetmap.org/": "LIMITED_SERVICE_NOT_BULK",
            "https://api.open-meteo.com/": "NONCOMMERCIAL_SERVICE_ONLY",
            "https://commons.wikimedia.org/": "ASSET_LEVEL_REVIEW_REQUIRED",
            "https://sub.vietravel.com/": "REFERENCE_ONLY_NO_AUTO_COLLECTION",
            "https://vietravel.com.example.org/": "REFERENCE_ONLY_UNREVIEWED",
            "https://dumps.wikimedia.org/other/": "REFERENCE_ONLY_UNREVIEWED",
            "https://api.open-meteo.com/?token=x": "HOLD_EXACT_DOCUMENT_REVIEW",
            "https://api.open-meteo.com/?": "HOLD_EXACT_DOCUMENT_REVIEW",
            "https://api.open-meteo.com/#": "HOLD_EXACT_DOCUMENT_REVIEW",
            "https://@api.open-meteo.com/": "REJECT_INVALID_LOCATOR",
            "http://127.0.0.1/": "REJECT_INVALID_LOCATOR",
        }
        for locator, expected in cases.items():
            with self.subTest(locator=locator):
                row = classify_reference(locator, today=today)
                self.assertEqual(row["classification"], expected)
                self.assertTrue(all(row[key] is False for key in (
                    "free_collection_authorized", "automatic_collection",
                    "claim_verified", "publication_authorized")))
        self.assertEqual(classify_reference("https://commons.wikimedia.org/",
                         today=date(2027, 3, 12))["classification"], "HOLD_POLICY_RECHECK")

    def test_policy_reviewed_routes_and_lineage(self):
        refs = reference_candidates(domains=["HISTORY"])
        self.assertTrue(any(r["locator"] == "https://dumps.wikimedia.org/wikidatawiki/entities/" for r in refs))
        self.assertTrue(all(not r["read_authorized"] for r in refs))
        families = SourceIndependenceEngine()
        self.assertEqual(families.family("unesco_world_heritage_list"), families.family("unesco"))
        self.assertEqual(families.family("vietnam_tourism_database"), families.family("vietnam_tourism_platform"))
        self.assertEqual(families.automatic_family("unesco_world_heritage_list"), "")
        self.assertEqual(families.automatic_family("vietnam_tourism_database"), "")


@pytest.mark.parametrize("changes", [
    {"locator": "http://example.org/"},
    {"policy_urls": ["https://example.org/policy?session=redacted"]},
    {"policy_urls": "https://example.org/policy"},
    {"license": None},
    {"domains": "WEATHER"},
])
def test_incomplete_policy_snapshot_cannot_produce_reviewed_labels(tmp_path, monkeypatch, changes):
    import source_policy_review as policy

    document = json.loads(policy.POLICY_PATH.read_text(encoding="utf-8"))
    document["rows"][0].update(changes)
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    monkeypatch.setattr(policy, "POLICY_PATH", path)
    policy.policy_snapshot.cache_clear()
    try:
        assert policy.reviewed_reference_rows() == []
        row = policy.classify_reference("https://api.open-meteo.com/", today=date(2026, 12, 20))
        assert row["classification"] == "REFERENCE_ONLY_UNREVIEWED"
        assert row["policy_reviewed"] is False
    finally:
        policy.policy_snapshot.cache_clear()


def test_review_queue_holds_locator_with_removed_query(tmp_path, monkeypatch):
    from memory_brain import MemoryBrain
    from source_reference_catalog import reference_candidates as catalog_candidates

    def catalog_with_query_lead(**kwargs):
        return catalog_candidates(["https://api.open-meteo.com/?ref=example"], **kwargs)

    monkeypatch.setattr("source_reference_catalog.reference_candidates", catalog_with_query_lead)
    result = MemoryBrain(tmp_path).source_review_queue(limit=500)
    row, = [r for r in result["rows"] if r["locator"] == "https://api.open-meteo.com/"]
    assert row["policy_review"]["classification"] == "HOLD_EXACT_DOCUMENT_REVIEW"
    assert row["read_authorized"] is False


if __name__ == "__main__":
    unittest.main()
