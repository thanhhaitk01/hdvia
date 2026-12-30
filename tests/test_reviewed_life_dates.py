"""Synthetic evidence only. A full life span belongs to one reviewed person."""
import unittest
from unicodedata import normalize

from answer_requirements import apply_detail_gaps, requested_details, unsupported_details


QUESTION = "Trần Minh Anh sinh và mất khi nào?"
FACT = "Trần Minh Anh sinh ngày 29/2/1904 và mất ngày 10/12/1980."


def evidence(fact=FACT, **changes):
    return {
        "entity_id": "person:tran-minh-anh", "subject": "Trần Minh Anh",
        "claim_key": "topic:15", "status": "VERIFIED", "fact": fact,
        "source_urls": ["https://example.org/biography"],
        "claim_ids": ["qa:person"],
        "claim_revisions": [{"knowledge_id": "qa:person", "revision": 1}],
        **changes,
    }


class LifeDatesTest(unittest.TestCase):
    def gaps(self, *rows, question=QUESTION):
        return unsupported_details(requested_details(question), rows)

    def test_calendar_pair_and_sourced_biography(self):
        for fact in (
            FACT,
            normalize("NFD", FACT),
            "Vua Trần Minh Anh, người sáng lập triều Trần, sinh ngày 29/2/1904 "
            "và mất ngày 10/12/1980. Ông được an táng tại Lăng X ở Huế. "
            "(phạm vi: Ngày dương lịch và nơi an táng).",
            "Theo tin báo tang của địa phương, Mẹ Việt Nam anh hùng Trần Minh Anh "
            "sinh năm 1904, mất ngày 10/12/1980. Mẹ được an táng tại Nghĩa trang huyện X. "
            "(phạm vi: Tên nghĩa trang theo thời điểm an táng năm 1980).",
        ):
            for question in (QUESTION, "Tran Minh Anh sinh va mat nam nao?"):
                with self.subTest(fact=fact, question=question):
                    self.assertEqual(self.gaps(evidence(fact), question=question), [])

    def test_reject_impossible_ambiguous_or_unrelated_dates(self):
        for fact in (
            FACT.replace("1904", "1900"), FACT.replace("10/12", "31/11"),
            FACT.replace("1904", "1984"), FACT.replace("1980", "2999"),
            FACT.replace("10/12/1980", "29/2/1904"), FACT.replace("sinh", "có thể sinh"),
            FACT.replace("và mất", "và Lê Minh mất"), FACT.replace("Anh", "Ánh"),
            FACT.replace("Anh", "Anh Hai"), FACT.replace("1904", "1904 hoặc năm 1905"),
            FACT + " Nguồn khác nêu năm 1981.", FACT + " (phạm vi: năm mất 1981).",
            FACT.replace("và mất", "không mất"), FACT.replace("ngày 10/12/1980", "hôm qua"),
        ):
            with self.subTest(fact=fact):
                self.assertTrue(self.gaps(evidence(fact)))
        self.assertTrue(self.gaps(evidence(), question="Lê Minh Anh sinh và mất khi nào?"))
        self.assertTrue(self.gaps(evidence(), question="Trần Minh Anh sinh và mất khi nào ở đâu?"))
        self.assertTrue(self.gaps(evidence(), evidence(FACT.replace("10/12", "9/12"))))

    def test_unverified_identity_and_lineage_fail_closed(self):
        for change in (
            {"claim_key": "topic:12"}, {"entity_id": "person:other"}, {"entity_id": "dst:tran-minh-anh"},
            {"status": "PARTIAL"}, {"source_urls": []}, {"source_urls": ["invalid"]},
            {"claim_revisions": [{"knowledge_id": "qa:person", "revision": True}]},
            {"claim_ids": ["qa:another"]}, {"event_year": 2000}, {"publication_authorized": False},
            {"publication_status": "WITHDRAWN"},
        ):
            with self.subTest(change=change):
                self.assertTrue(self.gaps(evidence(**change)))

    def test_no_upgrade_of_partial_response_or_other_existing_gaps(self):
        result = {"ok": True, "data_status": "PARTIAL", "answer": FACT,
                  "knowledge_evidence": [evidence()], "answer_scope_gaps": ["quê quán"]}
        self.assertIs(apply_detail_gaps(result, requested_details(QUESTION)), result)
        self.assertEqual(result["data_status"], "PARTIAL")
        self.assertEqual(result["answer_scope_gaps"], ["quê quán"])

    def test_other_person_is_not_the_source_of_either_date(self):
        other = evidence(FACT.replace("Trần Minh Anh", "Nguyễn Bảo An"),
                         subject="Nguyễn Bảo An", entity_id="person:nguyen-bao-an")
        self.assertEqual(self.gaps(evidence(), other), [])
        self.assertTrue(self.gaps(other))

    def test_explicit_accented_homonym_is_not_the_same_subject(self):
        result = {"ok": True, "data_status": "VERIFIED", "answer": FACT,
                  "knowledge_evidence": [evidence()]}
        question = QUESTION.replace("Anh", "Ánh")
        self.assertEqual(apply_detail_gaps({**result, "query":question},
                                           requested_details(question))["data_status"], "PARTIAL")


