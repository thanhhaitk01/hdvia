"""A withdrawn observation must leave the same answer as an initially held photo."""
import unittest
from copy import deepcopy
from unittest.mock import patch

import answer_photos as photos


def recognize_empty(_):
    return {"entities": [], "ambiguities": []}


class PhotoWithdrawal(unittest.TestCase):
    def setUp(self):
        self.records = []
        index = patch.object(photos.warehouse, "_read_index", return_value=({"records": self.records}, b""))
        index.start()
        self.addCleanup(index.stop)
        self.sites = [p for p in photos.CATALOGUE if p.entity_id.startswith("photo:")]
        self.assertTrue(self.sites)

    def test_late_revocation_matches_early_hold_for_each_site_and_intro(self):
        for photo in self.sites:
            for prefix, intent in (("Giới thiệu về ", "DESTINATION"), ("Tổng quan về ", "DESTINATION"),
                                   ("Thuyết minh về ", "GUIDE_SCRIPT")):
                query = prefix + photo.name
                with self.subTest(query=query):
                    self.records.clear()
                    initial = photos.site_observation(query, recognize_empty)
                    display, images = photos.illustrate(query, initial)
                    self.assertEqual([image["asset_sha256"] for image in images], [photo.asset_sha256])
                    self.assertIn(photo.caption, display["answer"])
                    self.assertIn("Chưa đủ dữ kiện", display["answer"])
                    before = deepcopy(initial)
                    self.records.append({"media_id": "sample", "source_url": photo.source_url, "status": "REVOKED"})
                    early = photos.site_observation(query, recognize_empty)
                    self.assertEqual(early["intent"], intent)
                    self.assertEqual(early["intents"], [intent])
                    self.assertEqual(early["subjects"][0]["entity_id"], photo.entity_id)
                    self.assertEqual(early["data_status"], "UNKNOWN")
                    self.assertEqual(early["knowledge_evidence"], [])
                    self.assertIn("Chưa đủ dữ kiện", early["answer"])
                    self.assertIn(photo.name, early["answer"])
                    self.assertNotIn(photo.caption, early["answer"])
                    self.assertNotIn("photo_reference_id", early)
                    self.assertNotIn("media_freshness_verified", early)
                    self.assertEqual(photos.illustrate(query, initial), (early, []))
                    self.assertEqual(initial, before)

    def test_unreadable_inventory_discards_stale_text_and_metadata(self):
        photo = self.sites[0]
        query = "Thuyết minh về " + photo.name
        initial = photos.site_observation(query, recognize_empty)
        initial["subjects"][0]["source_url"] = photo.source_url
        initial["credit"] = photos.credit(photo)
        initial["answer"] += "\nNội dung rút lại."
        with patch.object(photos.warehouse, "_read_index", side_effect=ValueError("bad index")):
            early = photos.site_observation(query, recognize_empty)
            self.assertEqual(photos.illustrate(query, initial), (early, []))
            self.assertNotIn(photo.source_url, str(early))
            self.assertNotIn(photo.caption, str(early))

    def test_explicit_photo_request_stays_media_after_withdrawal(self):
        photo = self.sites[0]
        query = "Cho xem ảnh " + photo.name
        subject = photos.request_subject(query, recognize_empty)
        initial = photos.reference_answer(query, subject)
        self.assertEqual(initial["data_status"], "REFERENCE")
        self.records.append({"media_id": "sample", "asset_sha256": photo.asset_sha256,
                             "publication_authorized": False})
        result, images = photos.illustrate(query, initial)
        self.assertEqual(images, [])
        self.assertEqual(result["intent"], "MEDIA")
        self.assertEqual(result["data_status"], "UNKNOWN")
        self.assertNotIn(photo.caption, result["answer"])
        self.assertNotIn("photo_reference_id", result)
