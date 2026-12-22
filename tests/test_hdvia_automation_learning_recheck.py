import unittest
from unittest.mock import patch
from learning_recheck import introduction, traceable


class LearningRecheck(unittest.TestCase):
    def setUp(self):
        self.rec = dict(purpose="LOOKUP", entities=[dict(entity_id="dst:test")])
        self.q = "Giới thiệu về di tích A ở tỉnh B?"
        self.x = dict(question=self.q, entity_id="dst:test", entity="B", topic_id="topic:16",
                      knowledge_id="demo", revision=1, value="Test", origin_candidate_ids=[42],
                      publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION")
        for path, result in (("has_public_evidence", True), ("claim_source_urls", ["https://example.org/"])):
            mock = patch("learning_recheck." + path, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)

    def test_same_revision_and_source(self):
        for q in (self.q,"Kể về di tích A ở tỉnh B","Cho tôi biết về di tích A ở tỉnh B?"):
            out = introduction(q, self.rec, [self.x])
            self.assertTrue(traceable(out, self.x))
            self.assertFalse(traceable(out, dict(self.x, revision=2)))
            out["knowledge_evidence"][0]["source_urls"] = []
            self.assertFalse(traceable(out, self.x))

    def test_no_fallback(self):
        for q in ("Giá vé di tích A ở tỉnh B?", "Di tích A ở tỉnh C", "Di tích A ở tỉnh B hôm nay"):
            self.assertIsNone(introduction(q, self.rec, [self.x]))
        for rows in ([], [self.x, self.x], [dict(self.x, publication_authorized=False)],
                     [dict(self.x, entity_id="other")], [dict(self.x, publication_status="REVIEW_REQUIRED")]):
            self.assertIsNone(introduction(self.q, self.rec, rows))
        with patch("learning_recheck.has_public_evidence", return_value=False):
            self.assertIsNone(introduction(self.q, self.rec, [self.x]))
