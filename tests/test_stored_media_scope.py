"""Synthetic retained photo evidence only. No media fetch, publication, or live index."""
import json
import os
import unittest
from unittest.mock import patch

import media_warehouse as warehouse


class StoredMediaScopeTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1", "VERCEL_ENV": "qa",
                                      "HDVIA_PRODUCTION_LEDGER_READ": "0"})
        env.start()
        self.addCleanup(env.stop)
        self.candidate = {"url": "https://example.invalid/qa.jpg",
                          "source_url": "https://example.invalid/source",
                          "license": "CC BY 4.0", "artist": "QA photographer"}
        self.proof = {"status": "VERIFIED", "verdict": "MATCH", "score": 99,
                      "observed_subjects": ["Huế"], "contradictions": [],
                      "checked_image": {"subject": warehouse._subject_key("Huế"),
                                        "provider_entity_id": "dst:hue",
                                        "url": self.candidate["url"],
                                        "source_url": self.candidate["source_url"]}}

    def build(self, *, candidate=None, proof=None):
        return warehouse.build_media_record(
            entity_id="dst:hue", entity_name="Huế", candidate=candidate or self.candidate,
            score=99, confidence="HIGH", evidence={"visual_verification": proof or self.proof})

    def inventory(self, *records):
        doc = {"records": list(records)}
        with patch.object(warehouse, "_read_index", return_value=(doc, json.dumps(doc).encode())):
            return (warehouse.verified_images_for_entity("dst:hue", "Huế"),
                    warehouse.audit_inventory("Huế"))

    def test_scoped_observation_must_still_identify_the_stored_subject(self):
        for changes in ({"observed_subjects": ["Đà Nẵng"]},
                        {"primary_subject": "Đà Nẵng", "observed_subjects": ["Đà Nẵng", "Huế"]},
                        {"primary_subject": "Huế", "observed_subjects": ["Đà Nẵng"]}):
            with self.subTest(changes=changes):
                proof = {**self.proof, **changes}
                self.assertFalse(self.build(proof=proof)["verified"])
                stale = {**self.build(), "evidence": {"visual_verification": proof}}
                self.assertFalse(warehouse.media_is_publishable(stale))
                self.assertFalse(warehouse.media_is_publishable({**self.build(), "pixel_verification": proof}))
                photos, audit = self.inventory(stale)
                self.assertEqual(photos["images"], [])
                self.assertEqual(audit["issue_counts"]["PIXEL_PROOF_MISSING_OR_FAILED"], 1)

    def test_exact_subject_and_supported_scene_remain_available(self):
        for label in ("Huế", "Huế", "Huế và bậc đá"):
            with self.subTest(label=label):
                record = self.build(proof={**self.proof, "observed_subjects": [label]})
                self.assertTrue(warehouse.media_is_publishable(record))
                photos, audit = self.inventory(record)
                self.assertEqual(len(photos["images"]), 1)
                self.assertEqual(audit["publishable"], 1)
                self.assertEqual(audit["pixel_checks_performed"], 0)

    def test_provenance_and_review_holds_survive_candidate_construction_and_reacquisition(self):
        for changes in ({"publication_authorized": False},
                        {"manual_source_review": {"publication_authorized": False}},
                        {"provenance": {"license": "CC BY 4.0", "publication_authorized": False}},
                        {"status": "REVOKED"}):
            with self.subTest(changes=changes):
                held = self.build(candidate={**self.candidate, **changes})
                self.assertFalse(held["verified"])
                stale = {**self.build(), **changes}
                self.assertFalse(warehouse.media_is_publishable(stale))
                duplicate = {**self.build(), "media_id": "qa-other"}
                photos, audit = self.inventory(stale, duplicate)
                self.assertEqual(photos["images"], [])
                self.assertEqual(audit["blocked"], 2)
                self.assertEqual(self.inventory(held, duplicate)[0]["images"], [])

    def test_conflicting_provenance_license_does_not_disappear_during_construction(self):
        record = self.build(candidate={**self.candidate, "provenance": {"license": "CC BY-NC 4.0"}})
        self.assertFalse(record["verified"])
        self.assertIn("REUSE_RIGHTS_NOT_APPROVED", warehouse.review_reasons(record))

    def test_legacy_unscoped_and_resolver_alias_contracts_are_unchanged(self):
        proof = {**self.proof, "observed_subjects": ["Imperial City of Hue"]}
        resolver = {"name": "Huế", "entity_id": "dst:hue", "image_url": self.candidate["url"],
                    "source_url": self.candidate["source_url"], "visual_verification": proof}
        self.assertTrue(warehouse.pixel_verification_passes(resolver))
        del proof["checked_image"]
        self.assertTrue(warehouse.media_is_publishable(self.build(proof=proof)))


if __name__ == "__main__":
    unittest.main()
