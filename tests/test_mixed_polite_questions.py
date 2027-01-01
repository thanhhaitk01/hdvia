"""Keep original marks and proof when a mixed spelling ends with a polite particle."""
from unittest import TestCase
from unittest.mock import patch, Mock
import unicodedata

from learning_recheck import reviewed_answer, traceable
from reviewed_question_recovery import recover
from test_reviewed_context import CITY, record
from test_reviewed_question_recovery import UNKNOWN


class MixedPoliteQuestions(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"1"}))
        self.row = record("Ở Huế, tháp Ngân được xây năm nào?",
                          "Ở Huế, tháp Ngân được xây năm 1803.", "Năm xây tháp Ngân ở Huế")
        self.stem = "Ở Hue, tháp Ngân duoc xây năm nào"
        self.rec = {"purpose":"LOOKUP", "entities":[CITY]}
        self.response = {**UNKNOWN, **reviewed_answer(self.row)}

    def ask(self, q, rows=None, recognize=None, reply=None, confirm=True, active=True):
        self.native = Mock(return_value=reply or self.response)
        self.confirm = Mock(return_value=confirm)
        return recover(q, UNKNOWN, rows or [self.row], self.native, active=active,
                       recognize=recognize or (lambda _: self.rec), confirm=self.confirm)

    def test_single_polite_ending_uses_same_proof(self):
        for q in (self.stem+" ạ?", "Xin hỏi, "+self.stem+" vậy ạ?",
                  unicodedata.normalize("NFD", self.stem+" nhỉ?")):
            with self.subTest(q=q):
                reply = self.ask(q)
                self.assertTrue(traceable(reply, self.row))
                self.assertEqual(reply["query"], q)
                self.assertEqual(reply["knowledge_evidence"], self.response["knowledge_evidence"])
                self.native.assert_called_once_with(self.row["question"])
                self.confirm.assert_called_once()

    def test_cannot_change_diacritics_or_add_clauses(self):
        for q in (self.stem.replace("Hue","Huề"), self.stem.replace("Ngân","Ngần"),
                  self.stem.replace("duoc","đươc"), self.stem+" và ai xây",
                  self.stem+" ạ", self.stem.replace("năm","tháng"), self.stem+" 1905",
                  self.stem.replace(",",""), self.stem.replace("xây","trùng tu")):
            self.assertFalse(traceable(self.ask(q+" ạ?"),self.row))
            self.native.assert_not_called()

    def test_homograph_withdrawal_and_wrong_subject_hold(self):
        q=self.stem+" ạ?"
        for name in [self.row["question"].replace("Ngân","Ngần"),self.stem+" ạ?"]:
            held={**self.row,"knowledge_id":"qa:held","question":name,"publication_authorized":False}
            self.assertIsNone(self.ask(q,rows=[self.row,held]))
            self.native.assert_not_called()
        for match in [q,self.stem,self.row["question"]]:
            def rec(s):
                return {"entities":[],"purpose":"LOOKUP"} if s==match else self.rec
            self.assertIsNone(self.ask(q,recognize=rec))
            self.native.assert_not_called()
        self.assertIsNone(self.ask(q,confirm=False))
        self.confirm.assert_called_once()
        self.assertIsNone(self.ask(q,reply={**self.response,"data_status":"PARTIAL"}))
        self.assertIsNone(self.ask(q,active=False))

    def test_plain_question_with_marked_particle_keeps_the_full_request(self):
        plain = "O Hue, thap Ngan duoc xay nam nao"
        for q in (plain+" ạ?", plain+" nhỉ?", "Cho tôi hỏi, "+plain+" vậy ạ?"):
            with self.subTest(q=q):
                reply = self.ask(q)
                self.assertTrue(traceable(reply,self.row))
                self.assertEqual(reply["query"],q)
                self.assertEqual(reply["knowledge_evidence"],self.response["knowledge_evidence"])
                self.native.assert_called_once_with(self.row["question"])
                self.confirm.assert_called_once()
        for fragment in (" A?", " a?", " vậy A?", " và giá vé ạ?", " ạ? Ai xây?",
                         " ạ? ạ?", " 1905 ạ?", " nhỉ hôm nay?", " ở đâu ạ?"):
            self.assertIsNone(self.ask(plain+fragment))
            self.native.assert_not_called()

    def test_plain_question_with_marked_suffix_must_be_unambiguous(self):
        q = "O Hue, thap Ngan duoc xay nam nao ạ?"
        for alt in (self.row["question"].replace("Ngân","Ngần"), q, q.replace("ạ","a")):
            held = dict(self.row, knowledge_id="qa:competing", question=alt, publication_authorized=False)
            self.assertIsNone(self.ask(q,rows=[self.row,held]))
            self.native.assert_not_called()
        self.assertIsNone(self.ask(q,active=False))
        self.assertIsNone(self.ask(q,confirm=False))
        self.confirm.assert_called_once()
        self.assertIsNone(self.ask(q,reply={**self.response,"data_status":"PARTIAL"}))

    def test_terminal_case_and_keyboard_spacing_preserve_identity(self):
        for suffix in (" Ạ?", " NHỈ ?", " Vậy  ạ ?", " vậy  Ạ?", " VẬY Ạ?"):
            q = self.stem + suffix
            with self.subTest(q=q):
                got = self.ask(q)
                self.assertTrue(traceable(got, self.row))
                self.assertEqual(got["query"], q)
                self.native.assert_called_once_with(self.row["question"])
                self.confirm.assert_called_once()
        for suffix in (" A ?", " Vậy Á?", " Ạ? AI?", " Ạ ??", " vậy  Ạ Ạ?", " Vậy\nẠ?"):
            self.assertFalse(traceable(self.ask(self.stem + suffix), self.row))
            self.native.assert_not_called()
        held = dict(self.row, question=self.stem+" vậy ạ?", publication_authorized=False)
        self.assertIsNone(self.ask(self.stem+" VẬY  Ạ?", rows=[self.row,held]))
        self.native.assert_not_called()
