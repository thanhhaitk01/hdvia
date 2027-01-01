"""Keep both event roles and the independent application check on longer questions."""
import unittest
from unicodedata import normalize
from unittest.mock import Mock

from answer_requirements import apply_detail_gaps, requested_details
from knowledge_recognition import recognize
from temporal_reasoning import synthesize_temporal, temporal_plan
from test_site_event_detail import example_row


class MilestoneYearPhrasing(unittest.TestCase):
    site = "Nhà hát Mẫu ở Huế"
    plain_site = "Nha hat Mau o Hue"
    question = site + " được khởi công xây dựng năm nào và khánh thành vào năm nào?"
    plain = plain_site + " duoc khoi cong xay dung nam nao va khanh thanh vao nam nao?"
    fact = site + " khởi công xây dựng năm 1902 và khánh thành năm 1909."

    def setUp(self):
        self.row = example_row((self.site + " có lịch sử như thế nào?", self.fact,
                                "topic:12", "HISTORY", "dst:hue", "Huế"))

    def ask(self, query, rows=None):
        self.confirm = Mock(return_value=True)
        plan = temporal_plan(query, recognize)
        return plan and synthesize_temporal(plan, [self.row] if rows is None else rows, self.confirm)

    def test_two_dates_one_title(self):
        for q in (self.question, normalize("NFD", self.question), self.plain.upper(),
                  self.question.replace(" xây dựng", ""), self.plain.replace(" xay dung", ""),
                  self.question.replace(" năm nào và", " và"), self.plain.replace(" nam nao va", " va"),
                  self.question.replace("xây dựng năm", "xây dựng vào năm")):
            with self.subTest(query=q):
                result = self.ask(q)
                self.assertIsNotNone(result)
                self.confirm.assert_called_once()
                self.assertEqual(result["answer"], self.fact)
                self.assertEqual(result["temporal_reasoning"]["events"],
                                 [{"role": "START", "year": 1902}, {"role": "OPEN", "year": 1909}])
                self.assertEqual(result["knowledge_evidence"][0]["fact"], self.fact)
                fields = requested_details(q)
                self.assertEqual(set(fields), {"start_date", "opening_date"})
                checked = apply_detail_gaps({**result, "ok": True, "query": q}, fields)
                self.assertEqual(checked["data_status"], "PARTIAL")
                self.assertIn("thời điểm khởi công", checked["answer_scope_gaps"])

    def test_unambiguous_short_assertion_keeps_the_independent_check(self):
        row = dict(self.row, value=self.fact.replace(" xây dựng", ""))
        for query in (self.question, self.plain):
            result = self.ask(query, [row])
            checked = apply_detail_gaps({**result, "ok": True, "query": query}, requested_details(query))
            self.assertEqual(checked["data_status"], "VERIFIED")
            self.assertEqual(checked["answer"], row["value"])

    def test_no_inferred_dates(self):
        for q in (self.question, self.plain):
            with self.subTest(query=q):
                row = dict(self.row, value=self.site + " khánh thành năm 1909.")
                result = self.ask(q, [row])
                self.assertEqual(result["data_status"], "PARTIAL")
                self.assertEqual(result["answer_scope_gaps"], ["năm khởi công"])
                for delta in ({"conflict_count": 1}, {"publication_authorized": False},
                              {"value": self.fact.replace("1909", "1901")},
                              {"value": self.fact.replace("khởi công", "dự kiến khởi công")},
                              {"revision": 2}):
                    self.assertIsNone(self.ask(q, [dict(self.row, **delta)]))

    def test_no_broader_or_opposite_request(self):
        for q in (self.question.replace("khởi công ", ""), self.question.replace("khánh thành", "hoàn thành"),
                  self.question.replace("khởi công", "dự kiến khởi công"), self.question + " Còn vé?",
                  self.question.replace("năm nào và", "năm nào nhưng không hỏi"),
                  self.question.replace("năm nào và", "tháng nào và"),
                  self.plain.replace("khanh thanh", "mo cua"), self.plain.replace("khoi cong", "khong khoi cong"),
                  self.plain.replace("nam nao va", "nam nao va nha hat khac"),
                  self.plain.replace("nam nao va", "nam nao hoac")):
            with self.subTest(query=q):
                self.assertIsNone(self.ask(q))
                self.confirm.assert_not_called()

    def test_modifiers_do_not_become_part_of_the_site(self):
        for stem in ("chưa", "có thể", "sẽ", "dự kiến", "không", "khởi công"):
            q = self.question.replace("được khởi công", stem + " khởi công")
            self.assertIsNone(temporal_plan(q, recognize))
        self.assertIsNone(self.ask(self.question, []))
        self.confirm.assert_not_called()

    def test_plain_collision_blocks_both_orders(self):
        other = dict(self.row, knowledge_id="mock:held", publication_authorized=False,
                     question=self.row["question"].replace("Mẫu", "Màu"),
                     value=self.fact.replace("Mẫu", "Màu"))
        for rows in ([other, self.row], [self.row, other]):
            self.assertIsNone(self.ask(self.plain, rows))
            self.confirm.assert_not_called()
