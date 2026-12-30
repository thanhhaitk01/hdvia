"""Regression of explicit question envelopes; the real answer engine owns evidence."""
import json
import os
import socket
import unittest
from unittest.mock import patch

from conversation_engine import ConversationIntelligenceEngine
from learning_recheck import traceable
from provider_budget import provider_budget

QUESTION = "Quần thể di tích Cố đô Huế được UNESCO ghi danh Di sản thế giới năm nào?"
VALUE = "Quần thể di tích Cố đô Huế được UNESCO ghi danh vào Danh sách Di sản thế giới năm 1993."
URL = "https://whc.unesco.org/en/list/678"
# Fixed QA fixture, not a publication request or a real DB connection.
CLAIM = dict(knowledge_id="whc:unesco-678:inscription",revision=2,entity="Huế",entity_id="dst:hue",
    topic_id="topic:16/inscription",domain="HERITAGE_INSCRIPTION",question=QUESTION,value=VALUE,
    subject="Quần thể di tích Cố đô Huế",heritage_subject="Quần thể di tích Cố đô Huế",
    review_method="UNESCO_WHC_FIELD_MATCH",status="VERIFIED",publication_authorized=True,
    publication_status="APPROVED_FOR_PUBLICATION",sources=[URL],
    provenance=[dict(url=URL,source="UNESCO World Heritage Centre",status="VERIFIED",
      locator="Date of Inscription",revision=2,topic_id="topic:16/inscription",entity_id="dst:hue",
      accessed_at="2026-12-22")])

class RequestEnvelopeTests(unittest.TestCase):
    def setUp(self):
        # Keep STOP and source acquisition disabled. Mock the external DB
        # boundary only, not recognition, ranking, selection or rendering.
        env=patch.dict(os.environ,{"VERCEL_ENV":"production","HDVIA_PRODUCTION_LEDGER_READ":"1",
            "HDVIA_PUBLISHED_COGNITION":"1","HDVIA_AUTOMATION_STOP":"1","HDVIA_AI_AUTO_ENRICH":"0"},
            clear=True)
        env.start();self.addCleanup(env.stop)
        db=patch("production_knowledge_reader.production_snapshot",
            return_value=(json.dumps(CLAIM,sort_keys=True),))
        db.start();self.addCleanup(db.stop)
        net=patch.object(socket.socket,"connect",side_effect=AssertionError("Network forbidden in test"))
        net.start();self.addCleanup(net.stop)
        self.engine=ConversationIntelligenceEngine()

    def reply(self, q):
        with provider_budget(.05):
            return self.engine.answer(q,allow_inline_research=False)

    def assert_trace(self,q):
        reply=self.reply(q)
        self.assertTrue(traceable(reply,CLAIM),(reply.get("data_status"),reply.get("intent")))
        self.assertEqual(reply["data_status"],"VERIFIED")
        self.assertIn(URL,reply["knowledge_evidence"][0]["source_urls"])

    def test_plain_reference_stays_verified(self):
        self.assert_trace(QUESTION)

    def test_guide_context_is_not_part_of_heritage_subject(self):
        for prefix in ("Khách trong đoàn hỏi: ","Du khách hỏi: ","Khách hỏi: ",
                       "Câu hỏi của khách: ","Khach trong doan hoi: "):
            with self.subTest(prefix=prefix):
                self.assert_trace(prefix+QUESTION)

    def test_source_instruction_is_not_part_of_heritage_subject(self):
        for prefix in ("Vui lòng trả lời đúng trọng tâm và dẫn nguồn cho câu hỏi: ",
                       "Xin trả lời và dẫn nguồn cho câu hỏi: ",
                       "Trả lời và dẫn nguồn cho câu hỏi: "):
            with self.subTest(prefix=prefix):
                self.assert_trace(prefix+QUESTION)

    def test_envelope_does_not_erase_unknown_subject(self):
        for q in ("Khách trong đoàn hỏi: Chùa Thiên Mụ được UNESCO ghi danh Di sản thế giới năm nào?",
                  "Vui lòng trả lời đúng trọng tâm và dẫn nguồn cho câu hỏi: Chùa Thiên Mụ được UNESCO ghi danh Di sản thế giới năm nào?"):
            with self.subTest(q=q):
                self.assertFalse(traceable(self.reply(q),CLAIM))

    def test_envelope_cannot_bypass_stopped_specialist(self):
        q = "Có thể tìm hiểu cộng đồng dân cư ven biển nào ở Đà Nẵng?"
        url = "https://example.org/qa/coastal"
        row = dict(knowledge_id="qa:coastal:1",revision=1,entity="Đà Nẵng",entity_id="dst:da-nang",
            topic_id="topic:31",domain="PEOPLE",question=q,
            value="Ở Đà Nẵng, làng chài Mân Thái là nơi tìm hiểu nghề đánh bắt ven bờ.",
            status="VERIFIED",publication_authorized=True,
            publication_status="APPROVED_FOR_PUBLICATION",origin_candidate_ids=[1],sources=[url],
            provenance=[dict(url=url,source="QA fixture",status="VERIFIED",locator="fixture",
                             revision=1,topic_id="topic:31",entity_id="dst:da-nang")])
        with patch("production_knowledge_reader.production_snapshot",
                   return_value=(json.dumps(row,sort_keys=True),)):
            self.assertEqual(self.reply(q)["data_status"], "UNKNOWN")
            for prefix in ("Khách trong đoàn hỏi: ",
                           "Vui lòng trả lời đúng trọng tâm và dẫn nguồn cho câu hỏi: "):
                with self.subTest(prefix=prefix):
                    result = self.reply(prefix+q)
                    self.assertEqual(result["data_status"], "UNKNOWN")
                    self.assertFalse(result.get("knowledge_evidence"))

    def test_envelope_does_not_erase_extra_requirements(self):
        q="Khách hỏi: "+QUESTION+" Và năm xây dựng là năm nào?"
        result=self.reply(q)
        self.assertNotEqual(result.get("data_status"),"VERIFIED")
        self.assertFalse(traceable(result,CLAIM))

if __name__ == "__main__":
    unittest.main()
