"""Offline regression cases for Commons retrieval, review budgets and publication gates."""
import unittest
import unicodedata
from unittest.mock import Mock, call, patch

import api_adapters
import public_apis
from image_entity_resolution import VerifiedImageResolver, _file_page, _vision_shortlist
from provider_budget import provider_budget


NAME = "Ngọ Môn"
ENTITY = {"wikidata": {"id": "Q123", "aliases": ["Meridian Gate", "Ngo Mon", "Gate"]}}
POINT = {"lat": 16.47, "lon": 107.58}


def page(title="Ngọ Môn.jpg", number=1, *, point=None, author="Photographer", licence="CC BY 4.0"):
    meta = {"LicenseShortName": {"value": licence}, "Artist": {"value": author}}
    return {"title": "File:" + title, "index": number, "coordinates": [point] if point else [],
            "imageinfo": [{"url": f"https://images.example.org/{number}.jpg",
                           "mime": "image/jpeg", "extmetadata": meta}]}


def pages(*items):
    return {"ok": True, "data": {"query": {"pages": dict(enumerate(items))}}}


def claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


def adapter(**claims):
    fake = Mock(live_image_vision=True)
    fake.wikidata_entity.return_value = {"ok": True, "data": {"entities": {"Q123": {"claims": claims}}}}
    fake.image_depicts.return_value = fake.image.return_value = fake.image_geosearch.return_value = pages()
    fake.openverse_image.return_value = {"ok": True, "data": {"results": []}}
    fake.verify_image.return_value = {"ok": True, "result": {"analysis": {
        "match_score": 95, "verdict": "MATCH", "observed_subjects": [NAME], "contradictions": []}}}
    return fake


