"""Reviewed local examples must retain their independent requested scopes."""
import os
import unittest
import unicodedata
from unittest.mock import patch

from answer_recovery import local_people_topics, reviewed_local_example
from knowledge_recognition import normalize

PERSON, COMMUNITY = "topic:15", "topic:17"
TOPICS = (PERSON, COMMUNITY)
ENTITY = {"entity_id": "qa:locality", "name": "Địa phương mẫu"}


def claim(topic, i, value=None):
    person = topic == PERSON
    subject = ("Nhân vật mẫu " if person else "Cộng đồng mẫu ") + str(i)
    return {
        "knowledge_id": f"qa:{topic}:{i}", "revision": 1,
        "entity_id": ENTITY["entity_id"], "entity": ENTITY["name"],
        "topic_id": topic, "domain": "HISTORY" if person else "PEOPLE",
        "claim_slot": ("person:" if person else "community:") + str(i),
        "claim_subject": subject, "value": value or f"{subject} là dữ liệu kiểm thử giả lập.",
        "status": "VERIFIED", "publication_authorized": True,
        "publication_status": "APPROVED_FOR_PUBLICATION",
        "sources": ["https://example.org/qa"],
        "provenance": [{"url": "https://example.org/qa", "source": "QA", "locator": "fixture"}],
    }


