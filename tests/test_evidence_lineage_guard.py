"""Synthetic cases: input verification precedes retrieval and publication."""
import itertools
import unittest
from datetime import datetime, timezone
from unittest.mock import patch, Mock

from evidence_engine import EvidenceEngine
from source_independence_engine import SourceIndependenceEngine

NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)


def row(source, source_url, **fields):
    return dict(source=source, source_url=source_url, entity_id="qa:sample", domain="HISTORY",
                question="Dữ kiện mẫu?", value="Dữ kiện mẫu.", confidence=.95, **fields)


class EvidenceLineageGuardTests(unittest.TestCase):
    def test_national_synthetic_matrix(self):
        engine = EvidenceEngine()
        variants = {
            "independent": ("https://other.invalid/doc", {}, "VERIFIED"),
            "identical": ("https://example.invalid/doc", {}, "CANDIDATE"),
            "fragment_alias": ("https://EXAMPLE.invalid:443/doc#page=2", {}, "CANDIDATE"),
            "planned": ("https://other.invalid/doc", {"valid_from": "2099-01-01"}, "UNVERIFIED"),
            "malformed": ("https://other.invalid/doc", {"valid_from": "bad-date"}, "UNVERIFIED"),
            "expired": ("https://other.invalid/doc", {"valid_to": "2020-01-01"}, "UNVERIFIED"),
            "distinct_query": ("https://example.invalid/doc?version=2", {}, "VERIFIED"),
        }
        for i in range(34):
            for variant, (url, fields, expected) in variants.items():
                rows = [row("wikipedia", "https://example.invalid/doc", **fields),
                        row("rest_countries", url, **fields)]
                for r in rows:
                    r["entity_id"] = f"qa:province-{i}"
                with self.subTest(province=i, variant=variant):
                    result = engine.assess(rows, "HISTORY", now=NOW)
                    self.assertEqual(result["status"], expected)
                    if variant in {"identical", "fragment_alias"}:
                        self.assertEqual(result["source_families"], 1)
                        self.assertEqual(result["correlated_family_count"], 1)
                    if variant in {"planned", "malformed", "expired"}:
                        self.assertEqual(result["comparable_observation_count"], 0)
                        self.assertEqual(result["temporal_rejected_observation_count"], 2)
                        eligible, rejected = engine.partition_task_observations(
                            {"entity_id": f"qa:province-{i}", "domain": "HISTORY"}, rows, now=NOW)
                        self.assertFalse(eligible)
                        self.assertEqual(len(rejected), 2)

    def test_transitive_document_aliases_and_order_invariance(self):
        rows = [row("wikipedia", "https://example.invalid/a"),
                row("rest_countries", "https://example.invalid/a", url="https://example.invalid/b"),
                row("open_meteo", "https://example.invalid/b")]
        for ordering in itertools.permutations(rows):
            result = SourceIndependenceEngine().assess(ordering)
            self.assertEqual(result["registered_source_family_count"], 3)
            self.assertEqual(result["independent_source_families"], 1)
            self.assertEqual(result["correlated_family_count"], 2)

    def test_provider_family_policy_and_conflict_preserved(self):
        engine = EvidenceEngine()
        rows = [row("wikipedia", "https://example.invalid/a"),
                row("wikidata", "https://other.invalid/b")]
        self.assertEqual(engine.assess(rows, "HISTORY", now=NOW)["status"], "CANDIDATE")
        rows[1]["source"] = "rest_countries"
        rows[1]["value"] = "Khác dữ kiện."
        self.assertEqual(engine.assess(rows, "HISTORY", now=NOW)["status"], "CONFLICT")
        rows[1]["source"] = "unregistered_provider"
        self.assertEqual(engine.assess(rows, "HISTORY", now=NOW)["status"], "CANDIDATE")

    def test_recovery_targets_correlated_documents_and_temporal_scope(self):
        from adaptive_research_engine import AdaptiveResearchEngine
        engine = EvidenceEngine()
        adaptive = AdaptiveResearchEngine()
        task = {"entity_id": "qa:sample", "entity": "Điểm mẫu", "domain": "HISTORY",
                "question": "Dữ kiện mẫu?", "task_id": "qa:task"}
        same = engine.assess(
            [row("wikipedia", "https://example.invalid/doc"),
             row("rest_countries", "https://example.invalid/doc")], "HISTORY", now=NOW)
        child = adaptive.followups(task, same, max_questions=1)[0]
        self.assertIn("tài liệu trùng", child["question"])
        self.assertEqual(set(child["adaptive_seen_families"]), set(same["source_family_names"]))
        timed = {"status": "UNVERIFIED", "evidence_grade": "TASK_EVIDENCE_REJECTED",
                 "task_scope_rejections": {"PLANNED": 2}}
        child = adaptive.followups({**task, "review_only": True, "publication_authorized": False},
                                   timed, max_questions=1)[0]
        self.assertIn("hiệu lực", child["question"])
        self.assertTrue(child["review_only"])
        self.assertFalse(child["publication_authorized"])
        supervised = adaptive.next_questions({**task, "catalog_reference_review": True}, timed)
        self.assertEqual(supervised[0], adaptive.DOMAIN_QUESTIONS["HISTORY"][0])

    def test_pipeline_never_calls_publish_or_sync_on_rejected_evidence(self):
        from internet_acquisition_pipeline import run
        from validation_brain import ValidationBrain
        task = {"entity_id": "qa:sample", "entity": "Điểm mẫu", "domain": "HISTORY",
                "question": "Dữ kiện mẫu?"}
        promoter, bus, sync = Mock(), Mock(), Mock()
        for rows in (
            [row("wikipedia", "https://example.invalid/doc"),
             row("rest_countries", "https://example.invalid/doc#p2")],
            [row("wikipedia", "https://example.invalid/doc", valid_from="2099-01-01"),
             row("rest_countries", "https://other.invalid/doc", valid_from="2099-01-01")],
        ):
            collector = Mock()
            collector.collect.return_value = {"observations": rows, "sources": []}
            # Only synthetic stubs; the process STOP environment stays enabled.
            with patch("research_task_admission.research_stopped", return_value=False), \
                 patch("official_authority_review.review_task", return_value={}):
                result = run(task, collector, ValidationBrain(), EvidenceEngine(), promoter, bus, sync)
            self.assertNotEqual(result["evidence"]["status"], "VERIFIED")
            self.assertFalse(result["promotion"]["promoted"])
            self.assertEqual(result["events"], [])
        promoter.promote.assert_not_called()
        bus.publish.assert_not_called()
        sync.sync.assert_not_called()


if __name__ == "__main__":
    unittest.main()
