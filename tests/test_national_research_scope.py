import unittest
from collections import Counter
from province_data import PROVINCE_CATALOG_CURRENT
from knowledge_recognition import taxonomy, deep_facets
from selfqa_feedback_loop import offline
from qa.national_research_scope import build_scope


class NationalResearchScopeTests(unittest.TestCase):
    def test_full_inventory_is_balanced_and_held(self):
        with offline():
            result = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
        self.assertEqual(result["scope_cells"], 10404)
        self.assertEqual(set(Counter(r["province_code"] for r in result["rows"]).values()), {306})
        self.assertEqual(set(Counter(r["topic_id"] for r in result["rows"]).values()), {34})
        self.assertEqual(result["external_calls"], 0)
        self.assertEqual(result["verified"], 0)
        self.assertEqual(result["score_delta"], 0)
        self.assertTrue(all(not r["source_read_authorized"] and not r["publication_authorized"]
                            and r["applicability"] == "NOT_ESTABLISHED" for r in result["rows"]))
        self.assertEqual(result["rows"], build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(),
                         deep_facets(), target="b"*40)["rows"])

    def test_missing_province_cannot_pass(self):
        bad = {**PROVINCE_CATALOG_CURRENT, "provinces": PROVINCE_CATALOG_CURRENT["provinces"][:-1]}
        with self.assertRaises(ValueError):
            build_scope(bad, taxonomy(), deep_facets(), target="a"*40)


    def test_routing_covers_every_cell_and_balances_provinces(self):
        from qa.national_research_scope import route_scope
        with offline():
            scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
            routed = route_scope(scope, cycle=0)
            next_batch = route_scope(scope, cycle=1)
        self.assertEqual(routed["routed_cells"], 10404)
        self.assertEqual(routed["selected_cases"], 34)
        self.assertEqual(routed["selected_provinces"], 34)
        self.assertEqual(routed["external_calls"], 0)
        self.assertEqual(routed["executed_research"], 0)
        self.assertTrue(all(not p["execution_authorized"] and not p["publication_authorized"]
                            for p in routed["plans"]))
        self.assertTrue({p["question_id"] for p in routed["plans"]}.isdisjoint(
                        {p["question_id"] for p in next_batch["plans"]}))

    def test_audit_does_not_inherit_parent_or_revoked_claims(self):
        from qa.national_research_scope import audit_existing_knowledge
        row = {"scope_id": "scope", "entity_id": "adm:01", "subject": "Thành phố Hà Nội",
               "topic_id": "topic:09/historical_settlement"}
        routing = {"target_sha": "a"*40, "rows": [row],
                   "publication_authorized": False, "executed_research": 0}
        recognition = lambda _: {"entities": [{"entity_id": "adm:01"}]}
        claim = {"knowledge_id": "k:1", "status": "VERIFIED", "revision": 1,
                 "entity_id": "adm:01", "topic_id": row["topic_id"],
                 "sources": ["https://example.org/history"],
                 "provenance": [{"source": "publisher", "locator": "section 1",
                                  "url": "https://example.org/history"}]}
        def state(claims, recog=recognition):
            return audit_existing_knowledge(routing, claims, recog)["rows"][0]["state"]
        self.assertEqual(state([claim]), "REVIEW_EXISTING_EXACT_CLAIMS")
        self.assertEqual(state([{**claim, "topic_id": "topic:09"}]), "NEEDS_RESEARCH")
        self.assertEqual(state([{**claim, "entity_id": "dst:ha-noi"}]), "NEEDS_RESEARCH")
        self.assertEqual(state([claim, {**claim, "revision": 2, "status": "REVOKED"}]), "NEEDS_RESEARCH")
        self.assertEqual(state([claim], lambda _: {"entities": []}), "HOLD_IDENTITY_REVIEW")

    def test_stage_batch_reopens_without_claims(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from qa.national_research_scope import audit_existing_knowledge, stage_review_batch, route_scope
        with offline(), TemporaryDirectory() as temp:
            scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
            routed = route_scope(scope, cycle=0)
            audit = audit_existing_knowledge(routed, [], lambda _: {"entities": []})
            staged = stage_review_batch(routed, audit, Path(temp))
        self.assertEqual(staged["staged_tasks"], 34)
        self.assertEqual(staged["reloaded_tasks"], 34)
        self.assertEqual(staged["duplicate_tasks"], 0)
        self.assertEqual(staged["executed_research"], 0)

if __name__ == "__main__":
    unittest.main()
