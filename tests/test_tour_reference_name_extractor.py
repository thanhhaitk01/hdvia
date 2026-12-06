import sqlite3
import unittest

from tour_reference_name_extractor import extract_known_place_names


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




if __name__ == "__main__":
    unittest.main()