class LocalPeopleScopeTests(unittest.TestCase):
    def run_selection(self, rows, topics=TOPICS, question="Những nhân vật và cộng đồng quan trọng nào?"):
        # This is a local test of the enabled read path, not a production STOP change.
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0", "HDVIA_ANSWER_RECOVERY": "1"}):
            return reviewed_local_example(ENTITY, topics, lambda: rows, question=question)

    def test_coordinated_question_variants(self):
        for sentence in (
            "Những nhân vật hoặc cộng đồng quan trọng nào gắn với Huế?",
            "Những nhân vật và cộng đồng quan trọng nào gắn với Huế?",
            "Cộng đồng hay nhân vật quan trọng nào gắn với Huế?",
            "Nhân vật và các cộng đồng quan trọng nào gắn với Huế?",
        ):
            for q in (sentence, normalize(sentence, fold=True), unicodedata.normalize("NFD", sentence)):
                with self.subTest(q=q):
                    self.assertEqual(local_people_topics(q), TOPICS)

    def test_quantified_conjunction_reserves_and_limits_each_topic(self):
        source = [claim(topic, i) for topic in TOPICS for i in range(1, 7)]
        cases = (
            ("Hãy nêu một nhân vật và một cộng đồng cụ thể ở Địa phương mẫu.", {PERSON: 1, COMMUNITY: 1}),
            ("Hãy nêu một cộng đồng cụ thể và một nhân vật ở Địa phương mẫu.", {PERSON: 1, COMMUNITY: 1}),
            ("Một nhân vật và các cộng đồng tiêu biểu ở Địa phương mẫu", {PERSON: 1, COMMUNITY: 4}),
            ("Kể tên một nhân vật và các cộng đồng tiêu biểu ở Địa phương mẫu", {PERSON: 1, COMMUNITY: 4}),
            ("Một nhân vật và một cộng đồng ở Địa phương mẫu", {PERSON: 1, COMMUNITY: 1}),
            ("Một nhân vật và cộng đồng nào ở Địa phương mẫu?", {PERSON: 1, COMMUNITY: 4}),
        )
        for sentence, counts in cases:
            for q in (sentence, normalize(sentence, fold=True), unicodedata.normalize("NFD", sentence)):
                with self.subTest(q=q):
                    topics = local_people_topics(q)
                    self.assertEqual(topics, TOPICS)
                    result = self.run_selection(source, topics, q)
                    self.assertEqual(result["data_status"], "VERIFIED")
                    self.assertEqual({t: sum(e["claim_key"] == t for e in result["knowledge_evidence"])
                                      for t in TOPICS}, counts)
                    for t in TOPICS:
                        incomplete = self.run_selection([r for r in source if r["topic_id"] == t], topics, q)
                        self.assertEqual(incomplete["data_status"], "PARTIAL")
                        self.assertEqual({e["claim_key"] for e in incomplete["knowledge_evidence"]}, {t})

    def test_quantified_or_selects_one_example_and_no_false_gap(self):
        for sentence in ("Một nhân vật hoặc một cộng đồng ở Địa phương mẫu",
                         "Hãy nêu một cộng đồng cụ thể hay một nhân vật ở Địa phương mẫu"):
            for q in (sentence, normalize(sentence, fold=True)):
                topics = local_people_topics(q)
                self.assertEqual(topics, TOPICS)
                for available in ((PERSON,), (COMMUNITY,), TOPICS):
                    result = self.run_selection([claim(t, i) for t in available for i in range(1, 7)], topics, q)
                    self.assertEqual(result["data_status"], "VERIFIED")
                    self.assertEqual(len(result["knowledge_evidence"]), 1)
                    self.assertFalse(result.get("answer_scope_gaps"))

    def test_related_to_alias_is_an_explicit_alternative(self):
        q = "Nhân vật hoặc cộng đồng nào liên quan đến Địa phương mẫu?"
        self.assertEqual(local_people_topics(q), TOPICS)
        result = self.run_selection([claim(COMMUNITY, 1)], TOPICS, q)
        self.assertEqual(result["data_status"], "VERIFIED")

    def test_one_scope_missing_is_partial_in_both_directions(self):
        for available, missing in ((PERSON, COMMUNITY), (COMMUNITY, PERSON)):
            with self.subTest(available=available):
                result = self.run_selection([claim(available, 1)])
                self.assertEqual(result["data_status"], "PARTIAL")
                self.assertEqual({e["claim_key"] for e in result["knowledge_evidence"]}, {available})
                self.assertTrue(result["answer_scope_gaps"])
                self.assertIn("cộng đồng" if missing == COMMUNITY else "nhân vật", " ".join(result["answer_scope_gaps"]))

    def test_explicit_alternative_is_satisfied_by_either_verified_topic(self):
        for topic in TOPICS:
            for query in ("Những nhân vật hoặc cộng đồng quan trọng nào?",
                          "cong dong hay nhan vat quan trong nao gan voi dia phuong mau"):
                result = self.run_selection([claim(topic, 1)], question=query)
                self.assertEqual(result["data_status"], "VERIFIED")
                self.assertFalse(result.get("answer_scope_gaps"))
                self.assertEqual({e["claim_key"] for e in result["knowledge_evidence"]}, {topic})

    def test_bounded_display_does_not_starve_second_scope(self):
        rows = [claim(PERSON, i) for i in range(1, 8)] + [claim(COMMUNITY, 1)]
        result = self.run_selection(rows)
        self.assertEqual(result["data_status"], "VERIFIED")
        self.assertEqual({e["claim_key"] for e in result["knowledge_evidence"]}, set(TOPICS))
        self.assertLessEqual(len(result["answer"].splitlines()), 5)
        self.assertIn("Cộng đồng mẫu 1", result["answer"])
        for evidence in result["knowledge_evidence"]:
            self.assertIn(evidence["fact"], result["answer"])

    def test_single_scope_and_no_scope(self):
        self.assertEqual(self.run_selection([claim(PERSON, 1)], (PERSON,))["data_status"], "VERIFIED")
        self.assertIsNone(self.run_selection([claim(PERSON, 1)], (COMMUNITY,)))
        self.assertEqual(local_people_topics("Nhân vật lịch sử nào ở Huế?"), (PERSON,))
        self.assertEqual(local_people_topics("Nhân vật lịch sử nào hoặc sự kiện ở Huế?"), ())
        self.assertEqual(local_people_topics("Du lịch cộng đồng ở Huế"), ())

    def test_withdrawn_conflicted_or_wrong_entity_does_not_fill_gap(self):
        a = claim(COMMUNITY, 1)
        b = {**a, "knowledge_id": "qa:conflict", "value": "Cộng đồng mẫu 1 là nội dung mô phỏng khác."}
        wrong = {**claim(COMMUNITY, 2), "entity_id": "qa:another"}
        withdrawn = {**claim(COMMUNITY, 3), "status": "REVOKED"}
        result = self.run_selection([claim(PERSON, 1), a, b, wrong, withdrawn])
        self.assertEqual(result["data_status"], "PARTIAL")
        self.assertEqual({e["claim_key"] for e in result["knowledge_evidence"]}, {PERSON})

    def test_composed_quantifiers_modifiers_and_repeated_verbs(self):
        rows = [claim(t, i) for t in TOPICS for i in range(1, 7)]
        for sentence in (
            "Hãy nêu hai nhân vật lịch sử và một cộng đồng cụ thể ở Địa phương mẫu.",
            "Nêu 2 nhân vật cùng một cộng đồng cụ thể ở Địa phương mẫu.",
            "Kể tên một cộng đồng cụ thể và nêu hai nhân vật ở Địa phương mẫu.",
            "Hãy nêu hai nhân vật và một cộng đồng ở Địa phương mẫu.",
        ):
            for q in (sentence, normalize(sentence, fold=True), unicodedata.normalize("NFD", sentence)):
                with self.subTest(q=q):
                    self.assertEqual(local_people_topics(q), TOPICS)
                    result = self.run_selection(rows, question=q)
                    self.assertEqual(result["data_status"], "VERIFIED")
                    self.assertEqual(sum(e["claim_key"] == PERSON for e in result["knowledge_evidence"]), 2)
                    self.assertEqual(sum(e["claim_key"] == COMMUNITY for e in result["knowledge_evidence"]), 1)
                    partial = self.run_selection([claim(PERSON, 1), claim(COMMUNITY, 1)], question=q)
                    self.assertEqual(partial["data_status"], "PARTIAL")
                    self.assertIn("nhân vật", " ".join(partial["answer_scope_gaps"]))

    def test_alternative_with_politeness_or_leading_locality(self):
        rows = [claim(t, i) for t in TOPICS for i in range(1, 4)]
        for q in ("Ở Địa phương mẫu, hãy nêu một nhân vật hoặc một cộng đồng cụ thể.",
                  "Vui lòng nêu một nhân vật hoặc một cộng đồng cụ thể ở Địa phương mẫu."):
            for available in ((PERSON,), (COMMUNITY,), TOPICS):
                with self.subTest(q=q, available=available):
                    result = self.run_selection([r for r in rows if r["topic_id"] in available], question=q)
                    self.assertEqual(result["data_status"], "VERIFIED")
                    self.assertEqual(len(result["knowledge_evidence"]), 1)

    def test_alternative_does_not_waive_unmet_quantity_or_extra_clause(self):
        q = "Nêu hai nhân vật hoặc hai cộng đồng ở Địa phương mẫu."
        for rows in ([claim(PERSON, 1), claim(COMMUNITY, 1)],
                     [claim(PERSON, 1), claim(PERSON, 2)]):
            result = self.run_selection(rows, question=q)
            self.assertEqual(result["data_status"], "PARTIAL" if len({r["topic_id"] for r in rows}) == 2 else "VERIFIED")
        q = "Nêu một nhân vật hoặc một cộng đồng ở Địa phương mẫu và nêu sự kiện."
        result = self.run_selection([claim(PERSON, 1)], question=q)
        self.assertEqual(result["data_status"], "PARTIAL")

    def test_duplicate_subject_does_not_count_as_two(self):
        q = "Nêu hai nhân vật và một cộng đồng ở Địa phương mẫu."
        first = claim(PERSON, 1)
        duplicate = {**first, "knowledge_id": "qa:duplicate", "claim_slot": "person:duplicate"}
        result = self.run_selection([first, duplicate, claim(COMMUNITY, 1)], question=q)
        self.assertEqual(result["data_status"], "PARTIAL")
        self.assertEqual(sum(e["claim_key"] == PERSON for e in result["knowledge_evidence"]), 1)

    def test_stopped_path_does_not_read_without_frozen_scope(self):
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1", "HDVIA_ANSWER_RECOVERY": "1"}):
            self.assertIsNone(reviewed_local_example(ENTITY, TOPICS, lambda: self.fail("unexpected read")))
