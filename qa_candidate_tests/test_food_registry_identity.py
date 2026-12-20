"""Verify the actual name registry without loading historical claims."""
import unittest
from unittest.mock import patch

from knowledge_recognition import recognize
from knowledge_cognition import plan_query, synthesize


class FoodRegistryIdentityTests(unittest.TestCase):
    def check_food(self, query, primary, expected_topics=None, action="LOOKUP"):
        match = recognize(query)
        self.assertEqual(match["status"], "RECOGNIZED", query)
        self.assertEqual(len(match["entities"]), 1, query)
        subject = match["entities"][0]
        self.assertEqual(subject["entity_id"], "food:mi-quang")
        self.assertEqual(subject["entity_type"], "FOOD")
        self.assertFalse(subject["is_geographic"])
        self.assertEqual(subject["recognition_status"], "NAME_REFERENCE")
        self.assertFalse(subject.get("province") or subject.get("catalog"))
        plan = plan_query(query, match, primary, typed_view=(set(), {}))
        self.assertIsNotNone(plan, query)
        self.assertEqual(plan["action"], action)
        if expected_topics is not None:
            self.assertEqual(set(plan["topics"]), set(expected_topics))
        self.assertTrue(plan["jobs"])
        self.assertTrue(all(j["entity"]["entity_id"] == "food:mi-quang"
                            for j in plan["jobs"]))
        return plan

    def test_preparation_and_origin_have_separate_exact_facets(self):
        for spelling, preparation, origin in (
            ("mì Quảng", "Cách làm", "Nguồn gốc"),
            ("Mỳ Quảng", "Cách làm", "Nguồn gốc"),
            ("mi quang", "cach lam", "nguon goc"),
            ("my quang", "cach lam", "nguon goc"),
        ):
            for prefix, facet in ((preparation, "topic:26/food_preparation"),
                                  (origin, "topic:26/origin")):
                with self.subTest(spelling=spelling, facet=facet):
                    plan = self.check_food(f"{prefix} {spelling}", "FOOD", [facet])
                    self.assertTrue(all(j["strict"] for j in plan["jobs"]))
                    self.check_missing_evidence(plan)
        plan = self.check_food("Nguồn gốc và cách làm mì Quảng", "FOOD",
                               ["topic:26/origin", "topic:26/food_preparation"])
        self.assertTrue(all(j["strict"] for j in plan["jobs"]))
        self.check_missing_evidence(plan)

    def check_missing_evidence(self, plan):
        # An empty claim view cannot turn recognition into verified knowledge.
        with patch("knowledge_cognition._typed_index", return_value=(set(), {})):
            response = synthesize(plan)
        self.assertEqual(response["data_status"], "UNKNOWN")
        self.assertFalse(response.get("knowledge_evidence"))
        self.assertFalse(response["cognition"]["complete"])

    def test_guide_keeps_food_subject_and_missing_evidence(self):
        plan = self.check_food("Thuyết minh về mì Quảng", "GUIDE_SCRIPT",
                               action="GUIDE_SCRIPT")
        self.check_missing_evidence(plan)

    def test_existing_food_registration_preserved(self):
        match = recognize("Nguồn gốc bún bò Huế")
        self.assertEqual([(e["entity_id"], e["entity_type"]) for e in match["entities"]],
                         [("food:bun-bo-hue", "FOOD")])
        plan = plan_query("Nguồn gốc bún bò Huế", match, "FOOD", typed_view=(set(), {}))
        self.assertEqual(plan["topics"], ["topic:26/origin"])


if __name__ == "__main__":
    unittest.main()
