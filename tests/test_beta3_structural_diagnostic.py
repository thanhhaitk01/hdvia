import unittest
from scripts.beta3_structural_diagnostic import diagnose

class StructuralDiagnosticTests(unittest.TestCase):
    def test_cognition_presence_is_not_accuracy(self):
        q={"case_id":"qa:1","group":"cognition","question":"QA","candidate_subject_ids":["a"],"candidate_topic_ids":["topic:09"]}
        r=lambda _:{"status":"RECOGNIZED","entities":[{"entity_id":"a"}],"topics":["topic:09","topic:18"]}
        result=diagnose([q],r)
        self.assertEqual(result["groups"],{"cognition":{"TOPIC_PRESENT":1}})
        self.assertEqual(result["results"][0]["extra_topics"],["topic:18"])
        self.assertIsNone(result["official_accuracy"])

    def test_comparison_requires_both_subjects_and_exact_topic(self):
        q={"case_id":"qa:2","group":"synthesis","question":"QA","candidate_subject_ids":["a","b"],"candidate_topic_ids":["topic:09"]}
        r=lambda _:{"status":"RECOGNIZED","entities":[{"entity_id":"a"},{"entity_id":"b"}],"topics":["topic:09"]}
        p=lambda *args:{"action":"COMPARE","jobs":[{"entity":{"entity_id":"a"},"facet":"topic:09"}]}
        result=diagnose([q],r,p)
        self.assertEqual(result["groups"],{"synthesis":{"PLAN_SCOPE_MISMATCH":1}})
        self.assertEqual(result["results"][0]["missing_pairs"],[("b","topic:09")])

    def test_missing_plan_and_guide_constraints_are_separate(self):
        q={"case_id":"qa:3","group":"guide","question":"Thuyết minh 15 phút tại điểm","candidate_subject_ids":["a"],"candidate_topic_ids":["topic:09"]}
        r=lambda _:{"status":"RECOGNIZED","entities":[{"entity_id":"a"}],"topics":["topic:09"]}
        self.assertEqual(diagnose([q],r,lambda *args:None)["groups"],{"guide":{"NO_TYPED_PLAN":1}})
        p=lambda *args:{"action":"GUIDE_SCRIPT","duration_minutes":5,"guide_mode":"ON_SITE","jobs":[{"entity":{"entity_id":"a"},"facet":"topic:09"}]}
        self.assertEqual(diagnose([q],r,p)["groups"],{"guide":{"GUIDE_CONSTRAINT_MISMATCH":1}})
