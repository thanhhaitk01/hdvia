"""Offline Openverse acquisition, identity, and pixel review regression tests."""
import unittest
from unittest.mock import Mock, patch

from api_adapters import OpenAPIAdapter
from image_entity_resolution import VerifiedImageResolver
from media_warehouse import pixel_verification_passes


NAME = "Ngọ Môn"
ENTITY = {"wikidata": {"id": "Q123", "aliases": ["Meridian Gate", "Ngo Mon"]}}
POINT = {"lat": 16.47, "lon": 107.58}
PHOTO = {
    "id": "4bca4a2a-494f-4119-ba01-744e85b84941", "title": NAME,
    "url": "https://images.example.org/ngo.jpg", "filetype": "jpg",
    "creator": "QA photographer", "license": "by-sa", "license_version": "4.0",
    "foreign_landing_url": "https://photos.example.org/ngo",
    "provider": "flickr", "source": "flickr", "mature": False,
}


def claim(value):
    return {"mainsnak": {"datavalue": {"value": value}}}


def commons(count):
    pages = {index: {"title": f"File:{NAME} {index}.jpg", "coordinates": [POINT],
                     "imageinfo": [{"url": f"https://images.example.org/{index}.jpg",
                                    "extmetadata": {"Artist": {"value": "QA photographer"},
                                                    "LicenseShortName": {"value": "CC BY 4.0"}}}]}
             for index in range(count)}
    return {"ok": True, "data": {"query": {"pages": pages}}}


def receipt(url, name, context):
    match = url == PHOTO["url"]
    return {"ok": True, "result": {"analysis": {
        "match_score": 95 if match else 12, "observed_subjects": [name],
        "contradictions": [], "verdict": "MATCH" if match else "MISMATCH"}}}


