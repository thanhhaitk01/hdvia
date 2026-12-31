"""Two explicit site events. Synthetic examples only."""
from unittest import TestCase
from unittest.mock import Mock
from unicodedata import normalize as unicode_normalize

from answer_requirements import apply_detail_gaps, requested_details
from knowledge_recognition import recognize
from temporal_reasoning import temporal_plan, synthesize_temporal
from test_site_event_detail import example_row


class MilestoneQuestions(TestCase):
    query = "Bảo tàng Mẫu ở Huế được khởi công và khánh thành vào những năm nào?"
    plain = "Bao tang Mau o Hue duoc khoi cong va khanh thanh vao nhung nam nao?"
    fact = "Bảo tàng Mẫu ở Huế khởi công xây dựng năm 1901 và khánh thành năm 1905."

    def setUp(self):
        self.row = example_row(("Vì sao lịch sử Bảo tàng Mẫu Huế có cả mốc 1901 lẫn 1905?",
                                self.fact, "topic:12", "HISTORY", "dst:hue", "Huế"))

    def ask(self, query, rows=None, confirm=True):
        self.confirm = Mock(return_value=confirm)
        plan = temporal_plan(query, recognize)
        return plan and synthesize_temporal(plan, rows or [self.row], self.confirm)

    def test_neutral_wording_returns_the_same_literal_pair(self):
        for q in (self.query, self.plain, self.query.replace("được ", ""),
                  self.plain.replace("vao nhung ", ""), self.query.replace("vào những ", "những "),
                  unicode_normalize("NFD", self.query), self.plain.upper()):
            with self.subTest(q=q):
                r = self.ask(q)
                self.assertIsNotNone(r)
                self.assertEqual(r["answer"], self.fact)
                self.assertEqual(r["temporal_reasoning"]["events"],
                                 [{"role":"START","year":1901},{"role":"OPEN","year":1905}])
                self.assertEqual(r["knowledge_evidence"][0]["fact"], self.fact)
                self.confirm.assert_called_once()
                # The independent application check remains conservative on
                # the longer construction phrase, even after recovering dates.
                checked = apply_detail_gaps({**r,"ok":True,"query":q}, requested_details(q))
                self.assertEqual(checked["data_status"], "PARTIAL")
                self.assertIn("thời điểm khởi công", checked["answer_scope_gaps"])

    def test_no_plain_collision_or_event_mix(self):
        for word in ("Màu", "Máu"):
            other = {**self.row, "knowledge_id":"mock:another", "publication_authorized":False,
                     "question":self.row["question"].replace("Mẫu",word),
                     "value":self.fact.replace("Mẫu", word)}
            for rows in ([other,self.row],[self.row,other]):
                self.assertIsNone(self.ask(self.plain, rows))
                self.confirm.assert_not_called()
        for q in (self.query, self.plain):
            self.assertIsNone(self.ask(q, confirm=False))
            self.confirm.assert_called_once()
            for delta in ({"value":self.fact.replace("1905","1890")}, {"conflict_count":1},
                          {"value":self.fact.replace("khánh thành", "chưa khánh thành")},
                          {"revision":2}, {"curator_approved_for_publication":False}):
                self.assertIsNone(self.ask(q, [{**self.row, **delta}]))

    def test_each_explicit_short_verb_keeps_its_own_year(self):
        row = {**self.row, "value":self.fact.replace(" xây dựng", "")}
        for q in (self.query, self.plain):
            r = self.ask(q, [row])
            checked = apply_detail_gaps({**r,"ok":True,"query":q}, requested_details(q))
            self.assertEqual(checked["data_status"], "VERIFIED")
            self.assertEqual(checked["answer"], row["value"])
            conflict = {**row, "knowledge_id":"mock:conflict",
                        "value":row["value"].replace("1905","1906")}
            self.assertIsNone(self.ask(q, [row,conflict]))
        self.assertIsNone(self.ask(self.plain, [row]*257))
        self.confirm.assert_not_called()

    def test_no_other_questions_and_no_automatic_completion(self):
        for q in (self.query.replace("Mẫu","Màu"),self.query.replace("khánh thành","hoàn thành"),
                  self.plain.replace("duoc","chua"), self.query+" Còn giá vé?",
                  self.query.replace("ở Huế","ở Huế và tại Hội An"),
                  self.plain.replace("khoi cong", "mo rong"), self.plain.replace("Mau","Mẫu")):
            self.assertIsNone(self.ask(q))
        row = {**self.row,"value":"Bảo tàng Mẫu ở Huế khởi công năm 1901."}
        result = self.ask(self.plain,[row])
        self.assertEqual(result["data_status"], "PARTIAL")
        self.assertEqual(result["answer_scope_gaps"], ["năm khánh thành"])
