import unittest

from tour_reference_review import suggest_existing_entity_matches


class TourReferenceReviewTests(unittest.TestCase):
    def setUp(self):
        self.destinations = [
            {"destination_id": "dst:hoi-an", "name": "Phố cổ Hội An",
             "aliases": ["Hoi An Ancient Town"], "status": "ACTIVE",
             "province_code": "48", "province_name": "Đà Nẵng"},
            {"destination_id": "dst:hidden", "name": "Điểm chưa duyệt",
             "status": "CANDIDATE"},
        ]
        self.administrative = [
            {"admin_id": "adm:xa-01", "name": "An Bình", "status": "ACTIVE",
             "admin_level": "commune", "province_code": "01", "province_name": "Tỉnh A"},
            {"admin_id": "adm:xa-02", "name": "An Bình", "status": "PUBLISHED",
             "admin_level": "commune", "province_code": "02", "province_name": "Tỉnh B"},
        ]

    def test_unique_exact_match_is_only_a_suggestion(self):
        result = suggest_existing_entity_matches(
            "Hoi An Ancient Town", destinations=self.destinations,
            administrative=self.administrative,
        )
        self.assertEqual(result["status"], "SUGGESTED_UNIQUE_MATCH")
        self.assertEqual(result["matches"][0]["entity_id"], "dst:hoi-an")

    def test_duplicate_names_across_provinces_remain_unresolved(self):
        result = suggest_existing_entity_matches(
            "An Bình", destinations=self.destinations,
            administrative=self.administrative,
        )
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["reason"], "AMBIGUOUS_EXACT_NAME")
        self.assertEqual(len(result["matches"]), 2)
        self.assertEqual(
            {item["province_code"] for item in result["matches"]}, {"01", "02"}
        )

    def test_candidate_records_are_not_match_targets(self):
        result = suggest_existing_entity_matches(
            "Điểm chưa duyệt", destinations=self.destinations,
            administrative=self.administrative,
        )
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["matches"], [])

    def test_no_fuzzy_or_partial_match(self):
        result = suggest_existing_entity_matches(
            "Pho co Hoi", destinations=self.destinations,
            administrative=self.administrative,
        )
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["reason"], "NO_EXACT_ACTIVE_MATCH")

    def test_empty_name_is_rejected_as_unresolved(self):
        result = suggest_existing_entity_matches(
            "   ", destinations=self.destinations,
            administrative=self.administrative,
        )
        self.assertEqual(result["reason"], "EMPTY_NAME")


if __name__ == "__main__":
    unittest.main()

    def test_cross_domain_same_name_is_ambiguous(self):
        result = suggest_existing_entity_matches(
            "An Bình",
            destinations=[{"destination_id": "dst:an-binh", "name": "An Bình", "status": "ACTIVE"}],
            administrative=[{"admin_id": "adm:an-binh", "name": "An Bình", "status": "ACTIVE"}],
        )
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["reason"], "AMBIGUOUS_EXACT_NAME")
        self.assertEqual(len(result["matches"]), 2)

    def test_empty_and_malformed_records_are_ignored(self):
        result = suggest_existing_entity_matches(
            "Huế",
            destinations=[None, {"destination_id": "", "name": "Huế", "status": "ACTIVE"}],
            administrative=[{"admin_id": "adm:hue", "name": "Huế", "status": "ACTIVE"}],
        )
        self.assertEqual(result["status"], "SUGGESTED_UNIQUE_MATCH")
        self.assertEqual(result["matches"][0]["entity_id"], "adm:hue")
