import unittest
from image_entity_resolution import VerifiedImageResolver


def page(title, url, desc, lat=None, lon=None):
    meta = {"ImageDescription": {"value": desc}}
    if lat is not None:
        meta["GPSLatitude"] = {"value": str(lat)}
    if lon is not None:
        meta["GPSLongitude"] = {"value": str(lon)}
    return {"title": title, "imageinfo": [{"thumburl": url, "extmetadata": meta}]}


class FakeAdapter:
    def wikidata_entity(self, entity_id):
        claim = {"mainsnak": {"datavalue": {"value": "Japanese Bridge in Hoi An.jpg"}}}
        return {"ok": True, "data": {"entities": {
            entity_id: {"claims": {"P18": [claim]}}
        }}}

    def image_exact(self, title):
        p = page("File:" + title, "https://commons.example/exact.jpg",
                 "Japanese Bridge, Hoi An, Vietnam", 15.8777, 108.3268)
        return {"ok": True, "data": {"query": {"pages": {"1": p}}}}

    def image(self, name):
        p1 = page("File:Golden Bridge Ba Na Hills.jpg",
                  "https://commons.example/wrong.jpg",
                  "Golden Bridge, Ba Na Hills, Vietnam")
        p2 = page("File:Japanese Bridge Hoi An.jpg",
                  "https://commons.example/right.jpg",
                  "Japanese Bridge, Hoi An, Vietnam", 15.8777, 108.3268)
        return {"ok": True, "data": {"query": {"pages": {"2": p1, "3": p2}}}}

    def image_geosearch(self, lat, lon, radius_m=5000, limit=10):
        return {"ok": True, "data": {"query": {"pages": {}}}}


