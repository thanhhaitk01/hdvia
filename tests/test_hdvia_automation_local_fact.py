"""Contract checks for the two live misses. No production data or writes."""
import os
import unittest
from unittest.mock import Mock, patch

from answer_recovery import reviewed_local_fact


class LocalFactTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0", HDVIA_ANSWER_RECOVERY="1")
        env.start()
        self.addCleanup(env.stop)
        self.rec = {"purpose": "LOOKUP"}
        self.q = "Quốc dân Đại hội Tân Trào diễn ra vào thời gian nào?"
        url = "https://example.gov.vn/test"
        self.row = dict(question=self.q, entity="Tuyên Quang", entity_id="rec:b17486ba275f4c8d1038",
                        topic_id="topic:12", domain="HISTORY", knowledge_id="test:local",
                        value="Test fact", status="VERIFIED", revision=1, origin_candidate_ids=[1],
                        publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                        sources=[url], provenance=[dict(url=url, source="Test", locator="Section 1",
                                                        revision=1, status="VERIFIED")])

    def test_exact_and_alias(self):
        for q in (self.q, "Quốc dân Đại hội Tân Trào họp ngày nào?"):
            result = reviewed_local_fact(q, self.rec, lambda: [self.row])
            self.assertEqual(result["sources"], self.row["sources"])
            self.assertEqual(result["answer"], self.row["value"])

    def test_site_with_explicit_province(self):
        q = "Đền Thượng ở Phú Thọ nằm ở đâu?"
        row = dict(self.row, question=q, entity="Phú Thọ", entity_id="rec:073521106b76957a5fd3",
                   topic_id="topic:21", domain="CULTURE")
        rec = dict(self.rec, entities=[dict(entity_id=row["entity_id"], is_geographic=True)],
                   unresolved_specific=["đền"])
        for query in (q, "Đền Thượng tại Phú Thọ nằm ở đâu?"):
            self.assertEqual(reviewed_local_fact(query, rec, lambda: [row])["answer"], row["value"])

    def test_denials(self):
        for change in (dict(publication_authorized=False), dict(status="CANDIDATE"),
                       dict(topic_id="topic:21"), dict(entity_id="wrong"), dict(domain="WEATHER"), dict(provenance=[]),
                       dict(origin_candidate_ids=[]), dict(valid_to="2020-01-01"), dict(revision=0)):
            self.assertIsNone(reviewed_local_fact(self.q, self.rec, lambda: [dict(self.row, **change)]))
        self.assertIsNone(reviewed_local_fact(self.q, self.rec, lambda: [self.row, self.row]))
        self.assertIsNone(reviewed_local_fact(self.q, self.rec, lambda: []))

    def test_no_lookup_on_wrong_scope_or_stop(self):
        loader = Mock()
        for q in ("Đền Thượng nằm ở đâu?", "Đền Thượng ở Phú Thọ giá vé hôm nay?",
                  self.q + " Và thời tiết?", "Đền Thượng ở Lào Cai nằm ở đâu?"):
            self.assertIsNone(reviewed_local_fact(q, self.rec, loader))
        for change in (dict(ambiguities=["x"]), dict(purpose="COMPARE"),
                       dict(entities=[dict(entity_id="wrong")])):
            self.assertIsNone(reviewed_local_fact(self.q, dict(self.rec, **change), loader))
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            self.assertIsNone(reviewed_local_fact(self.q, self.rec, loader))
        loader.assert_not_called()

    def test_craft_scope_and_current_evidence(self):
        from answer_recovery import craft_village_scope, reviewed_craft_village
        from conversation_engine import ConversationIntelligenceEngine
        engine = ConversationIntelligenceEngine()
        row = dict(self.row, entity="Huế", entity_id="dst:hue", topic_id="topic:25",
                   domain="CULTURE", question="Giới thiệu về làng nghề ở Huế",
                   value="A và B là hai làng nổi tiếng với nghề làm nón lá. Cũng có nghề khác.")
        original = "Ở Huế, nếu khách hỏi làng nào nổi tiếng với nghề làm nón lá thì tôi nên kể tên làng nào?"
        for q in (original, "Làng nào nổi tiếng về nghề làm nón lá tại Huế?",
                  "Ở Huế, làng nào nổi tiếng với nghề làm nón lá?"):
            rec = engine.recognition(q)
            scope = craft_village_scope(q, rec)
            self.assertEqual(scope, ("dst:hue", "huế", "nón lá"))
            self.assertEqual(reviewed_craft_village(scope, lambda: [row])["sources"], row["sources"])
        for change in (dict(entity_id="other"), dict(domain="HISTORY"), dict(topic_id="overview"),
                       dict(publication_authorized=False), dict(status="REVOKED"), dict(provenance=[]),
                       dict(value="A không phải là làng nổi tiếng với nghề làm nón lá."),
                       dict(value="A là làng nổi tiếng với nghề làm nón lá sen.")):
            self.assertIsNone(reviewed_craft_village(scope, lambda: [dict(row, **change)]))
        self.assertIsNone(reviewed_craft_village(scope, lambda: [row, row]))
        for wrong in (q.replace("Huế", "Hà Nội"), q + " Giá vé?", q + " Và lịch sử?"):
            self.assertIsNone(craft_village_scope(wrong, rec))
        with patch("conversation_engine._published_cognition_enabled", return_value=True), \
                patch("conversation_engine.shared_knowledge_authority", return_value=True), \
                patch("knowledge_layer.load_typed_claims", return_value=(row,)) as loader:
            answer = engine._identity_scoped_answer(original, "CULTURE", ["CULTURE"], [])
            self.assertEqual(answer["answer"], row["value"])
            loader.return_value = ()
            self.assertEqual(engine._identity_scoped_answer(original, "CULTURE", ["CULTURE"], [])["data_status"], "UNKNOWN")
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            self.assertIsNone(craft_village_scope(original, rec))
