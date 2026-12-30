"""Only a unique, currently traceable Vietnamese question can be replayed."""
from unittest import TestCase
from unittest.mock import Mock
from reviewed_question_recovery import recover
from test_request_envelopes import CLAIM, QUESTION
from test_reviewed_question_recovery import UNKNOWN, VERIFIED
from learning_recheck import traceable

PLAIN = "Quan the di tich Co do Hue duoc UNESCO ghi danh Di san the gioi nam nao?"
SUBJECT = {"purpose": "LOOKUP", "entities": [{"entity_id": CLAIM["entity_id"], "name": CLAIM["entity"]}]}


class UnaccentedReviewedTests(TestCase):
    def run_case(self, *, query=PLAIN, rows=(CLAIM,), base=UNKNOWN, result=VERIFIED,
                 active=True, recognize=None, confirm=True):
        self.answer = Mock(return_value=result)
        self.confirm = Mock(return_value=confirm)
        return recover(query, base, rows, self.answer, active=active, confirm=self.confirm,
                       recognize=recognize or Mock(return_value=SUBJECT))

    def test_single_replay_keeps_input_and_current_revision(self):
        value = self.run_case()
        self.assertTrue(traceable(value, CLAIM))
        self.assertEqual(value["query"], PLAIN)
        self.assertEqual(value["adaptive_route"]["strategy"], "REVIEWED_UNACCENTED_RETRY")
        self.answer.assert_called_once_with(QUESTION)

    def test_identity_and_evidence_must_agree(self):
        for invalid in ({"purpose": "COMPARE"}, {"ambiguities": ["other"]},
                        {"entities": []}, {"unresolved_specific": ["other"]},
                        {"entities": [{"entity_id": "other", "name": "Huế"}]}):
            for pair in ((SUBJECT, {**SUBJECT, **invalid}), ({**SUBJECT, **invalid}, SUBJECT)):
                self.assertIsNone(self.run_case(recognize=Mock(side_effect=pair)))
                self.answer.assert_not_called()
        for result in (None, UNKNOWN, {**VERIFIED, "answer_scope_gaps": ["more"]},
                       {**VERIFIED, "data_status": "PARTIAL"},
                       {**VERIFIED, "knowledge_evidence": [{**VERIFIED["knowledge_evidence"][0],
                           "claim_revisions": [{"knowledge_id": CLAIM["knowledge_id"], "revision": 1}]}]}):
            self.assertIsNone(self.run_case(result=result))
            self.answer.assert_called_once()

    def test_held_collision_or_changed_request_never_replayed(self):
        held = {**CLAIM, "question": QUESTION.replace("Huế", "Huề"), "publication_authorized": False}
        for args in (dict(rows=[CLAIM, held]), dict(rows=[held]), dict(active=False),
                     dict(base={**UNKNOWN, "intent": "ROUTE"}), dict(base=VERIFIED),
                     dict(base={**UNKNOWN, "scope_incomplete": True}),
                     dict(query=PLAIN.replace("Hue","Huệ")), dict(query=PLAIN+" Gia ve?"),
                     dict(query=PLAIN.replace("duoc","khong duoc")), dict(query=PLAIN+"\n"),
                     dict(query=PLAIN.replace("Hue","Hue,"))):
            with self.subTest(args=list(args)):
                self.assertIsNone(self.run_case(**args))
                self.answer.assert_not_called()

    def test_empty_replay_must_still_pass_curator_and_reconfirmation(self):
        row = {**CLAIM, "curator_approved_for_publication":True, "scope":"Ghi danh",
               "identity_resolution_status":"SAME_ENTITY_CONFIRMED", "origin_candidate_ids":[10],
               "rights_status":"ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"}
        self.assertIsNone(self.run_case(rows=[row], result=UNKNOWN, confirm=False))
        self.confirm.assert_called_once()
        self.assertTrue(traceable(self.run_case(rows=[row], result=UNKNOWN), row))
        self.answer.assert_called_once()
