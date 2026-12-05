import unittest

from tour_reference_discovery import build_tour_reference_observations


class TourReferenceObservationTests(unittest.TestCase):
    def build(self, **overrides):
        args = {
            "source_company_id": "company-01",
            "itinerary_url": "https://www.example-travel.vn/tour/da-nang-hoi-an",
            "itinerary_title": "Khám phá Đà Nẵng - Hội An",
            "page_fingerprint": "sha256:page-version-01",
            "retrieved_at": "2026-12-06T12:00:00Z",
            "mentions": [
                {"name": "Bà Nà Hills", "context": "Tham quan Bà Nà Hills"},
                {"name": "Phố cổ Hội An", "context": "Dạo bộ Phố cổ Hội An"},
            ],
        }
        args.update(overrides)
        return build_tour_reference_observations(**args)

    def test_observations_keep_only_minimal_discovery_fields(self):
        rows = self.build()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["status"], "CANDIDATE_OBSERVATION")
        self.assertEqual(rows[0]["verification_status"], "UNVERIFIED")
        self.assertLessEqual(len(rows[0]["itinerary_context"]), 180)
        self.assertNotIn("content", rows[0])
        self.assertNotIn("page_text", rows[0])
        self.assertNotIn("price", rows[0])
        self.assertNotIn("image", rows[0])
        self.assertNotIn("map", rows[0])

    def test_repeated_normalized_name_on_same_page_is_deduplicated(self):
        rows = self.build(mentions=[
            {"name": "Phố cổ Hội An"},
            {"name": "  PHỐ CỔ HỘI AN  "},
            {"name": "Bà Nà Hills"},
        ])
        self.assertEqual([row["observed_place_name"] for row in rows],
                         ["Phố cổ Hội An", "Bà Nà Hills"])

    def test_same_name_on_different_itinerary_pages_is_preserved(self):
        first = self.build(mentions=[{"name": "Suối Tiên"}])[0]
        second = self.build(
            itinerary_url="https://www.example-travel.vn/tour/another-route",
            mentions=[{"name": "Suối Tiên"}],
        )[0]
        self.assertNotEqual(first["observation_id"], second["observation_id"])

    def test_unknown_fields_cannot_leak_full_itinerary_content(self):
        rows = self.build(mentions=[{
            "name": "Ngũ Hành Sơn",
            "context": "Ghé thăm Ngũ Hành Sơn",
            "full_itinerary": "Nội dung lịch trình dài không được lưu",
            "price": "999999",
        }])
        self.assertEqual(set(rows[0]), {
            "observation_id", "source_company_id", "source_domain",
            "itinerary_url", "itinerary_title", "observed_place_name",
            "normalized_name", "itinerary_context", "observed_at",
            "retrieved_at", "source_page_fingerprint", "extraction_version",
            "extraction_method", "status", "verification_status",
        })
        self.assertNotIn("full_itinerary", rows[0])


    def test_name_normalization_collapses_whitespace_and_diacritics(self):
        rows = self.build(mentions=[{"name": "  PHỐ   CỔ HỘI AN  "}])
        self.assertEqual(rows[0]["normalized_name"], "pho co hoi an")

    def test_rejects_oversized_context_instead_of_saving_it(self):
        with self.assertRaisesRegex(ValueError, "Ngữ cảnh vượt giới hạn"):
            self.build(mentions=[{"name": "Hội An", "context": "x" * 181}])

    def test_rejects_non_public_or_credentialed_url(self):
        for url in ("file:///etc/passwd", "https://user:pass@example.com/tour"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    self.build(itinerary_url=url)

    def test_rejects_unbounded_page_mention_batch(self):
        with self.assertRaisesRegex(ValueError, "Vượt giới hạn"):
            self.build(mentions=[{"name": f"POI {i}"} for i in range(201)])


if __name__ == "__main__":
    unittest.main()
