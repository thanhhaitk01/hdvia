"""Exact reviewed craft scope under equivalent supported question wording."""
import unittest
import unicodedata

from craft_evidence import select_craft_process

PLACE = {"entity_id": "rec:aaaaaaaaaaaaaaaaaaaa", "name": "Liên Mẫu",
         "province": "Tỉnh Liên Mẫu", "recognition_status": "NAME_REFERENCE",
         "entity_type": "DESTINATION", "is_geographic": True}
RECOGNITION = {"purpose": "LOOKUP", "entities": [PLACE]}
QUESTION = "Tại Liên Mẫu, thợ gốm Mộc Hư tạo dáng sản phẩm như thế nào?"
FACT = "Tại Liên Mẫu, thợ gốm Mộc Hư dùng khuôn gỗ để tạo dáng. Họ ép đất vào khuôn."
URL = "https://example.invalid/pottery-review"


def claim():
    return {"knowledge_id": "test:craft", "entity_id": PLACE["entity_id"],
            "entity": PLACE["name"], "domain": "CULTURE", "topic_id": "topic:25",
            "question": QUESTION, "value": FACT, "revision": 2, "status": "VERIFIED",
            "publication_status": "APPROVED_FOR_PUBLICATION", "publication_authorized": True,
            "sources": [URL], "provenance": [
                {"url": URL, "locator": "Mục thử", "source": "Nguồn minh họa",
                 "status": "VERIFIED", "revision": 2, "entity_id": PLACE["entity_id"],
                 "topic_id": "topic:25"}]}


class CraftParaphraseTest(unittest.TestCase):
    def test_supported_variants_preserve_exact_reviewed_evidence(self):
        for question in (
            QUESTION,
            "Ở Liên Mẫu, người làm gốm Mộc Hư tạo hình sản phẩm bằng cách nào?",
            "Tại Liên Mẫu, nghệ nhân gốm Mộc Hư tạo hình sản phẩm như thế nào?",
            unicodedata.normalize("NFD", "Ở Liên Mẫu, thợ gốm Mộc Hư tạo dáng sản phẩm bằng cách nào?"),
        ):
            with self.subTest(question=question):
                answer = select_craft_process(question, RECOGNITION, lambda: [claim()])
                self.assertIsNotNone(answer)
                self.assertEqual(answer["answer"], FACT)
                self.assertEqual(answer["sources"], [URL])
                self.assertEqual(answer["knowledge_evidence"][0]["claim_revisions"],
                                 [{"knowledge_id": "test:craft", "revision": 2}])

    def test_different_craft_or_extra_requirement_remains_unanswered(self):
        for question in (QUESTION.replace("Mộc Hư", "Mẫu Khác"),
                         QUESTION + " Giá bán bao nhiêu?",
                         QUESTION.replace("tạo dáng", "không tạo dáng"),
                         QUESTION.replace("Liên Mẫu", "Mẫu Khác")):
            with self.subTest(question=question):
                self.assertIsNone(select_craft_process(question, RECOGNITION, lambda: [claim()]))

    def test_competing_wording_is_not_a_tie_breaker(self):
        alternative = {**claim(), "knowledge_id": "test:other",
                       "question": "Ở Liên Mẫu, nghệ nhân gốm Mộc Hư tạo hình sản phẩm bằng cách nào?"}
        for row in (alternative, {**alternative, "status": "REVOKED"}):
            self.assertIsNone(select_craft_process(QUESTION, RECOGNITION,
                                                   lambda: [claim(), row]))

    def test_no_publication_authority_is_not_repaired_by_paraphrasing(self):
        question = "Ở Liên Mẫu, người làm gốm Mộc Hư tạo hình sản phẩm bằng cách nào?"
        for change in ({"publication_authorized": False}, {"revision": True},
                       {"status": "REVOKED"}, {"entity_id": "rec:other"},
                       {"topic_id": "topic:26"}, {"valid_to": "2026-01-01"}):
            self.assertIsNone(select_craft_process(question, RECOGNITION,
                                                   lambda: [{**claim(), **change}]))


if __name__ == "__main__":
    unittest.main()
