"""A Unicode spelling change must not bypass a Commons photo hold."""
import json
import unittest
import unicodedata
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote, unquote

import answer_photos as photos
import media_warehouse as warehouse


class PhotoSourceIdentity(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.index = Path(directory.name) / "media_index.json"
        index = patch.object(warehouse, "MEDIA_INDEX", self.index)
        index.start()
        self.addCleanup(index.stop)
        self.photo = next(p for p in photos.CATALOGUE if p.entity_id == "photo:ngo-mon-hue")
        self.query = "Cho xem ảnh Ngọ Môn Huế"
        self.result = {"ok": True, "intent": "MEDIA", "data_status": "UNKNOWN",
                       "places": [{"entity_id": "dst:hue", "name": "Huế"}]}
        self.nfc, self.nfd = (quote(unicodedata.normalize(form, unquote(self.photo.source_url)), safe=":/")
                              for form in ("NFC", "NFD"))
        self.assertNotEqual(self.nfc, self.nfd)

    def check_source(self, source, *records):
        self.index.write_text(json.dumps({"records": records}), encoding="utf-8")
        with patch.object(photos, "CATALOGUE", (replace(self.photo, source_url=source),)):
            return photos.illustrate(self.query, self.result)

    def test_holds_apply_in_both_directions_with_or_without_asset_hash(self):
        holds = ({"status": "REVOKED"}, {"status": "QUARANTINED"}, {"status": "REJECTED"},
                 {"publication_authorized": False}, {"manual_source_review": {"publication_authorized": False}},
                 {"identity_binding": {"state": "HOLD_CANONICAL_IMAGE_SUBJECT_REVIEW"}})
        for source, alias in ((self.nfc, self.nfd), (self.nfd, self.nfc)):
            display, images = self.check_source(source)
            self.assertEqual(display["data_status"], "REFERENCE")
            self.assertEqual([image["source_url"] for image in images], [source])
            for hold in holds:
                for digest in ({}, {"asset_sha256": self.photo.asset_sha256}):
                    with self.subTest(source=source, hold=hold, digest=bool(digest)):
                        row = {"media_id": "sample", "source_url": alias, **hold, **digest}
                        self.assertEqual(self.check_source(source, row), (self.result, []))

    def test_distinct_files_do_not_inherit_holds_by_similarity(self):
        for original, other in (("Ngọ", "Ngo"), ("img", "Img"), ("02.jpg", "０２.jpg"), ("02.jpg", "03.jpg")):
            with self.subTest(other=other):
                alias = quote(unquote(self.nfc).replace(original, other), safe=":/")
                row = {"media_id": "sample", "source_url": alias, "status": "REVOKED"}
                display, images = self.check_source(self.nfc, row)
                self.assertEqual(display["data_status"], "REFERENCE")
                self.assertEqual([image["source_url"] for image in images], [self.nfc])

    def test_retained_reference_uses_same_file_key_and_preserves_provider_scope(self):
        row = {"media_id": "sample", "provider_entity_id": "Q1", "status": "REVOKED",
               "source_url": self.nfd.replace("_", "%20")}
        self.index.write_text(json.dumps({"records": [row]}), encoding="utf-8")
        for provider, held in (("Q1", True), ("Q2", False)):
            reference = {"entity_id": provider, "source_url": self.nfc}
            self.assertIs(warehouse.retained_image_reference_blocked(reference), held)