class MediaRankFusion(unittest.TestCase):
    def test_rrf_one_vote_per_file_per_channel_and_stable_selection(self):
        def row(score, title, number, distance=None, depicts=None):
            candidate = {"url": f"https://images.example.org/{number}.jpg",
                         "source_url": _file_page(title), "_depicts_rank": depicts}
            return score, title, distance, candidate

        text = row(99, "Ngọ Môn.jpg", 1)
        duplicate = row(98, unicodedata.normalize("NFD", "Ngọ_Môn.jpg"), 2)
        near = row(40, "Nearby.jpg", 3, 0.1)
        fused = row(30, "Depicted.jpg", 4, 0.2, 1)
        same_url = row(20, "Alternate title.jpg", 1)
        rows = [text, duplicate, near, fused, same_url]
        for order in (rows, rows[::-1]):
            self.assertEqual(_vision_shortlist(order, 3), [fused[3], near[3], text[3]])
            self.assertEqual(len(_vision_shortlist(order, 5)), 3)

    def test_zero_review_budget_never_calls_vision(self):
        fake = adapter()
        fake.image_depicts.return_value = pages(page())
        resolver = VerifiedImageResolver(fake)
        resolver.VISION_VERIFY_LIMIT = 0
        self.assertFalse(resolver.resolve(NAME, entity=ENTITY)["ok"])
        fake.verify_image.assert_not_called()

    def test_p180_consumes_one_search_slot_and_preserves_visual_budget(self):
        fake = adapter()
        fake.image_depicts.return_value = pages(page(), page(unicodedata.normalize("NFD", "Ngọ_Môn.jpg"), 2),
                                                page("Ngọ Môn 3.jpg", 3), page("Ngọ Môn 4.jpg", 4),
                                                page("Ngọ Môn 5.jpg", 5))
        result = VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY)
        self.assertTrue(result["ok"])
        fake.image_depicts.assert_called_once_with("Q123")
        self.assertEqual(fake.image.call_args_list, [call(NAME), call("Meridian Gate")])
        calls = fake.verify_image.call_args_list
        self.assertEqual(len(calls), 3)
        self.assertEqual(sum(c.args[0].endswith(("/1.jpg", "/2.jpg")) for c in calls), 1)
        self.assertTrue(all("Q123" in c.args[2] for c in calls))
        receipt = result["visual_verification"]["checked_image"]
        self.assertEqual(receipt["source_url"], result["source_url"])
        self.assertEqual(receipt["url"], result["image_url"])

    def test_p180_needs_typed_id_and_enabled_vision(self):
        for enabled, entity in ((False, ENTITY), (True, None), (True, {"id": "Q0"}), (True, {"id": "dst:hue"})):
            with self.subTest(enabled=enabled, entity=entity):
                fake = adapter()
                fake.live_image_vision = enabled
                VerifiedImageResolver(fake).resolve(NAME, entity=entity)
                fake.image_depicts.assert_not_called()
                self.assertLessEqual(fake.image.call_count, 3)

    def test_p180_is_a_lead_and_cannot_replace_pixels_or_metadata(self):
        for change in ({"match_score": 84}, {"verdict": "MISMATCH"}, {"contradictions": ["wrong gate"]},
                       {"observed_subjects": ["Huế"]}, {"observed_subjects": []}):
            with self.subTest(change=change):
                fake = adapter()
                fake.image_depicts.return_value = pages(page(point=POINT))
                fake.verify_image.return_value["result"]["analysis"].update(change)
                result = VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY, **POINT)
                self.assertFalse(result["ok"])
                self.assertIsNone(result["image_url"])
                fake.verify_image.assert_called_once()
        fake = adapter()
        fake.image_depicts.return_value = pages(page("Untitled.jpg"))
        result = VerifiedImageResolver(fake).resolve(NAME, entity={"id": "Q123"})
        self.assertFalse(result["ok"])
        self.assertLess(result["score"], VerifiedImageResolver.ACCEPT_CONFIDENCE)

    def test_p180_filters_malformed_and_unlicensed_rows_before_review(self):
        fake = adapter()
        fake.image_depicts.return_value = pages(None, {"title": "File:Broken.jpg", "imageinfo": "bad"},
                                                page(author=""), page(licence="CC BY-NC 4.0"),
                                                dict(page(), title="Category:Ngọ Môn"))
        self.assertFalse(VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY)["ok"])
        fake.verify_image.assert_not_called()

    def test_restricted_p180_result_cannot_reenter_through_text_search(self):
        fake = adapter()
        restricted = pages(page(licence="CC BY-NC 4.0"))
        fake.image_depicts.return_value = fake.image.return_value = restricted
        result = VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY)
        fake.image_depicts.assert_called_once_with("Q123")
        fake.image.assert_called()
        fake.verify_image.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertIsNone(result["image_url"])

    def test_malformed_entity_envelopes_do_not_authorize_exact_lookups(self):
        broken = {"P18": [None, {"mainsnak": "bad"}, {"mainsnak": {"datavalue": []}}]}
        for response in (None, [], {"ok": True, "data": {"entities": []}},
                         {"ok": True, "data": {"entities": {"Q123": {"claims": broken}}}}):
            with self.subTest(response=response):
                fake = adapter()
                fake.wikidata_entity.return_value = response
                result = VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY)
                self.assertFalse(result["ok"])
                fake.image_exact.assert_not_called()
                fake.verify_image.assert_not_called()

    def test_failed_p18_response_with_matching_page_is_not_evidence(self):
        fake = adapter(P18=[claim("Ngọ Môn.jpg")])
        fake.image_exact.return_value = {**pages(page()), "ok": False}
        result = VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY)
        fake.image_exact.assert_called_once_with("Ngọ Môn.jpg")
        fake.verify_image.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertIsNone(result["image_url"])

    def test_p18_requires_matching_file_and_non_conflicting_geography(self):
        location = claim({"latitude": POINT["lat"], "longitude": POINT["lon"]})
        for candidate, accepted in ((page(), True), (page(point=POINT), True),
                                    (page("Unrelated.jpg", point=POINT), False),
                                    (page(point={"lat": 10, "lon": 106}), False),
                                    (page(point={"lat": 16.47}), False)):
            with self.subTest(candidate=candidate):
                fake = adapter(P625=[location], P18=[claim("Ngọ Môn.jpg")])
                fake.image_exact.return_value = pages(candidate)
                result = VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY, require_geography=True, **POINT)
                self.assertEqual(result["ok"], accepted)
                self.assertEqual(fake.verify_image.call_count, int(accepted))
                if accepted:
                    self.assertEqual(result["source"], "wikidata_p18")
                    fake.image_depicts.assert_not_called()

    def test_deprecated_image_or_location_cannot_authorize_an_exact_lookup(self):
        for property_id in ("P18", "P625"):
            claims = {"P18": [claim("Ngọ Môn.jpg")], "P625": [claim({"latitude": 16.47, "longitude": 107.58})]}
            claims[property_id][0]["rank"] = "deprecated"
            fake = adapter(**claims)
            self.assertFalse(VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY, require_geography=True, **POINT)["ok"])
            fake.image_exact.assert_not_called()
            fake.verify_image.assert_not_called()

    def test_bad_required_location_stops_before_any_adapter_call(self):
        for coord in (None, "16.47", True, 91, float("nan"), float("inf")):
            fake = adapter()
            result = VerifiedImageResolver(fake).resolve(NAME, entity=ENTITY, require_geography=True, lat=coord, lon=107)
            self.assertFalse(result["ok"])
            self.assertEqual(fake.method_calls, [])

    @patch.object(public_apis.PublicProvider, "get", return_value={"ok": True})
    def test_depicts_transport_bounds_and_validation(self, get):
        for value in (None, 123, "Q0", "Q01", "Q1 extra", "Q1234567890123456"):
            self.assertFalse(public_apis.wikimedia_depicts_search(value)["ok"])
        get.assert_not_called()
        public_apis.wikimedia_depicts_search("Q123")
        get.assert_called_once()
        path, params = get.call_args.args
        self.assertEqual(path, "/w/api.php")
        self.assertEqual(params["gsrsearch"], "haswbstatement:P180=Q123 filetype:bitmap")
        self.assertEqual((params["gsrnamespace"], params["gsrlimit"]), (6, 5))
        self.assertEqual(get.call_args.kwargs, {"max_attempts": 1, "follow_redirects": False})

    @patch.object(api_adapters, "production_provider_hold", return_value=None)
    @patch.object(api_adapters, "wikimedia_depicts_search", return_value=pages())
    def test_provider_budget_and_holds_apply_before_fetch_or_cache(self, fetch, hold):
        client = api_adapters.OpenAPIAdapter()
        client.live_wikidata = client.live_image_vision = True
        client.cache_ttls["image"] = 60
        with provider_budget(0.001):
            self.assertFalse(client.image_depicts("Q123")["ok"])
        fetch.assert_not_called()
        self.assertTrue(client.image_depicts("Q123")["ok"])
        self.assertEqual(client.image_depicts("Q123")["cache"], "hit")
        for enabled, vision, reason in ((False, True, None), (True, False, None), (True, True, "held")):
            client.live_wikidata, client.live_image_vision = enabled, vision
            hold.return_value = reason
            self.assertFalse(client.image_depicts("Q123")["ok"])
        fetch.assert_called_once_with("Q123")
