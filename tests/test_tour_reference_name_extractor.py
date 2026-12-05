import sqlite3
import unittest

from tour_reference_name_extractor import (
    collect_names_from_reference_page,
    extract_known_place_names,
)
from tour_reference_store import list_name_observations


class TourReferenceNameExtractorTests(unittest.TestCase):
    def test_matches_only_known_canonical_names_in_visible_text(self):
        markup = """
        <html><head><title>Tour đặc sắc</title></head>
        <body><h1>Khám phá Đà Nẵng</h1>
        <p>Tham quan Bà Na Hills và Phố cổ Hội An.</p>
        <script>Huế không được lấy từ mã script</script>
        <style>.x { content: 'Sơn Trà'; }</style>
        </body></html>
        """
        names = extract_known_place_names(
            markup,
            ["Đà Nẵng", "Bà Nà Hills", "Phố cổ Hội An", "Huế", "Sơn Trà"],
        )
        self.assertEqual(names, ["Phố cổ Hội An", "Bà Nà Hills", "Đà Nẵng"])

    def test_no_unknown_names_or_page_content_are_returned(self):
        markup = "<p>Tour giá 2 triệu, ghé Bảo tàng Chăm.</p>"
        names = extract_known_place_names(markup, ["Bảo tàng Chăm"])
        self.assertEqual(names, ["Bảo tàng Chăm"])
        self.assertNotIn("2 triệu", str(names))
        self.assertNotIn("Tour giá", str(names))

    def test_collect_persists_only_names_not_page_payload(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        captured = {}

        def fake_fetch(url, max_bytes):
            captured["url"] = url
            captured["max_bytes"] = max_bytes
            return {
                "url": url,
                "status_code": 200,
                "content_type": "text/html; charset=utf-8",
                "text": "<h1>Hội An</h1><p>Lịch trình, giá tour, thông tin quảng cáo</p>",
            }

        result = collect_names_from_reference_page(
            source_company_id="company-01",
            source_url="https://example.vn/tour/hoi-an?campaign=x",
            known_place_names=["Hội An", "Huế"],
            connection=db,
            fetcher=fake_fetch,
        )
        self.assertEqual(result["inserted"], 1)
        rows = list_name_observations(db)
        self.assertEqual([r["observed_place_name"] for r in rows], ["Hội An"])
        serialized = str(rows)
        for forbidden in ("Lịch trình", "giá tour", "quảng cáo", "campaign=x"):
            self.assertNotIn(forbidden, serialized)
        db.close()

    def test_rejects_non_html_source(self):
        db = sqlite3.connect(":memory:")
        with self.assertRaisesRegex(ValueError, "trang HTML"):
            collect_names_from_reference_page(
                source_company_id="company-01",
                source_url="https://example.vn/data.json",
                known_place_names=["Hội An"],
                connection=db,
                fetcher=lambda *args, **kwargs: {
                    "content_type": "application/json",
                    "text": '{"name":"Hội An"}',
                },
            )
        db.close()


if __name__ == "__main__":
    unittest.main()
