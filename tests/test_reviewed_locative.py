"""Synthetic checks for exact-scope Vietnamese wording retries."""
import os
import unicodedata
from unittest import TestCase
from unittest.mock import Mock, patch

from learning_recheck import reviewed_answer, traceable
from reviewed_paraphrase import equivalent
from reviewed_question_recovery import recover, retry_scoped_variant
from test_reviewed_context import CITY, record
from test_reviewed_question_recovery import UNKNOWN


class ReviewedWordingTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0", "HDVIA_ANSWER_RECOVERY": "1",
                                                 "HDVIA_PUBLISHED_COGNITION": "1"}))
        self.row = record("Tháp Mẫu ở Huế có mái màu gì?", "Tháp Mẫu ở Huế có mái màu xanh.", "Mái tháp Mẫu")
        self.query = "Tháp Mẫu tại Huế có mái màu gì?"
        self.rec = {"purpose": "LOOKUP", "entities": [CITY]}
        self.result = {**UNKNOWN, **reviewed_answer(self.row)}

    def ask(self, text, *, rows=None, result=None, rec=None, active=True, base=None, confirmed=True):
        self.native = Mock(return_value=result or self.result)
        self.check = Mock(return_value=confirmed)
        return recover(text, base or UNKNOWN, rows or [self.row], self.native, active=active,
                       recognize=rec or Mock(return_value=self.rec), confirm=self.check)

    def test_preserves_evidence_and_original_question(self):
        for text in (self.query, "Cho em hỏi, " + self.query, self.query[:-1] + " ạ?",
                     unicodedata.normalize("NFD", self.query)):
            with self.subTest(text=text):
                result = self.ask(text)
                self.assertTrue(traceable(result, self.row))
                self.assertEqual(result["query"], text)
                self.assertEqual(result["knowledge_evidence"], self.result["knowledge_evidence"])
                self.native.assert_called_once_with(self.row["question"])
                self.check.assert_called_once()

    def test_refuses_altered_fact_collision_and_unsafe_context(self):
        for query in ("Tháp Mẫu tại Hải Phòng có mái màu gì?", "Tháp Màu tại Huế có mái màu gì?",
                      "Tháp Mẫu tại Huế có mái màu gì năm 1970?", "Tháp Mẫu tại Huế cao bao nhiêu?",
                      "Tháp Mẫu tại Huế có mái màu gì và giá vé?", self.query + " Giờ mở cửa?",
                      self.query.replace("Mẫu", "Mẫ\u200bu"), self.query + "\n"):
            with self.subTest(query=query):
                self.assertFalse(traceable(self.ask(query), self.row))
                self.native.assert_not_called()
        for question in (self.query, self.row["question"], self.row["question"].replace("Mẫu", "Màu")):
            held = {**self.row, "knowledge_id": "test:hold", "question": question, "publication_authorized": False}
            self.assertIsNone(self.ask(self.query, rows=[self.row, held]))
            self.native.assert_not_called()
        for opts in ({"active": False}, {"base": {**UNKNOWN, "intent": "ROUTE"}},
                     {"base": {**UNKNOWN, "scope_incomplete": True}},
                     {"base": {**UNKNOWN, "answer_scope_gaps": ["thời điểm xây dựng"]}},
                     {"rows": [{**self.row, "manual_hold": True}]},
                     {"rows": [{**self.row, "publication_authorized": False}]},
                     {"rec": Mock(return_value={**self.rec, "ambiguities": ["other"]})},
                     {"rec": Mock(return_value={**self.rec, "entities": [{**CITY, "entity_id": "test:other"}]})}):
            self.assertIsNone(self.ask(self.query, **opts), opts)
            self.native.assert_not_called()

    def test_refuses_partial_wrong_revision_or_unconfirmed_answer(self):
        evidence = self.result["knowledge_evidence"][0]
        wrong = {**evidence, "claim_revisions": [{"knowledge_id": self.row["knowledge_id"], "revision": 99}]}
        for reply in ({"data_status": "PARTIAL"}, {"knowledge_evidence": [wrong]},
                      {"knowledge_evidence": [evidence, evidence]}, {"scope_incomplete": True},
                      {"answer_scope_gaps": ["khác"]}, {"operational_evidence": [{}]}):
            self.assertIsNone(self.ask(self.query, result={**self.result, **reply}))
        self.assertIsNone(self.ask(self.query, confirmed=False))

    def test_year_and_highlight_grammar_preserve_designation_and_subject(self):
        original = "Khu Mẫu được UNESCO ghi danh Di sản thế giới năm nào?"
        self.assertTrue(equivalent(original, "Năm mấy UNESCO ghi danh Khu Mẫu vào Danh sách Di sản thế giới?"))
        for target in ("Khu Cũ vào danh sách Di sản thế giới", "Khu Mẫu vào danh sách Di sản phi vật thể",
                       "Khu Mẫu vào danh sách Di sản thế giới lần thứ hai"):
            self.assertFalse(equivalent(original, "Năm mấy UNESCO ghi danh " + target + "?"))
        self.assertTrue(equivalent("Cầu Mẫu có nét gì nổi bật?", "Cầu Mẫu có gì nổi bật?"))
        self.assertFalse(equivalent("Cầu Mẫu có nét gì nổi bật?", "Mái cầu Mẫu có gì nổi bật?"))

    def test_web_shortcut_reuses_native_engine_with_research_disabled(self):
        engine = Mock()
        engine.recognition.return_value = self.rec
        engine._answer_request.return_value = self.result
        with patch("knowledge_layer.load_typed_claims", return_value=[self.row]), \
             patch("knowledge_layer.shared_knowledge_authority", return_value=True), \
             patch("knowledge_sync_engine.confirm_cognition_selection", return_value=True):
            result = retry_scoped_variant(self.query, UNKNOWN, engine)
            self.assertTrue(traceable(result, self.row))
            with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1"}):
                self.assertIsNone(retry_scoped_variant(self.query, UNKNOWN, engine))
            self.assertIsNone(retry_scoped_variant(self.query, self.result, engine))
            engine._answer_request.assert_called_once_with(self.row["question"], allow_inline_research=False)

    def test_neutral_prefix_preserves_the_whole_scope(self):
        from reviewed_question_recovery import reviewed_greeting
        engine = Mock()
        engine.answer.return_value = self.result
        title = self.row["question"]
        q = "Cho tôi hỏi, " + title
        load = lambda: [self.row]
        result = reviewed_greeting(q, load, engine)
        self.assertEqual(result["query"], q)
        engine.answer.assert_called_once_with(title, allow_inline_research=False)
        for altered in (q + " Giá vé?", q + " Rồi đi đâu?", title, q.replace("Huế", "Đà Nẵng")):
            self.assertIsNone(reviewed_greeting(altered, load, engine))
        self.assertIsNone(reviewed_greeting(q, lambda: [self.row, dict(self.row)], engine))
        engine.answer.return_value = dict(self.result, answer_scope_gaps=["unknown"])
        self.assertIsNone(reviewed_greeting(q, load, engine))
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            self.assertIsNone(reviewed_greeting(q, load, engine))
