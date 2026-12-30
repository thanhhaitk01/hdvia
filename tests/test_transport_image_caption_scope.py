"""Explicit conflicting transport subjects must fail before visual ranking."""
import unittest

from image_entity_resolution import VerifiedImageResolver, _compatible_subject

LOCATION = dict(lat=16.06, lon=108.22, require_geography=True)


class Photos:
    def __init__(self, title, caption, *, vision=False):
        self.title, self.caption = title, caption
        self.live_image_vision = vision

    def image(self, name):
        return {"data": {"query": {"pages": {"1": {
            "title": self.title,
            "coordinates": [{"lat": 16.06, "lon": 108.22}],
            "imageinfo": [{"url": "https://commons.example/1.jpg", "extmetadata": {
                "LicenseShortName": {"value": "CC BY 4.0"},
                "Artist": {"value": "Photographer"},
                "ObjectName": {"value": self.caption},
            }}],
        }}}}}


class TransportImageCaptionScopeTests(unittest.TestCase):
    def test_conflicting_rail_caption_rejected_before_pixel_gate(self):
        for name, title in (
            ("Sân bay Đà Nẵng", "File:Sân bay Đà Nẵng.jpg"),
            ("Bến xe Đà Nẵng", "File:Bến xe Đà Nẵng.jpg"),
        ):
            for caption in ("Ga Đà Nẵng", "Ga_Đà Nẵng", "Cổng chính Ga Đà Nẵng",
                            "Nhà ga đường sắt Đà Nẵng"):
                for vision in (False, True):
                    with self.subTest(name=name, caption=caption, vision=vision):
                        result = VerifiedImageResolver(Photos(title, caption, vision=vision)).resolve(
                            name, **LOCATION)
                        self.assertFalse(result["ok"])
                        self.assertIsNone(result["image_url"])
                        self.assertEqual(result["reason"], "no_verified_candidate")

    def test_reversed_conflicting_rail_title_rejected(self):
        for name in ("Sân bay Đà Nẵng", "Bến xe Đà Nẵng"):
            with self.subTest(name=name):
                result = VerifiedImageResolver(Photos("File:2024_Ga_Đà_Nẵng.jpg", name)).resolve(
                    name, **LOCATION)
                self.assertFalse(result["ok"])
                self.assertEqual(result["reason"], "no_verified_candidate")

    def test_valid_airport_bus_and_rail_subjects_remain_available(self):
        for name, title, caption in (
            ("Sân bay Đà Nẵng", "File:Sân bay Đà Nẵng.jpg", "Nhà ga quốc tế"),
            ("Sân bay Đà Nẵng", "File:Sân bay Đà Nẵng.jpg", "Ga nội địa"),
            ("Bến xe Đà Nẵng", "File:Bến xe Đà Nẵng.jpg", "Da Nang Bus Station"),
            ("Ga Đà Nẵng", "File:Ga Đà Nẵng.jpg", "Nhà ga đường sắt Đà Nẵng"),
            ("Gà Hội An", "File:Gà Hội An.jpg", "Gà Hội An"),
        ):
            with self.subTest(name=name, caption=caption):
                self.assertTrue(VerifiedImageResolver(Photos(title, caption)).resolve(name, **LOCATION)["ok"])
                blocked = VerifiedImageResolver(Photos(title, caption, vision=True)).resolve(name, **LOCATION)
                self.assertFalse(blocked["ok"])
                self.assertEqual(blocked["reason"], "pixel_verification_unavailable")

    def test_exact_city_or_food_not_rail_and_city_facility_stays_blocked(self):
        self.assertTrue(_compatible_subject("Gà Hội An", {"title": "File:Gà Hội An.jpg"}))
        self.assertTrue(_compatible_subject("Đà Nẵng", {"title": "File:Đà Nẵng skyline.jpg"}))
        self.assertFalse(_compatible_subject("Đà Nẵng", {"title": "File:Ga Đà Nẵng.jpg"}))
        self.assertFalse(_compatible_subject("Đà Nẵng", {"title": "File:Da Nang.jpg",
                                                         "caption": "Nhà ga quốc tế"}))


if __name__ == "__main__":
    unittest.main()
