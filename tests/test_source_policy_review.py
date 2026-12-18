import unittest
from datetime import date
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

if __name__ == "__main__":
    unittest.main()
