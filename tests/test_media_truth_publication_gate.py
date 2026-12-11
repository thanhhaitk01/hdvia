import unittest
from media_warehouse import (
    build_media_record, license_reuse_allowed, media_is_publishable,
    pixel_verification_passes,
)


def visual(**changes):
    value={"status":"VERIFIED","score":95,"verdict":"MATCH",
           "observed_subjects":["Imperial City of Hue"],"contradictions":[]}
    value.update(changes)
    return value


class MediaTruthPublicationGateTests(unittest.TestCase):
    def test_license_policy_allows_reusable_cc_and_public_domain(self):
        for license_name in ("CC BY 4.0","CC BY-SA 2.0","CC0","Public Domain Mark"):
            self.assertTrue(license_reuse_allowed(license_name), license_name)

    def test_license_policy_rejects_nc_nd_and_unknown(self):
        for license_name in ("CC BY-NC 4.0","CC BY-ND 4.0","REVIEW_REQUIRED",""):
            self.assertFalse(license_reuse_allowed(license_name), license_name)

    def test_pixel_verification_requires_explicit_match_and_observed_subject(self):
        self.assertTrue(pixel_verification_passes({"visual_verification":visual()}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(score=84)}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(verdict="MISMATCH")}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(observed_subjects=[])}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(contradictions=["wrong place"])}))

    def test_media_record_is_not_verified_by_confidence_alone(self):
        candidate={"url":"https://img.example/hue.jpg","source_url":"https://commons.wikimedia.org/wiki/File:Hue.jpg",
                   "license":"CC BY-SA 2.0","_source":"wikimedia","artist":"QA fixture creator"}
        record=build_media_record(entity_id="hue",entity_name="Huế",candidate=candidate,
                                  score=96,confidence="HIGH",evidence={})
        self.assertFalse(record["verified"])
        self.assertEqual(record["status"],"CANDIDATE")

    def test_media_record_requires_pixel_https_and_reusable_rights(self):
        candidate={"url":"https://img.example/hue.jpg","source_url":"https://commons.wikimedia.org/wiki/File:Hue.jpg",
                   "license":"CC BY-SA 2.0","_source":"wikimedia","artist":"QA fixture creator"}
        record=build_media_record(entity_id="hue",entity_name="Huế",candidate=candidate,
                                  score=96,confidence="HIGH",evidence={"visual_verification":visual()})
        self.assertTrue(record["verified"])
        self.assertTrue(media_is_publishable(record))
        bad=build_media_record(entity_id="hue",entity_name="Huế",
            candidate={**candidate,"license":"CC BY-NC 4.0"},score=96,confidence="HIGH",
            evidence={"visual_verification":visual()})
        self.assertFalse(bad["verified"])

    def test_publishability_rejects_http_and_unverified_records(self):
        record={"verified":True,"url":"http://img.example/hue.jpg",
                "source_url":"https://commons.wikimedia.org/wiki/File:Hue.jpg",
                "license":"CC BY-SA 2.0","visual_verification":visual()}
        self.assertFalse(media_is_publishable(record))
        record["url"]="https://img.example/hue.jpg"
        record["verified"]=False
        self.assertFalse(media_is_publishable(record))


    def test_attribution_required_licence_cannot_pass_without_creator(self):
        from media_warehouse import review_reasons
        base={"url":"https://example.invalid/qa.jpg","source_url":"https://example.invalid/source",
              "license":"CC BY-SA 4.0","_source":"qa"}
        for artist in (None,"","  ","unknown","không rõ"):
            with self.subTest(artist=artist):
                rec=build_media_record(entity_id="qa:place",entity_name="QA",candidate={**base,"artist":artist},
                    score=95,confidence="HIGH",evidence={"visual_verification":visual()})
                self.assertFalse(rec["verified"])
                self.assertIn("ATTRIBUTION_REVIEW_REQUIRED",review_reasons(rec))
                self.assertFalse(media_is_publishable({**rec,"verified":True}))
        for licence in ("CC0","Public Domain Mark"):
            rec=build_media_record(entity_id="qa:place",entity_name="QA",candidate={**base,"license":licence},
                score=95,confidence="HIGH",evidence={"visual_verification":visual()})
            self.assertTrue(media_is_publishable(rec))

    def test_acquisition_preserves_creator_and_blocks_missing_creator(self):
        from unittest.mock import patch, Mock
        import media_acquisition
        base={"ok":True,"image_url":"https://example.invalid/qa.jpg","source_url":"https://example.invalid/source",
              "entity_id":"qa:place","source":"qa","score":95,"confidence":"HIGH",
              "visual_verification":visual(),"provenance":{"license":"CC BY 4.0"}}
        for artist,expected in (("QA creator",1),(None,0)):
            adapter=Mock()
            adapter.geocode.return_value={"ok":False}
            entity=Mock()
            entity.resolve.return_value={"confidence":"HIGH"}
            resolver=Mock()
            resolver.resolve.return_value={**base,"artist":artist}
            with patch.object(media_acquisition,"OpenAPIAdapter",return_value=adapter), patch.object(media_acquisition,"EntityResolver",return_value=entity), patch.object(media_acquisition,"VerifiedImageResolver",return_value=resolver), patch.object(media_acquisition,"upsert_records",return_value={"changed":expected}) as store:
                result=media_acquisition.run(["QA"])
                self.assertEqual(result["verified"],expected)
                self.assertEqual(result["errors"],[])
                if expected:
                    self.assertEqual(store.call_args.args[0][0]["artist"],artist)
                else:
                    store.assert_not_called()


    def test_media_requires_entity_identifier(self):
        from media_warehouse import review_reasons
        candidate={"url":"https://example.invalid/qa.jpg","source_url":"https://example.invalid/source",
                   "license":"CC BY 4.0","artist":"QA creator"}
        for missing in ("", "  ", "unknown", "none", "unresolved"):
            with self.subTest(entity_id=missing):
                rec=build_media_record(entity_id=missing,entity_name="QA",candidate=candidate,
                    score=95,confidence="HIGH",evidence={"visual_verification":visual()})
                self.assertFalse(rec["verified"])
                self.assertFalse(media_is_publishable({**rec,"verified":True}))
                self.assertIn("ENTITY_ID_MISSING",review_reasons(rec))
        rec=build_media_record(entity_id="qa:place",entity_name="QA",candidate=candidate,
            score=95,confidence="HIGH",evidence={"visual_verification":visual()})
        self.assertTrue(media_is_publishable(rec))

    def test_pixel_score_and_subject_payload_are_bounded(self):
        for invalid in (101, -1, float("inf"), float("nan"), "Infinity", "not-a-number"):
            with self.subTest(score=invalid):
                self.assertFalse(pixel_verification_passes({"visual_verification":visual(score=invalid)}))
        for invalid in ([None],[{}],[123],[" "],[]):
            with self.subTest(observed=invalid):
                self.assertFalse(pixel_verification_passes({"visual_verification":visual(observed_subjects=invalid)}))
        for score in (85,100):
            self.assertTrue(pixel_verification_passes({"visual_verification":visual(score=score)}))


    def test_blocked_status_overrides_positive_visual_evidence(self):
        candidate = {"url": "https://example.invalid/a.jpg",
                     "source_url": "https://example.invalid/file",
                     "license": "CC BY 4.0", "artist": "QA creator"}
        rec = build_media_record(entity_id="qa:place", entity_name="QA",
            candidate=candidate, score=95, confidence="HIGH",
            evidence={"visual_verification": visual()})
        self.assertTrue(media_is_publishable(rec))
        for status in ("REJECTED", "REVOKED", "QUARANTINED", "CANDIDATE"):
            self.assertFalse(media_is_publishable({**rec, "status": status}))

    def test_automated_upsert_retains_blocked_record_and_source(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import media_warehouse as warehouse
        old = {"media_id": "blocked", "entity_id": "qa:place",
               "source_url": "https://example.invalid/file", "status": "REJECTED",
               "verified": False, "reason": "wrong entity"}
        incoming = {**old, "status": "VERIFIED", "verified": True}
        alternate = {**incoming, "media_id": "alternate"}
        other = {**incoming, "media_id": "other",
                 "source_url": "https://example.invalid/other"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "media.json"
            path.write_text(json.dumps({"records": [old]}))
            with patch.object(warehouse, "MEDIA_INDEX", path):
                result = warehouse.upsert_records([incoming, alternate, other])
            self.assertEqual(result["blocked"], 2)
            self.assertEqual(result["changed"], 1)
            self.assertEqual(json.loads(path.read_text())["records"], [old, other])

    def test_corrupt_index_and_interrupted_replace_preserve_bytes(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import media_warehouse as warehouse
        record = {"media_id": "new", "status": "CANDIDATE"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "media.json"
            with patch.object(warehouse, "MEDIA_INDEX", path):
                path.write_text("{broken")
                with self.assertRaises(ValueError):
                    warehouse.upsert_records([record])
                self.assertEqual(path.read_text(), "{broken")
                original = '{"records": []}'
                path.write_text(original)
                with patch.object(Path, "replace", side_effect=OSError("fixture")):
                    with self.assertRaises(OSError):
                        warehouse.upsert_records([record])
                self.assertEqual(path.read_text(), original)
                self.assertEqual(list(Path(directory).iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
