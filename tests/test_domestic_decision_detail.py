"""End-of-answer checks for a fictional already selected decision."""
import unittest

from answer_requirements import requested_details, unsupported_details, apply_detail_gaps

SITE = "Cầu Mẫu"
QUERY = f"{SITE} được xếp hạng di tích quốc gia đặc biệt vào năm nào?"
VALUE = (f"Ngày 29/02/2024, Thủ tướng Chính phủ xếp hạng {SITE} "
         "là di tích quốc gia đặc biệt theo Quyết định 123/QĐ-TTg.")
FIELD = "năm xếp hạng di tích quốc gia"


def evidence(**change):
    return dict({
        "subject": SITE, "entity_id": "mock:site", "claim_key": "topic:16",
        "status": "VERIFIED", "fact": VALUE, "event_year": 2024,
        "source_urls": ["https://example.invalid/decision"],
        "claim_revisions": [{"knowledge_id": "mock:decision", "revision": 1}],
    }, **change)


class DomesticDecisionDetails(unittest.TestCase):
    def gaps(self, *rows, question=QUERY):
        return unsupported_details(requested_details(question), rows)

    def test_canonical_and_scope_suffix(self):
        for fact in (VALUE, VALUE + " (phạm vi: xếp hạng di tích quốc gia đặc biệt tại Việt Nam)."):
            with self.subTest(fact=fact):
                row = evidence(fact=fact)
                self.assertEqual(self.gaps(row), [])
                result = {"ok": True, "answer": fact, "data_status": "VERIFIED", "knowledge_evidence": [row]}
                self.assertEqual(apply_detail_gaps(result, requested_details(QUERY)), result)

    def test_invalid_evidence(self):
        for change in (
            {"subject": "Cầu khác"}, {"claim_key": "topic:27"},
            {"event_year": 2023}, {"event_year": "2024"}, {"event_year": None},
            {"source_urls": []}, {"claim_revisions": []}, {"status": "REVOKED"},
            {"fact": VALUE.replace("29/02/2024", "30/02/2024")},
            {"fact": VALUE.replace("2024", "2996"), "event_year": 2996},
            {"fact": VALUE.replace("xếp hạng", "chưa xếp hạng")},
            {"fact": VALUE.replace(SITE, "Cầu khác")},
            {"fact": VALUE.replace("Thủ tướng Chính phủ", "Cơ quan khác")},
            {"fact": VALUE.replace("QĐ-TTg", "QĐ-UBND")},
            {"fact": VALUE + " Đã thu hồi."},
            {"fact": f"{SITE} xây dựng năm 2024."},
            {"fact": f"Tài liệu về {SITE} phát hành năm 2024."},
        ):
            with self.subTest(change=change):
                self.assertIn(FIELD, self.gaps(evidence(**change)))

    def test_conflicting_years(self):
        second = evidence(fact=VALUE.replace("29/02/2024", "28/02/2023"), event_year=2023)
        self.assertIn(FIELD, self.gaps(evidence(), second))
        self.assertIn(FIELD, self.gaps(second, evidence()))

    def test_not_applied_to_compound_or_other_subject(self):
        for question in (QUERY.replace(SITE, "Cầu khác"),
                         QUERY.replace("?", " và được xây dựng khi nào?")):
            with self.subTest(question=question):
                self.assertIn(FIELD, self.gaps(evidence(), question=question))


if __name__ == "__main__":
    unittest.main()
