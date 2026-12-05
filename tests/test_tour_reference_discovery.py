import unittest

from tour_reference_discovery import build_name_only_observations


class TourReferenceNameOnlyTests(unittest.TestCase):
    def build(self, **overrides):
        args = {
            "source_company_id": "company-01",
            "source_url": "https://www.example-travel.vn/tour/da-nang-hoi-an?utm_source=abc#section",
            "observed_at": "2026-12-06T12:00:00Z",
            "place_names": ["Bà Nà Hills", "Phố cổ Hội An"],
        }
        args.update(overrides)
        return build_name_only_observations(**args)

    def test_only_place_names_and_system_provenance_are_persisted(self):
        rows = self.build()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["observed_place_name"], "Bà Nà Hills")
        self.assertEqual(rows[0]["status"], "CANDIDATE_OBSERVATION")
        self.assertEqual(rows[0]["verification_status"], "UNVERIFIED")
        self.assertEqual(set(rows[0]), {
            "observation_id", "observed_place_name", "normalized_name",
            "source_company_id", "source_domain", "source_url", "observed_at",
            "extraction_version", "status", "verification_status",
        })
        self.assertNotIn("itinerary_title", rows[0])
        self.assertNotIn("context", rows[0])
        self.assertNotIn("content", rows[0])
        self.assertNotIn("price", rows[0])
        self.assertNotIn("image", rows[0])
        self.assertNotIn("map", rows[0])

    def test_repeated_name_on_same_page_is_deduplicated(self):
        rows = self.build(place_names=[
            "Phố cổ Hội An", "  PHỐ   CỔ HỘI AN  ", "Bà Nà Hills"
        ])
        self.assertEqual([r["observed_place_name"] for r in rows],
                         ["Phố cổ Hội An", "Bà Nà Hills"])

    def test_same_name_on_different_pages_is_preserved(self):
        first = self.build(place_names=["Suối Tiên"])[0]
        second = self.build(
            source_url="https://www.example-travel.vn/tour/another-route",
            place_names=["Suối Tiên"],
        )[0]
        self.assertNotEqual(first["observation_id"], second["observation_id"])

    def test_rejects_non_string_payloads_including_context_objects(self):
        with self.assertRaisesRegex(ValueError, "Chỉ chấp nhận chuỗi"):
            self.build(place_names=[
                {"name": "Hội An", "context": "Nội dung tour"},
            ])

    def test_rejects_oversized_name_batch(self):
        with self.assertRaisesRegex(ValueError, "Vượt giới hạn"):
            self.build(place_names=[f"Địa điểm {i}" for i in range(201)])

    def test_rejects_invalid_or_credentialed_source_url(self):
        for url in ("file:///etc/passwd", "https://user:pass@example.com/tour"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    self.build(source_url=url)

    def test_source_locator_drops_query_and_fragment(self):
        row = self.build()[0]
        self.assertEqual(row["source_url"],
                         "https://www.example-travel.vn/tour/da-nang-hoi-an")

    def test_normalization_collapses_whitespace_and_vietnamese_diacritics(self):
        row = self.build(place_names=["  PHỐ   CỔ HỘI AN  "])[0]
        self.assertEqual(row["normalized_name"], "pho co hoi an")


if __name__ == "__main__":
    unittest.main()
