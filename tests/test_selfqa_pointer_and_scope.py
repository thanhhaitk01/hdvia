"""Offline regressions for source-pointer preservation and claim scope holds."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from qa.selfqa_manual_candidate_import import merge_review_pointers
from knowledge_promotion_engine import KnowledgePromotionEngine
from knowledge_claims import claim_source_urls, has_public_evidence


class PointerReviewTests(unittest.TestCase):
    def test_fixture_inventory_and_preserved_metadata(self):
        fixture = json.loads(Path("qa/fixtures/selfqa_candidate_review_2026_12_11.json").read_text())
        pointers = [p for row in fixture["claims"] for p in merge_review_pointers(row).values()]
        self.assertEqual(len(pointers), 37)
        tourism = [p for p in pointers if p['url'] == 'https://vietnam.travel/things-to-do/weather-and-climate-vietnam/']
        self.assertEqual(len(tourism), 6)
        self.assertTrue(all(p['access'] == 'FULL_TEXT' and not p['publication_approved'] for p in tourism))
        self.assertEqual(sum(not p["publisher"] for p in pointers), 0)
        self.assertEqual(sum(len(p["observations"]) - 1 for p in pointers), 7)
        self.assertTrue(all(p["support_locators"] and not p["publication_approved"] for p in pointers))
        self.assertTrue(all(p["evidence_status"] == "UNVERIFIED_POINTER" for p in pointers))
        p = next(p for p in pointers if "baochinhphu.vn/da-nang-sau" in p["url"])
        self.assertEqual(p["publisher"], "Báo Chính phủ")
        self.assertEqual(len(p["support_locators"]), 2)
        institute = next(p for p in pointers if "isos.gov.vn/" in p["url"])
        law = next(p for p in pointers if "m.thuvienphapluat.vn/" in p["url"] and "40091" in p["url"])
        self.assertEqual(institute["publisher"], "Viện Khoa học tổ chức nhà nước và Lao động")
        self.assertEqual(law["publisher"], "Thư Viện Pháp Luật")
        for item in (institute, law):
            self.assertIsNone(item["observations"][0]["publisher"])
            self.assertFalse(item["metadata_conflict"])
            self.assertFalse(item["publication_approved"])
        self.assertEqual(law["access"], "SEARCH_EXCERPT_ONLY")

    def test_conflicting_metadata_stays_held(self):
        url = "https://example.invalid/source"
        p = merge_review_pointers({
            "previous_sources": [{"url": url, "publisher": "A", "access": "FULL_TEXT", "support": "L1"}],
            "rechecked_sources": [{"url": url, "publisher": "B", "access": "SEARCH_EXCERPT", "support": "L2"}],
        })[url]
        self.assertIsNone(p["publisher"])
        self.assertTrue(p["metadata_conflict"])
        self.assertEqual(p["access"], "HOLD_ACCESS_REVIEW")
        self.assertEqual(p["support_locators"], ["L1", "L2"])
        self.assertFalse(p["publication_approved"])


class PromotionScopeTests(unittest.TestCase):
    def setUp(self):
        self.task = {"entity_id": "qa:place", "entity": "Fixture", "question": "Fixture question",
                     "domain": "HISTORY", "topic_id": "topic:09", "related_entity_id": "qa:related"}
        self.evidence = {"status": "VERIFIED", "selected": {"value": "Fixture value"},
                         "evidence": [{"source": "QA", "url": "https://example.invalid/source", "locator": "L1"}]}

    def test_file_scope_conflicts_keep_existing_and_same_scope_replay(self):
        with tempfile.TemporaryDirectory() as tmp, patch("knowledge_promotion_engine.postgres_enabled", return_value=False):
            p = KnowledgePromotionEngine(tmp)
            first = p.promote(self.task, self.evidence)
            self.assertTrue(first["promoted"])
            self.assertEqual(first["record"]["related_entity_id"], "qa:related")
            original = p.path.read_bytes()
            for change in ({"topic_id": "topic:10"}, {"domain": "CULTURE"},
                           {"related_entity_id": "qa:other"}, {"related_entity_id": None},
                           {"topic_id": None}):
                with self.subTest(change=change):
                    out = p.promote({**self.task, **change}, self.evidence)
                    self.assertEqual(out["reason"], "HELD_SCOPE_CONFLICT")
                    self.assertEqual(p.path.read_bytes(), original)
            self.assertEqual(p.promote(self.task, self.evidence)["reason"], "ALREADY_CURRENT")

    def test_postgres_scope_conflict_before_append(self):
        with tempfile.TemporaryDirectory() as tmp, patch("knowledge_promotion_engine.postgres_enabled", return_value=False):
            p = KnowledgePromotionEngine(tmp)
            previous = p.promote(self.task, self.evidence)["record"]
        ledger = Mock()
        ledger.current.return_value = previous
        with patch("knowledge_promotion_engine.postgres_enabled", return_value=True), patch(
                "knowledge_promotion_engine.configured_postgres", return_value=ledger):
            out = p.promote({**self.task, "topic_id": "topic:10"}, self.evidence)
        self.assertEqual(out["reason"], "HELD_SCOPE_CONFLICT")
        ledger.append.assert_not_called()

    def test_legacy_topic_enrichment_and_revocation(self):
        with tempfile.TemporaryDirectory() as tmp, patch("knowledge_promotion_engine.postgres_enabled", return_value=False):
            p = KnowledgePromotionEngine(tmp)
            task = {**self.task, "related_entity_id": None}
            first = p.promote({**task, "topic_id": None}, self.evidence)["record"]
            second = p.promote(task, self.evidence)["record"]
            self.assertEqual(first["knowledge_id"], second["knowledge_id"])
            self.assertEqual(second["revision"], 2)
            with p.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({**second, "status": "REVOKED", "revision": 3}) + "\n")
            self.assertEqual(p.promote(task, self.evidence)["reason"], "REVOKED_REQUIRES_REVIEW")

    def test_related_claim_requires_exact_related_provenance(self):
        with tempfile.TemporaryDirectory() as tmp, patch("knowledge_promotion_engine.postgres_enabled", return_value=False):
            p = KnowledgePromotionEngine(tmp)
            initial = p.promote(self.task, self.evidence)["record"]
            self.assertEqual(initial["publication_status"], "AWAITING_SCOPE_REVIEW")
            self.assertFalse(has_public_evidence(initial))
            for other in ("qa:wrong", "qa:related"):
                evidence = {**self.evidence, "evidence": [
                    {**self.evidence["evidence"][0], "related_entity_id": other}]}
                before = p.path.read_bytes()
                result = p.promote(self.task, evidence)
                if other == "qa:wrong":
                    self.assertFalse(result["promoted"])
                    self.assertEqual(result["reason"], "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW")
                    self.assertEqual(result["hold_detail"], "OBSERVATION_TASK_SCOPE_MISMATCH")
                    self.assertEqual(result["field"], "related_entity_id")
                    self.assertEqual(p.path.read_bytes(), before)
                else:
                    self.assertTrue(result["promoted"])
                    row = result["record"]
                    self.assertTrue(has_public_evidence(row))
                    self.assertEqual(row["publication_status"], "APPROVED_FOR_PUBLICATION")
                    self.assertEqual(row["revision"], 2)

    def test_general_claim_does_not_reuse_related_provenance(self):
        with tempfile.TemporaryDirectory() as tmp, patch("knowledge_promotion_engine.postgres_enabled", return_value=False):
            task = {**self.task, "related_entity_id": None}
            evidence = {**self.evidence, "evidence": [
                {**self.evidence["evidence"][0], "related_entity_id": "qa:related"}]}
            promoter = KnowledgePromotionEngine(tmp)
            result = promoter.promote(task, evidence)
            self.assertFalse(result["promoted"])
            self.assertEqual(result["reason"], "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW")
            self.assertEqual(result["hold_detail"], "OBSERVATION_TASK_SCOPE_MISMATCH")
            self.assertEqual(result["field"], "related_entity_id")
            self.assertFalse(promoter.path.exists())

class RelatedIdentityReviewTests(unittest.TestCase):
    def test_only_exact_distinct_unambiguous_alias_is_candidate(self):
        from qa.selfqa_candidate_facet_review import exact_related_candidate
        recognized = {"status": "RECOGNIZED", "entities": [
            {"entity_id": "qa:related", "recognition_status": "CATALOG"}],
            "ambiguities": [], "unresolved_specific": []}
        self.assertEqual(exact_related_candidate(recognized, ["qa:related"], "qa:subject"), "qa:related")
        for ids, subject in (([], "qa:subject"), (["qa:other"], "qa:subject"),
                             (["qa:related", "qa:other"], "qa:subject"), (["qa:related"], "qa:related")):
            with self.subTest(ids=ids, subject=subject):
                self.assertIsNone(exact_related_candidate(recognized, ids, subject))

    def test_pending_ambiguous_or_partial_recognition_is_held(self):
        from qa.selfqa_candidate_facet_review import exact_related_candidate
        good = {"status": "RECOGNIZED", "entities": [
            {"entity_id": "qa:related", "recognition_status": "CATALOG"}],
            "ambiguities": [], "unresolved_specific": []}
        for variant in ({**good, "ambiguities": ["ambiguous"]},
                        {**good, "unresolved_specific": ["partial"]},
                        {**good, "status": "PARTIAL"},
                        {**good, "entities": [{"entity_id": "qa:related",
                          "recognition_status": "PENDING_OFFICIAL_RECONCILIATION"}]}):
            self.assertIsNone(exact_related_candidate(variant, ["qa:related"], "qa:subject"))
