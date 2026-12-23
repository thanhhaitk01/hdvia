"""Regression from the 2026-12-23 live Hội An failure, using the approved claim shape."""
import os
import unittest
from unittest.mock import patch

from answer_recovery import reviewed_heritage_inscription

URL = "https://whc.unesco.org/en/list/948"
VALUE = "Phố cổ Hội An được UNESCO ghi danh vào Danh sách Di sản thế giới năm 1999."
ROW = {"knowledge_id": "whc:unesco-948:inscription", "revision": 2,
       "entity_id": "rec:a88e364283ff0feb5bd6", "entity": "Phố cổ Hội An",
       "heritage_subject": "Phố cổ Hội An", "topic_id": "topic:16/inscription",
       "domain": "HERITAGE_INSCRIPTION", "status": "VERIFIED",
       "publication_status": "APPROVED_FOR_PUBLICATION", "publication_authorized": True,
       "value": VALUE, "sources": [URL], "provenance": [
           {"url": URL, "source": "UNESCO World Heritage Centre",
            "locator": "Date of Inscription", "revision": 2, "status": "VERIFIED",
            "entity_id": "rec:a88e364283ff0feb5bd6", "topic_id": "topic:16/inscription"}]}
REC = {"purpose": "LOOKUP", "entities": [
    {"entity_id": "dst:hoi-an", "name": "Hội An", "is_geographic": True}]}
QUESTION = "Đô thị cổ Hội An được UNESCO ghi danh vào năm nào?"


class HeritageRecoveryTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0", HDVIA_ANSWER_RECOVERY="1")
        env.start()
        self.addCleanup(env.stop)

    def test_live_alias_uses_exact_approved_property_not_city_claim(self):
        answer = reviewed_heritage_inscription(QUESTION, REC, [ROW])
        self.assertEqual(answer["answer"], VALUE)
        self.assertEqual(answer["sources"], [URL])
        self.assertEqual(answer["knowledge_evidence"][0]["claim_revisions"],
                         [{"knowledge_id": "whc:unesco-948:inscription", "revision": 2}])
        self.assertEqual(answer["data_status"], "VERIFIED")

    def test_rejects_other_subjects_and_uncertain_evidence(self):
        for question in ("Hội An được UNESCO ghi danh vào năm nào?",
                         "Chùa Cầu được UNESCO ghi danh vào năm nào?",
                         QUESTION + " Giá vé hôm nay?"):
            self.assertIsNone(reviewed_heritage_inscription(question, REC, [ROW]))
        for rows in ([], [ROW, ROW], [{**ROW, "publication_authorized": False}],
                     [{**ROW, "entity_id": "dst:hoi-an"}],
                     [{**ROW, "provenance": []}], [{**ROW, "status": "REVOKED"}]):
            self.assertIsNone(reviewed_heritage_inscription(QUESTION, REC, rows))
        for rec in ({**REC, "ambiguities": [1]}, {**REC, "entities": [{"entity_id":"dst:hue"}]},
                    {**REC, "purpose": "COMPARE"}):
            self.assertIsNone(reviewed_heritage_inscription(QUESTION, rec, [ROW]))
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            self.assertIsNone(reviewed_heritage_inscription(QUESTION, REC, [ROW]))