class TestVerifiedImageResolution(unittest.TestCase):
    def test_wikidata_p18_wins_and_is_verified(self):
        r = VerifiedImageResolver(FakeAdapter()).resolve(
            "Chùa Cầu Hội An",
            entity={"wikidata": {"id": "Q1091054", "label": "Japanese Bridge"}},
            lat=15.8777, lon=108.3268,
        )
        self.assertTrue(r["ok"])
        self.assertEqual(r["source"], "wikidata_p18")
        self.assertEqual(r["entity_id"], "Q1091054")
        self.assertGreaterEqual(r["score"], 88)
        self.assertEqual(r["image_status"], "SOURCE_VERIFIED")

    def test_wrong_only_candidate_is_rejected(self):
        class WrongOnly(FakeAdapter):
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                p = page("File:Golden Bridge Ba Na Hills.jpg",
                         "https://commons.example/wrong.jpg",
                         "Golden Bridge, Ba Na Hills")
                return {"ok": True, "data": {"query": {"pages": {"1": p}}}}
        r = VerifiedImageResolver(WrongOnly()).resolve(
            "Chùa Cầu Hội An",
            entity={"wikidata": {"id": "Q1091054"}},
            lat=15.8777, lon=108.3268,
        )
        self.assertFalse(r["ok"])
        self.assertIn(r["reason"],
                      {"candidate_below_verified_threshold", "no_verified_candidate"})

    def test_no_guess_when_unverified(self):
        class Empty(FakeAdapter):
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                return {"ok": True, "data": {"query": {"pages": {}}}}
        r = VerifiedImageResolver(Empty()).resolve("Địa điểm chưa xác định")
        self.assertFalse(r["ok"])
        self.assertEqual(r["confidence"], "NONE")

    def test_pixel_mismatch_cannot_pass_on_filename_or_metadata(self):
        class VisionReject(FakeAdapter):
            live_image_vision = True
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                p = page("File:Hoang_Sa_Vietnam.jpg",
                         "https://commons.example/wrong.jpg",
                         "Hoang Sa, Vietnam")
                return {"ok": True, "data": {"query": {"pages": {"1": p}}}}
            def verify_image(self, image_url, entity_name, context=""):
                return {"ok": True, "result": {"analysis": {
                    "match_score": 12, "verdict": "MISMATCH",
                    "observed_subjects": ["unrelated landmark"],
                    "location_cues": [], "contradictions": ["visual content does not match target"],
                    "explanation": "Pixel-level review rejects the candidate."
                }}}
        r = VerifiedImageResolver(VisionReject()).resolve(
            "Hoàng Sa",
            lat=16.5, lon=111.7,
        )
        self.assertFalse(r["ok"])
        self.assertIn("visual", " ".join(r["evidence"]["reasons"]))
        self.assertEqual(r["visual_verification"]["verdict"], "MISMATCH")

    def test_pixel_match_requires_explicit_match_and_observed_subject(self):
        class VisionAccept(FakeAdapter):
            live_image_vision = True
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                p = page("File:Japanese_Bridge_Hoi_An.jpg",
                         "https://commons.example/right.jpg",
                         "Japanese Bridge, Hoi An, Vietnam")
                return {"ok": True, "data": {"query": {"pages": {"1": p}}}}
            def verify_image(self, image_url, entity_name, context=""):
                return {"ok": True, "result": {"analysis": {
                    "match_score": 91, "verdict": "MATCH",
                    "observed_subjects": ["Japanese Bridge in Hoi An"],
                    "location_cues": ["Hoi An"],
                    "contradictions": [],
                    "explanation": "Observed subject matches the requested landmark."
                }}}
        r = VerifiedImageResolver(VisionAccept()).resolve("Chùa Cầu Hội An")
        self.assertTrue(r["ok"])
        self.assertEqual(r["visual_verification"]["verdict"], "MATCH")
        self.assertEqual(r["visual_verification"]["score"], 91.0)
        self.assertEqual(r["image_status"], "PIXEL_VERIFIED")

    def test_pixel_match_without_observed_subject_is_rejected(self):
        class VisionNoSubject(FakeAdapter):
            live_image_vision = True
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                p = page("File:Japanese_Bridge_Hoi_An.jpg",
                         "https://commons.example/right.jpg",
                         "Japanese Bridge, Hoi An, Vietnam")
                return {"ok": True, "data": {"query": {"pages": {"1": p}}}}
            def verify_image(self, image_url, entity_name, context=""):
                return {"ok": True, "result": {"analysis": {
                    "match_score": 98, "verdict": "MATCH", "observed_subjects": [],
                    "location_cues": ["Hoi An"], "contradictions": [],
                    "explanation": "No observed subject was returned."
                }}}
        r = VerifiedImageResolver(VisionNoSubject()).resolve("Chùa Cầu Hội An")
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "pixel_evidence_rejected")

    def test_pixel_verification_can_fall_back_to_next_candidate(self):
        class FirstVisualMismatch(FakeAdapter):
            live_image_vision = True
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                wrong = page("File:Golden Bridge Ba Na Hills.jpg",
                             "https://commons.example/wrong.jpg",
                             "Japanese Bridge Hoi An, Vietnam")
                right = page("File:Japanese Bridge Hoi An.jpg",
                             "https://commons.example/right.jpg",
                             "Japanese Bridge Hoi An, Vietnam")
                return {"ok": True, "data": {"query": {"pages": {"1": wrong, "2": right}}}}
            def verify_image(self, image_url, entity_name, context=""):
                if image_url.endswith("wrong.jpg"):
                    analysis = {
                        "match_score": 10, "verdict": "MISMATCH",
                        "observed_subjects": ["Golden Bridge"],
                        "location_cues": ["Ba Na Hills"],
                        "contradictions": ["wrong landmark"],
                        "explanation": "Visual content contradicts the target."
                    }
                else:
                    analysis = {
                        "match_score": 92, "verdict": "MATCH",
                        "observed_subjects": ["Japanese Bridge in Hoi An"],
                        "location_cues": ["Hoi An"],
                        "contradictions": [],
                        "explanation": "Visual content matches the target."
                    }
                return {"ok": True, "result": {"analysis": analysis}}
        r = VerifiedImageResolver(FirstVisualMismatch()).resolve("Chùa Cầu Hội An")
        self.assertTrue(r["ok"])
        self.assertEqual(r["title"], "File:Japanese Bridge Hoi An.jpg")
        self.assertEqual(r["visual_verification"]["verdict"], "MATCH")

    def test_pixel_verification_unavailable_fails_closed_when_enabled(self):
        class VisionUnavailable(FakeAdapter):
            live_image_vision = True
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                p = page("File:Japanese_Bridge_Hoi_An.jpg",
                         "https://commons.example/right.jpg",
                         "Japanese Bridge, Hoi An, Vietnam")
                return {"ok": True, "data": {"query": {"pages": {"1": p}}}}
            def verify_image(self, image_url, entity_name, context=""):
                return {"ok": False, "status": "VISION_UNAVAILABLE"}
        r = VerifiedImageResolver(VisionUnavailable()).resolve("Chùa Cầu Hội An")
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "pixel_verification_unavailable")

    def test_sovereignty_context_is_explicit_for_hoang_sa_truong_sa(self):
        class NoImage(FakeAdapter):
            def wikidata_entity(self, entity_id):
                return {"ok": True, "data": {"entities": {entity_id: {"claims": {}}}}}
            def image(self, name):
                return {"ok": True, "data": {"query": {"pages": {}}}}
        r = VerifiedImageResolver(NoImage()).resolve("Trường Sa")
        self.assertIn("lập trường chính thức của Việt Nam", r["sovereignty_context"])
        self.assertIn("Trường Sa", r["sovereignty_context"])


if __name__ == "__main__":
    unittest.main()
