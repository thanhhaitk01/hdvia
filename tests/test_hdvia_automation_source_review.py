import unittest
from unittest.mock import patch

import knowledge_layer as layer
from knowledge_claims import claim_source_urls, has_public_evidence


class SourceReview(unittest.TestCase):
    def setUp(self):
        self.a = dict(source="Fixture", locator="p1", url="https://example.org/a", revision=1)
        self.b = dict(self.a, url="https://example.org/b")
        self.row = dict(knowledge_id="fixture", entity_id="fixture", topic_id="overview",
                        entity="Fixture", status="VERIFIED", value="fixture fact",
                        sources=[self.a["url"], self.b["url"]], provenance=[self.a])

    def test_hold_at_either_level(self):
        self.assertTrue(has_public_evidence(self.row))
        for hold in (dict(publication_policy="REVIEW_BEFORE_PUBLISH"),
                     dict(publication_authorized=False), dict(review_only=True),
                     dict(curator_approved_for_publication=False)):
            self.assertFalse(has_public_evidence(dict(self.row, **hold)))
            self.assertFalse(has_public_evidence(dict(self.row, provenance=[dict(self.a, **hold)])))

    def test_hold_wins_ties_and_newer_revision(self):
        for revision in (1, 2):
            held = dict(self.a, revision=revision, review_only=True)
            for pair in ([self.a, held], [held, self.a]):
                row = dict(self.row, provenance=pair + [self.b])
                self.assertEqual(claim_source_urls(row), [self.b["url"]])
                with patch.object(layer, "_current_public_claims", return_value=[(row, True)]):
                    result = layer._load_verified_knowledge_revision.__wrapped__((0, 0))[0]
                self.assertEqual(result["sources"], [self.b["url"]])
                self.assertEqual(result["provenance"], [self.b])

    def test_only_pending_hit_does_not_reach_prose(self):
        hit = dict(self.row, source_type="verified_knowledge", summary="hidden", review_only=True)
        with patch.object(layer, "search_knowledge", return_value=[hit]):
            answer, _ = layer.answer_from_knowledge("fixture")
        self.assertNotIn("hidden", answer or "")
