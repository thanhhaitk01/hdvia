import unittest
from scripts.beta3_phase1_answer_sample import gap_handoff,sample_answers

class Phase1AnswerSampleTests(unittest.TestCase):
    def test_handoff_deduplicates_entity_topic_not_prompt(self):
        base={"group":"knowledge","entity_id":"adm:01","topic_id":"topic:09","diagnostic":"TYPED_EVIDENCE_MISSING"}
        rows=[{**base,"case_id":"a"},{**base,"case_id":"b"},
              {**base,"case_id":"c","diagnostic":"TYPED_EVIDENCE_PRESENT"}]
        result=gap_handoff({"results":rows})
        self.assertEqual(result["unique_gaps"],1)
        self.assertEqual(result["records"][0]["case_ids"],["a","b"])
        self.assertEqual(result["records"][0]["target_phase"],2)
        self.assertFalse(result["published"])

    def test_answer_labels_are_not_independent_scores(self):
        class Engine:
            def answer(self,q):
                return {"ok":True,"answer":"QA response","data_status":"VERIFIED","sources":["QA"]}
        queue=[{"case_id":"a","question":"QA","group":"knowledge"},
               {"case_id":"b","question":"QA learning","group":"learning"}]
        result=sample_answers(queue,1,Engine())
        self.assertEqual(result["sampled"],1)
        self.assertEqual(result["groups"]["knowledge"],{"VERIFIED":1})
        self.assertIsNone(result["accuracy"])
        self.assertEqual(result["independent_reviewed"],0)

    def test_failures_are_reported_without_scoring(self):
        class Engine:
            def answer(self,q): raise RuntimeError("fixture")
        queue=[{"case_id":"a","question":"QA","group":"knowledge"}]
        result=sample_answers(queue,1,Engine())
        self.assertEqual(result["groups"]["knowledge"],{"ERROR":1})
        self.assertIsNone(result["accuracy"])
