"""A nearest question is a suggestion only, including on adversarial wording."""
from unittest import TestCase
from unittest.mock import Mock
from test_reviewed_context import record, CITY
from test_reviewed_question_recovery import UNKNOWN
from reviewed_question_recovery import recover

ROW = record("Vì sao mái đình Hương Trà ở Huế có màu xanh?",
             "Ở Huế, đình Hương Trà có mái màu xanh vì dùng ngói xanh.",
             "Màu sắc đình Hương Trà")
Q = "Tại sao đình Hương Trà ở Huế lợp mái xanh nhỉ?"


class RelatedQuestionTests(TestCase):
    def probe(self, query=Q, rows=(ROW,), base=UNKNOWN, active=True, **changes):
        rec = {"purpose":"LOOKUP", "entities":[CITY],"unresolved_specific":["đình"], **changes}
        answer = Mock(side_effect=AssertionError("A suggestion cannot trigger another answer"))
        confirm = Mock(side_effect=AssertionError("A suggestion is not evidence consumption"))
        return recover(query, {**base,"answer":"Chưa đủ thông tin."}, rows, answer,
                       recognize=Mock(return_value=rec), active=active, confirm=confirm)

    def test_suggest_only_without_changing_status_or_citing_a_fact(self):
        got = self.probe()
        self.assertEqual(got["data_status"],"UNKNOWN")
        self.assertEqual(got["knowledge_evidence"],[])
        self.assertIn(ROW["question"], got["answer"])
        self.assertNotIn(ROW["value"], got["answer"])
        self.assertEqual(got["related_question"],ROW["question"])

    def test_abstain_on_changed_scope_location_or_purpose(self):
        for query in ("Đình Hương Trà ở Huế có mái xanh từ năm nào?",
                      "Vì sao đình Hương Trà ở Huế tăng giá vé?",
                      "Vì sao đình Hương Trà ở Huế có mái đỏ?",
                      "Vì sao mái đình Hương Trà ở Huế không có màu xanh?",
                      "Vì sao đình Hương Mai ở Huế lợp mái xanh?",
                      Q+" Giá vé?", "Tại sao đình Hương Trà ở Huế lợp mái xanh năm 2029?"):
            with self.subTest(query=query):
                self.assertIsNone(self.probe(query))
        self.assertIsNone(self.probe(entities=[{**CITY,"entity_id":"other"}]))
        self.assertIsNone(self.probe(ambiguities=["homonym"]))
        self.assertIsNone(self.probe(purpose="COMPARE"))
        self.assertIsNone(self.probe(active=False))
        self.assertIsNone(self.probe(base={**UNKNOWN,"scope_incomplete":True}))

    def test_held_duplicate_stale_or_unsafe_record(self):
        for changes in ({"status":"REVOKED"},{"scope":""},{"publication_authorized":False},
                        {"revision":99},{"question":ROW["question"]+" https://example.net"},
                        {"origin_candidate_ids":[]},{"fixture_only":True}):
            self.assertIsNone(self.probe(rows=[{**ROW,**changes}]))
        self.assertIsNone(self.probe(rows=[ROW,{**ROW,"status":"REVOKED"}]))
        self.assertIsNone(self.probe(rows=[ROW]*1025))

    def test_name_meaning_and_material_are_distinct_even_when_asking_what(self):
        row = record("Hoa văn trên mái đình Hương Trà ở Huế tên là gì?",
                     "Ở Huế, hoa văn trên mái đình Hương Trà có tên là lá đề.",
                     "Hoa văn mái đình Hương Trà")
        match = self.probe("Ở Huế hoa văn trên mái đình Hương Trà gọi là gì nhỉ?", rows=[row])
        self.assertEqual(match["related_question"], row["question"])
        for detail in ("mang ý nghĩa gì", "làm bằng chất liệu gì", "gọi là gì và tượng trưng cho gì"):
            with self.subTest(detail=detail):
                self.assertIsNone(self.probe("Hoa văn trên mái đình Hương Trà ở Huế " + detail + "?", rows=[row]))
