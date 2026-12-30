"""Offline acquisition checks with the real registry and simulated connectors."""
import unittest
from unittest.mock import patch

from adaptive_research_policy import order_sources
from source_independence_engine import SourceIndependenceEngine
from source_research_engine import SourceResearchEngine


class FactualProviderDiversityTests(unittest.TestCase):
    def collect(self, *, unavailable=None, missing=None, limit=2, **overrides):
        task = {"domain": "CULTURE", "entity": "Việt Nam", "question": "Ngôn ngữ của Việt Nam?",
                "adaptive_seen_families": ["rest_countries"], **overrides}
        engine = SourceResearchEngine()
        can_collect = engine.connector_manager.can_collect

        def respond(source, *args):
            if unavailable and source == "wikidata":
                return {"ok": False, "status_code": unavailable}
            return {"ok": True, "provider": source, "data": {}}

        with patch.object(engine.connector_manager, "can_collect",
                          side_effect=lambda source: source != missing and can_collect(source)), \
                patch.object(engine, "_call", side_effect=respond) as call, \
                patch("source_research_engine._resolve_coordinates", side_effect=AssertionError):
            result = engine.collect(task, limit=limit)
        self.assertLessEqual(call.call_count, limit)
        self.assertFalse(result["source_selection"]["publication_authorized"])
        self.assertTrue(all("claim_value" not in row for row in result["observations"]))
        return result, [c.args[0] for c in call.call_args_list]

    def test_seen_healthy_family_precedes_siblings_even_when_primary_works(self):
        result, calls = self.collect()
        self.assertEqual(calls, ["wikidata", "rest_countries"])
        self.assertEqual(result["source_selection"]["attempted_families"], ["rest_countries", "wikimedia"])

    def test_transient_failure_leaves_a_slot_for_an_independent_family(self):
        result, calls = self.collect(unavailable=502)
        self.assertEqual(calls, ["wikidata", "rest_countries"])
        self.assertEqual([o["source"] for o in result["observations"]], ["rest_countries"])
        self.assertFalse(SourceIndependenceEngine().assess(result["observations"])["independent_sources"])

    def test_absent_connector_does_not_crowd_out_an_independent_family(self):
        result, calls = self.collect(missing="wikidata")
        self.assertEqual(calls, ["wikipedia", "rest_countries"])
        self.assertIn({"source": "wikidata", "reason": "NO_CONNECTOR"}, result["skipped_sources"])

    def test_provider_refusal_blocks_all_siblings(self):
        result, calls = self.collect(unavailable=429, limit=4)
        self.assertEqual(calls, ["wikidata", "rest_countries"])
        self.assertEqual(result["blocked_source_families"], ["wikimedia"])

    def test_no_new_family_in_a_restricted_plan(self):
        allowed = ["wikidata", "wikipedia"]
        result, calls = self.collect(review_lane=True, review_source_allowlist=allowed)
        self.assertEqual(calls, allowed)
        self.assertEqual(result["source_selection"]["attempted_families"], ["wikimedia"])
        self.assertFalse(SourceIndependenceEngine().assess(result["observations"])["independent_sources"])

    def test_rounds_preserve_priorities_and_failed_publishers_stay_last(self):
        candidates = ["a1", "a2", "b1", "c1", "b2", "d1", "x"]
        task = {"adaptive_seen_families": ["a", "c"], "adaptive_failed_families": ["d"]}
        family = lambda key: key[0] if key != "x" else ""
        self.assertEqual(order_sources(task, candidates, family),
                         ["b1", "a1", "c1", "b2", "a2", "d1", "x"])
        for mode in ("review_lane", "catalog_reference_review"):
            self.assertEqual(order_sources({**task, mode: True}, candidates, family), candidates)
