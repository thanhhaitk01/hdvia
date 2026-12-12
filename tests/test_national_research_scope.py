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

if __name__ == "__main__":
    unittest.main()