class ScopedDecisionTests(unittest.TestCase):
    def test_full_site_title_with_only_its_confirmed_province(self):
        from unittest.mock import patch
        from answer_requirements import _domestic_decision_year
        # Deliberately fictional example, never published.
        title = "Núi Chân Mây"
        where = "Tỉnh Hòa Minh"
        request = "nui chan may duoc xep hang di tich quoc gia dac biet vao nam nao"
        row = evidence("Ngày 24/12/2018, Thủ tướng Chính phủ xếp hạng Danh lam thắng cảnh Núi Chân Mây "
                       "ở Hòa Minh là di tích quốc gia đặc biệt theo Quyết định 100/QĐ-TTg.",
                       subject=title, entity_id="qa:site", claim_key="topic:16", event_year=2018)
        site = dict(name=title, entity_id="qa:site", is_geographic=True, province=where)
        with patch("knowledge_recognition.recognize", return_value={"entities":[site]}) as recognize:
            self.assertEqual(_domestic_decision_year(row, request), 2018)
            for bad in (dict(event_year=2017),dict(entity_id="other"),
                        dict(fact=row["fact"].replace("Hòa Minh","Hòa Sơn")),
                        dict(fact=row["fact"].replace("Chân Mây","Chân Mây và Hồ Mây"))):
                self.assertFalse(_domestic_decision_year({**row,**bad}, request))
            recognize.return_value={"entities":[site],"ambiguities":["other"]}
            self.assertFalse(_domestic_decision_year(row, request))

class MissingYearTests(unittest.TestCase):
    def test_a_birthplace_does_not_answer_a_question_about_the_year_of_a_move(self):
        question = "Trần Minh Anh rời quê hương lần đầu vào năm nào?"
        fact = "Trần Minh Anh quê ở miền Trung."
        result = dict(ok=True, query=question, data_status="VERIFIED", answer=fact,
                      knowledge_evidence=[evidence(fact)])
        rejected = apply_detail_gaps(result, requested_details(question))
        self.assertEqual(rejected["data_status"], "PARTIAL")
        self.assertTrue(rejected["scope_incomplete"])
        self.assertEqual(rejected["answer_scope_gaps"], ["năm diễn ra sự kiện"])
        self.assertIn(fact, rejected["answer"])
        self.assertEqual(result["data_status"], "VERIFIED")
        for query in ("Quê Trần Minh Anh ở đâu?", "Năm nào Trần Minh Anh cũng về quê phải không?"):
            other = {**result, "query":query}
            self.assertIs(apply_detail_gaps(other, requested_details(query)),other)

    def test_unsupported_year_stays_missing_with_an_unrelated_year_in_the_scope(self):
        question = "Trần Minh Anh rời quê hương lần đầu vào năm nào?"
        fact = "Trần Minh Anh sinh tại Huế. (phạm vi: báo cáo 1980)."
        result = dict(ok=True, query=question, data_status="VERIFIED", answer=fact,
                      knowledge_evidence=[evidence(fact)])
        self.assertEqual(apply_detail_gaps(result, requested_details(question))["data_status"],"PARTIAL")
