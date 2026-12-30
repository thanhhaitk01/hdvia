"""Independent tests for conservative approved-question recovery."""
import json
import os
from unittest import TestCase
from unittest.mock import patch, Mock
from test_request_envelopes import CLAIM, QUESTION
from learning_recheck import reviewed_answer, traceable
from reviewed_question_recovery import recover, reviewed_question_key

UNKNOWN={"ok":True,"data_status":"UNKNOWN","intent":"HISTORY","knowledge_evidence":[]}
VERIFIED={**UNKNOWN,**reviewed_answer(CLAIM)}
PREFIX="Một vị khách đặt câu hỏi: "

class ReviewedQuestionRecoveryTests(TestCase):
    def test_exact_envelope_recovery_only_with_traceable_result(self):
        answer=Mock(return_value=VERIFIED)
        result=recover(PREFIX+QUESTION,UNKNOWN,[CLAIM],answer,recognize=Mock(),
                       active=False,confirm=Mock())
        self.assertTrue(traceable(result,CLAIM))
        answer.assert_called_once_with(QUESTION)
        self.assertEqual(result["adaptive_route"]["strategy"],"REVIEWED_EXACT_QUESTION_RETRY")

    def test_already_answered_and_extra_clause_preserved(self):
        answer=Mock(return_value=VERIFIED)
        for query,base in [(PREFIX+QUESTION,VERIFIED),(PREFIX+QUESTION+" Và xây năm nào?",UNKNOWN),
                           (PREFIX+QUESTION,{**UNKNOWN,"intent":"ROUTE"}),
                           (PREFIX+QUESTION,{**UNKNOWN,"operational_evidence":[{}]})]:
            self.assertIsNone(recover(query,base,[CLAIM],answer,recognize=Mock(),active=False,confirm=Mock()))
        answer.assert_not_called()

    def test_duplicate_question_or_unapproved_or_wrong_revision_rejected(self):
        for rows in ([CLAIM,{**CLAIM,"knowledge_id":"another"}],
                     [{**CLAIM,"publication_authorized":False}]):
            self.assertIsNone(recover(PREFIX+QUESTION,UNKNOWN,rows,Mock(return_value=VERIFIED),
                                      recognize=Mock(),active=False,confirm=Mock()))
        incorrect={**VERIFIED,"knowledge_evidence":[{**VERIFIED["knowledge_evidence"][0],
                       "claim_revisions":[{"knowledge_id":CLAIM["knowledge_id"],"revision":1}]}]}
        self.assertIsNone(recover(PREFIX+QUESTION,UNKNOWN,[CLAIM],Mock(return_value=incorrect),
                                  recognize=Mock(),active=False,confirm=Mock()))

    def test_no_direct_answer_while_stopped(self):
        self.assertIsNone(recover(QUESTION,UNKNOWN,[CLAIM],Mock(),recognize=Mock(),
                                  active=False,confirm=Mock()))

    def test_direct_path_requires_exact_curated_scope_and_confirmation(self):
        row={**CLAIM,"curator_approved_for_publication":True,
              "identity_resolution_status":"SAME_ENTITY_CONFIRMED",
              "rights_status":"ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION",
              "scope":"Ghi danh đúng Di sản","origin_candidate_ids":[10]}
        recognized={"purpose":"LOOKUP","entities":[{"entity_id":row["entity_id"],"name":row["entity"]}],
                    "ambiguities":[],"unresolved_geographic_mentions":[],"unresolved_specific":[]}
        confirm=Mock(return_value=True)
        got=recover(QUESTION,UNKNOWN,[row],Mock(),recognize=Mock(return_value=recognized),active=True,confirm=confirm)
        self.assertTrue(traceable(got,row))
        confirm.assert_called_once()
        for bad in [{**recognized,"ambiguities":["ambiguous"]},{**recognized,"entities":[{"entity_id":"wrong"}]},
                    {**recognized,"unresolved_specific":["other subject"]}]:
            self.assertIsNone(recover(QUESTION,UNKNOWN,[row],Mock(),recognize=Mock(return_value=bad),active=True,confirm=confirm))
        self.assertIsNone(recover(QUESTION,UNKNOWN,[row],Mock(),recognize=Mock(return_value=recognized),
                                  active=True,confirm=Mock(return_value=False)))

    def test_question_key_retains_diacritics_internal_punctuation_and_negation(self):
        self.assertEqual(reviewed_question_key("  Câu   hỏi? "),reviewed_question_key("Câu hỏi"))
        self.assertNotEqual(reviewed_question_key("Câu hỏi"),reviewed_question_key("Cau hoi"))
        self.assertNotEqual(reviewed_question_key("Câu hỏi; A"),reviewed_question_key("Câu hỏi A"))
        self.assertNotEqual(reviewed_question_key("Câu hỏi"),reviewed_question_key("Không Câu hỏi"))

    def test_public_query_preserved_by_real_engine(self):
        from conversation_engine import ConversationIntelligenceEngine
        from provider_budget import provider_budget
        import socket
        env={"VERCEL_ENV":"production","HDVIA_PRODUCTION_LEDGER_READ":"1",
             "HDVIA_PUBLISHED_COGNITION":"1","HDVIA_AUTOMATION_STOP":"1","HDVIA_AI_AUTO_ENRICH":"0"}
        with patch.dict(os.environ,env,clear=True), patch("production_knowledge_reader.production_snapshot",
                return_value=(json.dumps(CLAIM,sort_keys=True),)), patch.object(socket.socket,"connect",
                side_effect=AssertionError("Network forbidden in test")), provider_budget(.05):
            query=PREFIX+QUESTION
            result=ConversationIntelligenceEngine().answer(query,allow_inline_research=False)
            self.assertTrue(traceable(result,CLAIM))
            self.assertEqual(result["query"],query)

    def test_web_adapter_routes_only_exact_reviewed_inscription(self):
        from reviewed_question_recovery import route_reviewed_inscription
        route=Mock(return_value=(VERIFIED,None))
        loader=Mock(return_value=[CLAIM])
        out=route_reviewed_inscription(PREFIX+QUESTION,loader,route)
        self.assertTrue(traceable(out[0],CLAIM))
        self.assertEqual(out[0]["query"],PREFIX+QUESTION)
        route.assert_called_once_with(QUESTION)
        route.reset_mock();loader.reset_mock()
        self.assertIsNone(route_reviewed_inscription(QUESTION,loader,route))
        loader.assert_not_called()
        for rows in ([{**CLAIM,"domain":"FOOD"}],
                     [CLAIM,{**CLAIM,"knowledge_id":"other"}],
                     [{**CLAIM,"publication_authorized":False}]):
            self.assertIsNone(route_reviewed_inscription(PREFIX+QUESTION,lambda:rows,route))
        self.assertIsNone(route_reviewed_inscription(PREFIX+QUESTION+" Năm xây dựng?",loader,route))
        route.assert_not_called()
        self.assertIsNone(route_reviewed_inscription(PREFIX+QUESTION,loader,
            Mock(return_value=(UNKNOWN,None))))

    def test_web_adapter_uses_native_inscription_path(self):
        from reviewed_question_recovery import route_reviewed_inscription
        from qa.adaptive_training import Manifest, isolated_engine
        from provider_budget import provider_budget
        manifest = Manifest([CLAIM],"a"*40)
        with isolated_engine(manifest) as engine, provider_budget(.05):
            result=route_reviewed_inscription(PREFIX+QUESTION,lambda:[CLAIM],
                lambda body:(engine.answer(body,allow_inline_research=False),None))
        self.assertTrue(traceable(result[0],CLAIM))
        self.assertEqual(result[0]["query"],PREFIX+QUESTION)
