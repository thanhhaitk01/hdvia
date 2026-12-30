"""Synthetic provenance observations. No fetching or publication."""
from copy import deepcopy
from itertools import permutations
import unittest

from knowledge_claims import claim_source_urls
from source_independence_engine import SourceIndependenceEngine


PAGE = "https://archive.invalid/Record"


class SourceTrackingIdentityTests(unittest.TestCase):
    def assess_pair(self, left, right):
        return SourceIndependenceEngine().assess([
            {"source": "wikidata", "url": left},
            {"source": "openverse", "source_url": right},
        ])

    def test_tracking_variants_cannot_supply_a_second_vote(self):
        for alias in (
            "?utm_source=mail&utm_medium=list&utm_campaign=may",
            "?utm_term=one&utm_content=two&utm_id=42",
            "?fbclid=ad&gclid=one&gclid=two",
            "?%75tm_source=mail&UTM_CAMPAIGN=may#p3",
        ):
            with self.subTest(alias=alias):
                result = self.assess_pair(PAGE, PAGE + alias)
                self.assertEqual(result["registered_source_family_count"], 2)
                self.assertEqual(result["independent_source_families"], 1)
                self.assertFalse(result["independent_sources"])

    def test_interspersed_tracking_preserves_original_evidence(self):
        original = PAGE + "?id=4&lang=vi&id=5#intro"
        shared = "https://ARCHIVE.invalid:443/Record?utm_medium=x&id=4&gclid=y&lang=vi&id=5#body"
        rows = [{"source": "wikidata", "url": original, "locator": "A"},
                {"source": "openverse", "source_url": shared, "locator": "B"}]
        snapshot = deepcopy(rows)
        self.assertFalse(SourceIndependenceEngine().assess(rows)["independent_sources"])
        self.assertEqual(rows, snapshot)
        # A correlation key cannot stand in for an exact, authorized citation.
        claim = {"sources": [original], "provenance": [rows[1]]}
        self.assertEqual(claim_source_urls(claim), [])
        claim["sources"] = [shared]
        self.assertEqual(claim_source_urls(claim), [shared])
        rows[1]["review_only"] = True
        self.assertEqual(claim_source_urls(claim), [])

    def test_document_selectors_do_not_collapse(self):
        for left, right in (
            ("?id=1&utm_medium=a", "?id=2"),
            ("?oldid=4", "?oldid=5"),
            ("?id=1&id=2", "?id=2&id=1"),
            ("?id=", "?id"),
            ("?ref=4", "?ref=5"),
            ("?utm_custom=1", "?utm_custom=2"),
            ("?id=4%26utm_source=x", "?id=4"),
            ("?q=a+b", "?q=a%20b"),
            ("?q=1", "?Q=1"),
            ("?id=2", "/?id=2"),
        ):
            with self.subTest(left=left, right=right):
                self.assertTrue(self.assess_pair(PAGE + left, PAGE + right)["independent_sources"])
        self.assertTrue(self.assess_pair(PAGE, PAGE.lower())["independent_sources"])

    def test_tracking_and_whole_document_reprint_form_one_cluster(self):
        rows = [
            {"source": "wikipedia", "source_url": PAGE + "?id=9&fbclid=click"},
            {"source": "openverse", "url": PAGE + "?id=9", "raw_document_sha256": "A" * 64},
            {"source": "openstreetmap", "url": "https://mirror.invalid/story",
             "value": {"raw_document_sha256": "a" * 64}},
        ]
        for order in permutations(rows):
            result = SourceIndependenceEngine().assess(order)
            self.assertEqual(result["registered_source_family_count"], 3)
            self.assertEqual(result["independent_source_families"], 1)

    def test_unregistered_metadata_does_not_join_eligible_documents(self):
        rows = [
            {"source": "wikipedia", "url": PAGE + "?id=1"},
            {"source": "openverse", "url": PAGE + "?id=2"},
            {"source": "not_registered", "url": PAGE + "?id=1&fbclid=x",
             "source_url": PAGE + "?id=2&fbclid=x", "source_family": "openverse"},
        ]
        result = SourceIndependenceEngine().assess(rows)
        self.assertEqual(result["ignored_source_count"], 1)
        self.assertEqual(result["independent_source_families"], 2)
