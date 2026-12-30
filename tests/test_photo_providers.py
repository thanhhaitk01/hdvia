"""An independent photo has its own rights, date, subject and withdrawal key."""
from dataclasses import replace
import unittest
from unittest.mock import patch

import answer_photos as photos
from conversation_engine import ConversationIntelligenceEngine
from selfqa_feedback_loop import offline


class PhotoProviders(unittest.TestCase):
    def setUp(self):
        index = patch.object(photos.warehouse, "_read_index", return_value=({"records": []}, b""))
        self.index = index.start()
        self.addCleanup(index.stop)
        self.engine = ConversationIntelligenceEngine()

    def test_each_provider_by_name_returns_its_own_bytes(self):
        with offline():
            for photo in photos.CATALOGUE + photos.OTHER_VIEWS:
                label = photo.license.split()[0] if photo.license in photos.TERMS else "Wikimedia Commons"
                q = f"Cho xem ảnh từ {label} về {photo.name}"
                with self.subTest(q=q):
                    r = self.engine.answer(q, allow_inline_research=False)
                    display, images = photos.illustrate(q, r)
                    self.assertEqual([p["asset_sha256"] for p in images], [photo.asset_sha256])
                    self.assertEqual(images[0]["source_url"], photo.source_url)
                    self.assertFalse(display.get("media_freshness_verified"))
                    self.assertEqual(display["knowledge_evidence"], [])
                    self.assertEqual("chưa xác nhận năm chụp" in display["answer"], photo.date_type == "published")
                    self.assertEqual("chụp năm" in display["answer"], photo.date_type == "captured")

    def test_other_view_is_scoped_and_explicit_only(self):
        count = 0
        with offline():
            for p in photos.CATALOGUE:
                q = "Cho xem ảnh khác về " + p.name
                choices = photos.other_views(p)
                if not choices:
                    self.assertIsNone(photos._match(q))
                    continue
                count += 1
                with self.subTest(q=q):
                    r = self.engine.answer(q, allow_inline_research=False)
                    display, images = photos.illustrate(q, r)
                    self.assertEqual([image["asset_sha256"] for image in images], [choices[0].asset_sha256])
                    self.assertNotEqual(images[0]["asset_sha256"], p.asset_sha256)
                    self.assertEqual(images[0]["entity_id"], p.entity_id)
                    self.assertIn(choices[0].caption, display["answer"])
                    self.assertIsNone(photos._match(q + " hôm nay"))
                    self.assertIsNone(photos._match(q + " và Huế"))
        self.assertGreaterEqual(count, 12)

    def test_stock_credit_is_scoped_to_the_provider_and_reviewed_revision(self):
        for photo in photos.CATALOGUE + photos.OTHER_VIEWS:
            if photo.license not in photos.TERMS:
                continue
            with self.subTest(subject=photo.name, license=photo.license):
                self.assertTrue(photos._available(photo))
                other = next(key for key in photos.TERMS if key != photo.license)
                for change in ({"license": other}, {"license": "CC BY 4.0"}, {"artist": "Unknown"},
                               {"source_url": photo.source_url + "?mirror=1"},
                               {"source_url": photo.source_url.replace(".com/", ".com.invalid/")},
                               {"source_url": photo.source_url.replace("//", "//test@")},
                               {"source_url": "https://commons.wikimedia.org/wiki/File:x.jpg"},
                               {"date_type": "upload"}, {"published_on": "2025-02-31"},
                               {"year": photo.year + 1}, {"taken_on": "2099-01-01"},
                               {"taken_on": "2024-01-01", "date_type": "published"}):
                    self.assertFalse(photos._available(replace(photo, **change)), change)

    def test_source_id_survives_changed_slug_or_tracking_link(self):
        for p in photos.CATALOGUE + photos.OTHER_VIEWS:
            if p.license not in photos.TERMS:
                continue
            key = photos.source_key(p.source_url)
            provider, image_id = key.split(":")
            prefix = "https://pexels.com/vi-vn/anh/" if provider == "pexels" else "https://unsplash.com/photos/"
            for url in (prefix + image_id, prefix + "different-view-" + image_id + "/?track=1"):
                with self.subTest(url=url):
                    self.assertEqual(photos.source_key(url, block=True), key)
                    self.index.return_value = ({"records": [{"source_url": url, "status": "REVOKED"}]}, b"")
                    self.assertFalse(photos._available(p))
                    self.index.return_value = ({"records": []}, b"")
                    self.assertTrue(photos._available(p))

    def test_a_rejected_alias_cannot_replace_another_landmark(self):
        p = photos.CATALOGUE[0]
        self.assertIsNone(photos._match("Ảnh từ Unsplash về Ngọ Môn"))
        self.assertIsNone(photos._match("Ảnh từ Pexels về Cầu Rồng phun lửa"))
        for change in ({"entity_id": "dst:other"}, {"admin_code": "00"}, {"name": "Cầu khác"},
                       {"locality": "Huế"}, {"asset_sha256": p.asset_sha256}):
            with patch.object(photos, "OTHER_VIEWS", (replace(photos.other_views(p)[0], **change),)):
                self.assertIsNone(photos._match("Ảnh khác về " + p.name))

    def test_https_default_port_hold_is_equivalent_for_all_reviewed_views(self):
        for p in photos.CATALOGUE + photos.OTHER_VIEWS:
            label = p.license.split()[0] if p.license in photos.TERMS else "Wikimedia Commons"
            q = f"Cho xem ảnh từ {label} về {p.name}"
            subject = {"entity_id": p.entity_id, "name": p.name}
            self.index.return_value = ({"records": []}, b"")
            answer = photos.reference_answer(q, subject)
            default_port = p.source_url.replace(".org/", ".org:443/").replace(".com/", ".com:443/")
            self.assertIsNone(photos.source_key(default_port))
            for reason in ({"status": "REVOKED"}, {"status": "QUARANTINED"}, {"publication_authorized": False}):
                with self.subTest(photo=p.asset_sha256, state=reason):
                    for url, block in ((default_port.replace(":443/", ":444/"), False), (default_port, True)):
                        self.index.return_value = ({"records": [dict(reason, media_id="qa", source_url=url)]}, b"")
                        result, images = photos.illustrate(q, answer)
                        self.assertEqual(bool(images), not block)
                        self.assertEqual(result["data_status"], "UNKNOWN" if block else "REFERENCE")
                        if block:
                            self.assertNotIn(p.caption, result["answer"])
