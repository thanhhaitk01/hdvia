"""A landmark photo is an illustration, not evidence of current conditions."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import answer_photos as photos


def unknown(p):
    return {"intent": "MEDIA", "data_status": "UNKNOWN", "answer": "Chưa đủ dữ liệu.",
            "places": [{"entity_id": p.entity_id, "name": p.name}], "knowledge_evidence": []}


class AnswerPhotos(unittest.TestCase):
    def setUp(self):
        self.p = photos.CATALOGUE[0]
        self.result = unknown(self.p)
        self.q = "Cho xem ảnh Cầu Rồng Đà Nẵng"

    def test_reviewed_renditions_and_credits(self):
        self.assertEqual(len({p.asset_sha256 for p in photos.CATALOGUE}), len(photos.CATALOGUE))
        for p in photos.CATALOGUE:
            with self.subTest(subject=p.name):
                r = unknown(p)
                original = json.dumps(r)
                out, images = photos.illustrate("Cho tôi xem hình ảnh " + p.name, r)
                self.assertEqual(len(images), 1)
                self.assertEqual(images[0]["entity_name"], p.name)
                self.assertIn(p.name, images[0]["caption"])
                self.assertEqual(images[0]["source_url"], p.source_url)
                if p.license in photos.TERMS:
                    expected = {"Pexels License": ("https://www.pexels.com/photo/", "https://www.pexels.com/license/"),
                                "Unsplash License": ("https://unsplash.com/photos/", "https://unsplash.com/license")}
                    root, terms = expected[p.license]
                    self.assertTrue(p.source_url.startswith(root))
                    self.assertEqual(images[0]["license_url"], terms)
                elif p.license == "CC0 1.0":
                    self.assertTrue(p.source_url.startswith("https://commons.wikimedia.org/wiki/File:"))
                    self.assertEqual(images[0]["license_url"], "https://creativecommons.org/publicdomain/zero/1.0/")
                else:
                    self.assertTrue(p.source_url.startswith("https://commons.wikimedia.org/wiki/File:"))
                    self.assertIn("creativecommons.org/licenses/", images[0]["license_url"])
                self.assertIn(str(p.year), out["answer"])
                self.assertEqual(out["data_status"], "REFERENCE")
                self.assertEqual(out["knowledge_evidence"], [])
                self.assertFalse(out["media_freshness_verified"])
                self.assertEqual(json.dumps(r), original)

    def test_ordinary_answer_requires_same_subject_and_topic(self):
        fact = {"status": "VERIFIED", "entity_id": self.p.entity_id, "subject": self.p.name,
                "claim_key": "overview", "fact": "Cầu Rồng bắc qua sông Hàn.",
                "source_urls": ["https://danang.gov.vn/"]}
        base = {**self.result, "intent": "DESTINATION", "data_status": "PARTIAL",
                "knowledge_evidence": [fact], "answer": fact["fact"]}
        q = "Giới thiệu về Cầu Rồng"
        out, images = photos.illustrate(q, base)
        self.assertIs(out, base)
        self.assertEqual(len(images), 1)
        for change in ({"entity_id": "dst:da-nang"}, {"subject": "Cầu Vàng"}, {"status": "REVOKED"},
                       {"source_urls": []}, {"claim_key": "topic:26"}):
            self.assertFalse(photos.illustrate(q, {**base, "knowledge_evidence": [{**fact, **change}]})[1])

    def test_parent_is_never_a_landmark_match_by_itself(self):
        r = {**self.result, "places": [{"entity_id": "dst:hue", "name": "Huế"}]}
        for q in ("Cho xem ảnh Huế", "Cho xem ảnh Ngọ Môn", "Giới thiệu về Ngọ Môn Huế",
                  "Cho xem ảnh Khuê Văn Các Hà Nội"):
            self.assertEqual(photos.illustrate(q, r), (r, []))
        out, images = photos.illustrate("Cho xem ảnh Ngọ Môn Huế", r)
        self.assertEqual(images[0]["entity_name"], "Ngọ Môn")
        self.assertEqual(out["subjects"][0]["entity_id"], "photo:ngo-mon-hue")
        self.assertEqual(out["places"], [])

    def test_no_negated_ambiguous_or_time_sensitive_lookup(self):
        for q in ("Đừng cho xem ảnh Cầu Rồng", "Ảnh Đà Nẵng", "Ảnh mới nhất Cầu Rồng",
                  "Ảnh Cầu Rồng hôm nay", "Ảnh Cầu Rồng phun lửa", "Ảnh Cầu Rồng và Chùa Cầu",
                  "Thời tiết Cầu Rồng", "Ảnh Cầu Rồng Hội An", "Ảnh Cầu Rồng năm 2010",
                  "Ảnh và video Cầu Rồng", "Ảnh Cầu Rồng có bị sai không?", "Cho xem ảnh cầu"):
            self.assertEqual(photos.illustrate(q, self.result), (self.result, []), q)
        for change in ({"subjects": [{"entity_id": "other", "name": self.p.name}]},
                       {"places": self.result["places"] * 2}, {"places": []}, {"pending_clarification": True},
                       {"data_status": "CONFLICT"}, {"intent": "SAFETY"}, {"media_evidence": [1]},
                       {"scope_resolution": {"state": "UNRESOLVED_IDENTITY"}}, {"knowledge_evidence": [{}]}):
            r = {**self.result, **change}
            self.assertEqual(photos.illustrate(self.q, r), (r, []))

    def test_missing_or_replaced_bytes_and_revocations_fail_closed(self):
        with TemporaryDirectory() as d:
            path = Path(d)
            with patch.object(photos, "PHOTO_DIR", path):
                self.assertEqual(photos.illustrate(self.q, self.result), (self.result, []))
                (path / (self.p.asset_sha256 + ".jpg")).write_bytes(b"\xff\xd8\xffother\xff\xd9")
                self.assertEqual(photos.illustrate(self.q, self.result), (self.result, []))
            with patch.object(photos.warehouse, "MEDIA_INDEX", path/"index.json") as idx:
                for content in ("", "{}", "invalid"):
                    idx.write_text(content)
                    self.assertFalse(photos.illustrate(self.q, self.result)[1])
                for hold in ({"status": "REVOKED"}, {"publication_authorized": False},
                             {"status": "QUARANTINED", "source_url": "", "asset_sha256": self.p.asset_sha256}):
                    row = {"media_id": "r1", "source_url": self.p.source_url.replace("_", "%20"), **hold}
                    idx.write_text(json.dumps({"records": [row]}))
                    self.assertEqual(photos.illustrate(self.q, self.result), (self.result, []))

    def test_chat_reply_and_static_asset_in_flask(self):
        import app as web
        with web.app.test_request_context("/"):
            def answer(data, **extra):
                return web._conversation_reply(self.q, data, None, "", False, **extra).get_json()
            r = answer(self.result)
            photo, = r["answer_illustrations"]
            self.assertEqual(photo["entity_id"], r["result"]["subjects"][0]["entity_id"])
            self.assertEqual(r["answer_basis"]["data_status"], "REFERENCE")
            with web.app.send_static_file(photo["url"].removeprefix("/static/")) as response:
                self.assertEqual(response.mimetype, "image/jpeg")
            self.assertFalse(answer(self.result, archived=True)["answer_illustrations"])
            self.assertFalse(answer(self.result, error="error")["answer_illustrations"])
            withheld = answer({**self.result, "knowledge_evidence": [{"status": "REVOKED"}]})
            self.assertFalse(withheld["answer_illustrations"])
            self.assertEqual(withheld["answer_basis"]["data_status"], "UNKNOWN")