class IndependentImages(unittest.TestCase):
    def setUp(self):
        self.client = OpenAPIAdapter()
        self.client.live_image_vision = True
        self.client.wikidata_entity = Mock(return_value={"ok": False})
        self.client.image_exact = Mock(return_value=commons(0))
        self.client.image_depicts = Mock(return_value=commons(0))
        self.client.image = Mock(return_value=commons(0))
        self.client.image_geosearch = Mock(return_value=commons(0))
        self.client.verify_image = Mock(side_effect=receipt)
        self.resolver = VerifiedImageResolver(self.client)

    def resolve(self, *rows, name=NAME, response=None, **options):
        if response is None:
            response = {"ok": True, "provider": "openverse", "data": {"results": list(rows)}}
        with patch("api_adapters.openverse_image_search", return_value=response) as lookup:
            result = self.resolver.resolve(name, entity=ENTITY, **options)
        lookup.assert_called_once_with(name, 5, independent_reference_only=True)
        searches = [self.client.image_depicts, self.client.image, self.client.image_geosearch]
        self.assertLessEqual(1 + sum(fn.call_count for fn in searches), 3)
        self.assertLessEqual(self.client.verify_image.call_count, 3)
        return result

    def test_strong_p18_still_checks_independent_candidate_and_rejects_wrong_pixels(self):
        claims = {"P18": [claim(NAME + " 0.jpg")]}
        self.client.wikidata_entity.return_value = {"ok": True, "data": {"entities": {"Q123": {"claims": claims}}}}
        self.client.image_exact.return_value = commons(1)
        result = self.resolve(PHOTO)
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "openverse")
        self.assertEqual(result["source_url"], PHOTO["foreign_landing_url"])
        self.assertEqual(result["artist"], PHOTO["creator"])
        self.assertEqual(result["provenance"]["license"], "CC BY-SA 4.0")
        self.assertEqual(result["provenance"]["provider"], "flickr")
        self.assertTrue(pixel_verification_passes(result))
        self.client.image.assert_not_called()
        self.assertEqual(self.client.verify_image.call_count, 2)

    def test_independent_candidate_survives_many_p180_hits_in_three_reviews(self):
        self.client.image_depicts.return_value = commons(7)
        result = self.resolve(PHOTO, dict(PHOTO, thumbnail="https://images.example.org/thumb.jpg"))
        self.assertTrue(result["ok"])
        self.assertEqual(result["candidates_considered"], 8)
        self.assertEqual(self.client.verify_image.call_count, 3)
        self.assertEqual(sum(c.args[0] == PHOTO["url"] for c in self.client.verify_image.call_args_list), 1)
        self.assertNotIn("diversity", result["evidence"]["reasons"])

    def test_only_strong_subjects_receive_a_reserved_slot(self):
        self.client.image_depicts.return_value = commons(7)
        result = self.resolve(dict(PHOTO, title="Landscape"))
        self.assertFalse(result["ok"])
        self.assertNotIn(PHOTO["url"], [c.args[0] for c in self.client.verify_image.call_args_list])

    def test_invalid_and_mirrored_assets_never_reach_vision(self):
        bad = [{"mature": True}, {"mature": None}, {"license": "by-nc"}, {"license": "by-nd"},
               {"license_url": "https://creativecommons.org/licenses/by-nc/4.0/"},
               {"license_url": "https://creativecommons.org/licenses/by-sa/3.0/"},
               {"license": "cc0", "creator": "unknown"}, {"category": "illustration"},
               {"creator": "Unknown"}, {"creator": None}, {"creator": "<script>x</script>"},
               {"provider": "Wikimedia Commons"}, {"source": "wikimedia"}, {"provider": ""},
               {"url": "https://upload.wikimedia.org/1.jpg"}, {"filetype": "svg"},
               {"foreign_landing_url": "https://commons.wikimedia.org/wiki/File:Test.jpg"},
               {"url": "http://images.example.org/ngo.jpg"}, {"thumbnail": "https://127.0.0.1/test"},
               {"id": "broken"}, {"title": []}, {"description": {}}, {"license_version": []}]
        for changes in bad:
            with self.subTest(changes=changes):
                self.client._cache.clear()
                for fn in (self.client.image_depicts, self.client.image, self.client.image_geosearch):
                    fn.reset_mock()
                self.assertFalse(self.resolve(dict(PHOTO, **changes))["ok"])
                self.client.verify_image.assert_not_called()

    def test_geography_required_and_city_rejects_transport_terminal(self):
        rows = [PHOTO, dict(PHOTO, latitude=12, longitude=108),
                dict(PHOTO, title="Ga Đà Nẵng", latitude=16.06, longitude=108.22)]
        result = self.resolve(*rows, name="Đà Nẵng", require_geography=True, lat=16.06, lon=108.22)
        self.assertFalse(result["ok"])
        self.client.verify_image.assert_not_called()
        self.client.image_geosearch.assert_called_once()

    def test_exhausted_vision_budget_does_not_enable_external_search(self):
        self.resolver.VISION_VERIFY_LIMIT = 0
        with patch("api_adapters.openverse_image_search") as lookup:
            result = self.resolver.resolve(NAME, entity=ENTITY)
        self.assertFalse(result["ok"])
        lookup.assert_not_called()
        self.client.verify_image.assert_not_called()

    def test_geographic_fallback_retains_one_search_on_provider_outage(self):
        self.client.image_geosearch.return_value = commons(1)
        self.client.verify_image.side_effect = lambda *args: receipt(PHOTO["url"], NAME, "")
        result = self.resolve(response={"ok": False}, require_geography=True, **POINT)
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "commons_geosearch")
        self.client.image_geosearch.assert_called_once()

    def test_explicit_coordinates_and_pixel_check_both_required(self):
        self.client.verify_image.side_effect = None
        self.client.verify_image.return_value = {"ok": False, "status": "HOLD_AI_VISION_UNMETERED"}
        result = self.resolve(dict(PHOTO, latitude=16.47, longitude=107.58), require_geography=True, **POINT)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["image_url"])
        self.client.verify_image.assert_called_once()

    def test_short_circuit_malformed_response_preserves_commons(self):
        self.client.image_depicts.return_value = commons(1)
        self.client.verify_image.side_effect = lambda *args: receipt(PHOTO["url"], NAME, "")
        result = self.resolve(response={"ok": True, "data": ["bad"]})
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "commons_search")

    def test_cache_partition_and_disable_apply_before_cache(self):
        with patch("api_adapters.openverse_image_search", return_value={"ok": True, "data": {"results": []}}) as lookup:
            self.client.openverse_image(NAME, 5)
            for _ in range(2):
                self.client.openverse_image(NAME, 5, independent_reference_only=True)
            self.assertEqual(lookup.call_count, 2)
            self.client.live_image_vision = False
            self.assertFalse(self.client.openverse_image(NAME, 5, independent_reference_only=True)["ok"])
            self.assertEqual(lookup.call_count, 2)
