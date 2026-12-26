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
