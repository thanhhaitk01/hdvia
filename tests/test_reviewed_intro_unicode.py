"""Reviewed introductions use canonical Vietnamese spelling without widening identity."""
import unicodedata
import unittest

from learning_recheck import introduction

ID = "rec:example-museum"
QUESTION = "Giới thiệu về Bảo tàng Mẫu ở địa phương Mẫu?"
FACT = "Thông tin minh họa đã duyệt cho bảo tàng."
URL = "https://example.invalid/museum"
RECOGNITION = {"purpose": "LOOKUP", "entities": [{"entity_id": ID}]}


def record():
    return {"knowledge_id": "test:intro", "entity_id": ID, "entity": "Bảo tàng Mẫu",
            "topic_id": "topic:18", "revision": 2, "status": "VERIFIED",
            "publication_authorized": True, "publication_status": "APPROVED_FOR_PUBLICATION",
            "question": QUESTION, "value": FACT, "origin_candidate_ids": [1],
            "sources": [URL], "provenance": [{"url": URL, "locator": "Mục kiểm tra",
                "source": "Nguồn giả lập", "status": "VERIFIED", "entity_id": ID,
                "topic_id": "topic:18", "revision": 2}]}


class ReviewedIntroUnicodeTest(unittest.TestCase):
    def test_canonical_forms_preserve_exact_evidence(self):
        for question in (QUESTION, unicodedata.normalize("NFD", QUESTION)):
            for stored in (QUESTION, unicodedata.normalize("NFD", QUESTION)):
                with self.subTest(question=question, stored=stored):
                    result = introduction(question, RECOGNITION, [{**record(), "question": stored}])
                    self.assertIsNotNone(result)
                    self.assertEqual(result["answer"], FACT)
                    self.assertEqual(result["sources"], [URL])
                    self.assertEqual(result["knowledge_evidence"][0]["claim_revisions"],
                                     [{"knowledge_id": "test:intro", "revision": 2}])

    def test_canonical_duplicate_does_not_pick_one_claim(self):
        duplicate = {**record(), "knowledge_id": "test:other", "question": unicodedata.normalize("NFD", QUESTION)}
        self.assertIsNone(introduction(QUESTION, RECOGNITION, [record(), duplicate]))

    def test_other_entity_or_unapproved_record_cannot_be_admitted(self):
        question = unicodedata.normalize("NFD", QUESTION)
        for change in ({"entity_id": "rec:other"}, {"publication_authorized": False},
                       {"status": "REVOKED"}, {"question": QUESTION.replace("Bảo tàng", "Làng nghề")}):
            with self.subTest(change=change):
                self.assertIsNone(introduction(question, RECOGNITION, [{**record(), **change}]))


if __name__ == "__main__":
    unittest.main()
