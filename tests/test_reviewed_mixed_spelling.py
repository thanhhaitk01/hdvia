"""Synthetic tests for a partially unaccented, scoped question."""
from unittest import TestCase
from unittest.mock import Mock, patch
import unicodedata

from learning_recheck import reviewed_answer, traceable
from reviewed_question_recovery import recover
from test_reviewed_context import CITY, record
from test_reviewed_question_recovery import UNKNOWN


class MixedSpellingTests(TestCase):
    query = "Ở Hue, tháp An Sen duoc xây năm nào?"
    rec = {"purpose":"LOOKUP", "entities":[CITY]}

    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"1"}))
        self.row = record("Ở Huế, tháp An Sen được xây năm nào?",
                          "Ở Huế, tháp An Sen được xây năm 1803.", "Năm xây tháp An Sen ở Huế")
        self.result = {**UNKNOWN, **reviewed_answer(self.row)}

    def lookup(self, query=None, rows=None, rec=None, base=None, reply=None, confirm=True, active=True):
        self.native = Mock(return_value=reply if reply is not None else self.result)
        self.confirm = Mock(return_value=confirm)
        return recover(query or self.query, base or UNKNOWN, rows or [self.row], self.native,
                       recognize=rec or Mock(return_value=self.rec), active=active, confirm=self.confirm)

    def test_whole_words_and_nfc_replay_only_the_original_fact(self):
        for query in (self.query, "O Huế, thap An Sen được xay nam nao",
                      unicodedata.normalize("NFD", self.query)):
            with self.subTest(query=query):
                result = self.lookup(query)
                self.assertTrue(traceable(result, self.row))
                self.assertEqual(result["query"], query)
                self.assertEqual(result["knowledge_evidence"], self.result["knowledge_evidence"])
                self.assertEqual(result["adaptive_route"]["strategy"],"REVIEWED_MIXED_SPELLING_RETRY")
                self.native.assert_called_once_with(self.row["question"])
                self.confirm.assert_called_once()

    def test_changed_marks_numbers_conditions_and_punctuation_never_replay(self):
        for query in (self.query.replace("Hue", "Huề"), self.query.replace("Hue", "Huê"),
                      self.query.replace("duoc", "đươc"), self.query.replace("An", "Ẩn"),
                      self.query.replace("duoc", "chưa duoc"), self.query.replace("xây","sửa"),
                      self.query.replace("Sen","Sen 2"), self.query.replace("Ở","Ơ"),
                      self.query.replace("Sen","Sen\u031b"), self.query.replace("Sen","\u0301Sen"),
                      self.query.replace("Sen","Sén"), self.query.replace(",",""),
                      self.query+" Còn giá vé?", self.query+"\n", self.query.replace("An","An\u200b"),
                      self.query.replace("nào","nào và ai xây"), "Hỏi lại: "+self.query):
            with self.subTest(query=query):
                self.assertFalse(traceable(self.lookup(query),self.row))
                self.native.assert_not_called()

    def test_unapproved_collision_and_scope_are_preserved(self):
        held = {**self.row, "question":self.row["question"].replace("Huế","Huề"),
                "publication_authorized":False, "knowledge_id":"qa:held"}
        for rows in ([held,self.row], [self.row,self.row], [{**self.row,"conflicts":["other"]}],
                     [{**self.row,"scope":""}], [{**self.row,"publication_authorized":False}],
                     [{**self.row,"curator_approved_for_publication":False}],
                     [{**self.row,"identity_resolution_status":"UNRESOLVED"}],
                     [{**self.row,"rights_status":"HOLD"}],
                     [{**self.row,"provenance":[{**p,"revision":1} for p in self.row["provenance"]]}]):
            self.assertFalse(traceable(self.lookup(rows=rows),self.row))
            self.native.assert_not_called()

    def test_changed_entity_or_ambiguity_must_survive(self):
        for bad in ({"purpose":"COMPARE"}, {"entities":[{**CITY,"entity_id":"wrong"}]},
                    {"ambiguities":["another"]}, {"unresolved_geographic_mentions":["other"]},
                    {"entities":[{**CITY,"recognition_status":"PENDING_OFFICIAL_RECONCILIATION"}]}):
            for on_original in (True,False):
                def rec(text):
                    return {**self.rec,**bad} if (text == self.row["question"]) == on_original else self.rec
                self.assertFalse(traceable(self.lookup(rec=rec),self.row))
                self.native.assert_not_called()

    def test_stopped_incomplete_and_off_topic_replies_never_gain_status(self):
        for delta in ({"data_status":"PARTIAL"}, {"scope_incomplete":True}, {"intent":"WEATHER"},
                      {"answer_scope_gaps":["năm"]}, {"cognition":{"synthesis":{"conflicts":1}}},
                      {"operational_evidence":[{}]}, {"route_alternatives":[{}]}):
            self.assertFalse(traceable(self.lookup(base={**UNKNOWN,**delta}),self.row))
            self.native.assert_not_called()
        with patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"0"}):
            self.assertIsNone(self.lookup())
            self.native.assert_not_called()
        self.assertIsNone(self.lookup(active=False))
        self.native.assert_not_called()

    def test_native_response_must_be_complete_and_revision_confirmed(self):
        fact = self.result["knowledge_evidence"][0]
        for delta in ({"knowledge_evidence":[fact,fact]}, {"knowledge_evidence":[{**fact,"claim_revisions":[]}]},
                      {"knowledge_evidence":[{**fact,"source_urls":["https://wrong.example/"]}]},
                      {"knowledge_evidence":[{**fact,"claim_ids":["another",self.row["knowledge_id"]]}]},
                      {"scope_incomplete":True}, {"answer_scope_gaps":["cổng"]},
                      {"data_status":"PARTIAL"},{"operational_evidence":[{}]},
                      {"cognition":{"synthesis":{"conflicts":1}}}):
            with self.subTest(delta=list(delta)):
                self.assertFalse(traceable(self.lookup(reply={**self.result,**delta}),self.row))
                self.native.assert_called_once()
        self.assertFalse(traceable(self.lookup(confirm=False),self.row))
        self.confirm.assert_called_once()

    def test_empty_native_request_uses_only_the_existing_confirmed_exact_route(self):
        result = self.lookup(reply=UNKNOWN)
        self.assertTrue(traceable(result, self.row))
        self.assertEqual(result["query"], self.query)
        self.native.assert_called_once_with(self.row["question"])
        self.confirm.assert_called_once()
        self.assertIsNone(self.lookup(reply=UNKNOWN, confirm=False))
        self.confirm.assert_called_once()
        for extra in ({"scope_incomplete": True}, {"answer_scope_gaps":["ngày"]},
                      {"operational_evidence":[{}]}, {"intent":"WEATHER"},
                      {"cognition":{"synthesis":{"conflicts":1}}}):
            with self.subTest(extra=extra):
                self.assertIsNone(self.lookup(reply={**UNKNOWN,**extra}))
                self.confirm.assert_not_called()

    def test_no_lost_admin_code_or_extended_scan(self):
        typed = {**self.rec,"entities":[{**CITY,"admin_code":"46"}]}
        stored = {**self.rec,"entities":[{**CITY,"admin_code":"47"}]}
        self.assertIsNone(self.lookup(rec=Mock(side_effect=[typed, stored])))
        self.native.assert_not_called()
        self.assertIsNone(self.lookup(rows=[self.row] + [{}]*1024))
        self.native.assert_not_called()

    def test_one_neutral_introduction_keeps_the_original_query_and_evidence(self):
        for prefix in ("Cho tôi hỏi, ", "xin hoi ", "Bạn cho mình hỏi: ",
                       "Một vị khách đặt câu hỏi: ", "Anh chi trong doan muon biet: ",
                       "Khách đang tham quan thắc mắc: "):
            with self.subTest(prefix=prefix):
                query = unicodedata.normalize("NFD", prefix + self.query)
                result = self.lookup(query)
                self.assertTrue(traceable(result, self.row))
                self.assertEqual(result["query"], query)
                self.assertEqual(result["knowledge_evidence"], self.result["knowledge_evidence"])
                self.native.assert_called_once_with(self.row["question"])
                self.confirm.assert_called_once()

    def test_introduction_cannot_hide_an_extra_request_or_wrong_diacritic(self):
        for prefix in ("Xin giải thích và cho biết nguồn tham khảo: ", "Xìn hỏi ",
                       "Một ví khách đặt câu hỏi: ", "Cho tôi hỏi, xin hỏi ", "Xın hỏi ",
                       "Cho tôi hỏi ngày mai, ", "Xin hỏi,\n", "Xin hỏi: \u200b"):
            self.assertIsNone(self.lookup(prefix + self.query))
            self.native.assert_not_called()
        for suffix in (" Có mở cửa?", " và ai xây?", " hay năm sau?"):
            self.assertIsNone(self.lookup("Cho tôi hỏi " + self.query + suffix))
            self.native.assert_not_called()

    def test_wrapped_query_checks_outer_and_inner_identity_and_revision(self):
        query = "Cho tôi hỏi, " + self.query
        for target in (query, self.query, self.row["question"]):
            def recognize(q):
                return {**self.rec, "ambiguities":["other"]} if q == target else self.rec
            self.assertIsNone(self.lookup(query, rec=recognize))
            self.native.assert_not_called()
        self.assertIsNone(self.lookup(query, confirm=False))
        self.confirm.assert_called_once()
        held = {**self.row, "publication_authorized":False,
                "question":self.row["question"].replace("Huế", "Huề")}
        self.assertIsNone(self.lookup(query, rows=[self.row, held]))
        self.native.assert_not_called()
        full = {**held, "question":"Cho tôi hỏi, " + self.row["question"]}
        self.assertIsNone(self.lookup(query, rows=[self.row, full]))
        self.native.assert_not_called()
        self.assertIsNone(self.lookup(query, base={**UNKNOWN, "answer_scope_gaps":["năm"]}))
        self.native.assert_not_called()
        self.assertIsNone(self.lookup(query, active=False))
        self.native.assert_not_called()
