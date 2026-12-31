"""Synthetic, narrowly scoped tests for polite question endings."""
import unicodedata
from unittest import TestCase
from unittest.mock import Mock, patch

from learning_recheck import reviewed_answer, traceable
from reviewed_question_recovery import recover
from test_reviewed_context import CITY, record
from test_reviewed_question_recovery import UNKNOWN


class PoliteSuffixTests(TestCase):
    stem = "Ở Huế, tháp Mẫu được xây năm nào"
    plain = "o hue, thap mau duoc xay nam nao"

    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"1"}))
        self.row = record(self.stem + "?", "Ở Huế, tháp Mẫu được xây năm 1903.", "Năm xây tháp Mẫu")
        self.reply = {**UNKNOWN, **reviewed_answer(self.row)}
        self.rec = {"purpose":"LOOKUP","entities":[CITY]}

    def ask(self, q, *, rows=None, reply=None, confirm=True, rec=None, active=True, base=None):
        self.native = Mock(return_value=reply or self.reply)
        self.confirm = Mock(return_value=confirm)
        return recover(q, base or UNKNOWN, rows or [self.row], self.native,
                       recognize=rec or Mock(return_value=self.rec), active=active, confirm=self.confirm)

    def test_single_particle_is_not_a_new_answer(self):
        for q in (self.stem + " ạ?", self.stem + " nhỉ?", self.plain + " vay a?",
                  "Cho tôi hỏi, " + self.stem + " vậy ạ?", "Xin hoi " + self.plain + " vay a?",
                  unicodedata.normalize("NFD", self.stem + " vậy ạ?")):
            with self.subTest(q=q):
                got = self.ask(q)
                self.assertTrue(traceable(got,self.row))
                self.assertEqual(got["query"],q)
                self.assertEqual(got["answer"],self.reply["answer"])
                self.assertEqual(got["knowledge_evidence"],self.reply["knowledge_evidence"])
                self.native.assert_called_once_with(self.row["question"])
                self.confirm.assert_called_once()

    def test_identity_collision_and_status_checks_survive(self):
        q = "Cho tôi hỏi, " + self.stem + " vậy ạ?"
        for target in (q, self.stem, self.row["question"]):
            def recognize(s):
                return {**self.rec,"ambiguities":["other"]} if s == target else self.rec
            self.assertIsNone(self.ask(q,rec=recognize))
            self.native.assert_not_called()
        for spelling in (q, self.stem+" vậy ạ?", self.stem.replace("Mẫu","Màu")+"?"):
            held = {**self.row,"question":spelling,"knowledge_id":"qa:held","publication_authorized":False}
            self.assertIsNone(self.ask(q,rows=[held,self.row]))
            self.native.assert_not_called()
        self.assertIsNone(self.ask(q,confirm=False))
        self.confirm.assert_called_once()
        self.assertIsNone(self.ask(q,reply={**self.reply,"data_status":"PARTIAL"}))
        self.assertIsNone(self.ask(q,active=False))
        self.assertIsNone(self.ask(q,base={**UNKNOWN,"answer_scope_gaps":["năm"]}))
        with patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"0"}):
            self.assertIsNone(self.ask(q))

    def test_do_not_trim_place_names_or_other_requests(self):
        for q in (self.stem+" ạ và ai xây?", self.stem+" vậy ạ? Giá vé?",
                  self.stem+" A?", self.plain+" a?", self.stem+" vậy ạ ạ?",
                  "Xın hỏi " + self.stem + " vậy ạ?",
                  self.stem.replace("Mẫu","Màu")+" vậy ạ?", self.stem+"\nạ?",
                  self.stem+"\u200b ạ?", self.stem+"? ạ?", self.stem+" 1905 vậy ạ?"):
            self.assertFalse(traceable(self.ask(q),self.row))
            self.native.assert_not_called()
        row = record("Giới thiệu về Mường?", "Mô tả mẫu.", "Địa danh")
        self.assertIsNone(self.ask("Giới thiệu về Mường Nhé?",rows=[row]))
        self.native.assert_not_called()
