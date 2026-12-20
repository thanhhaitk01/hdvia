import unittest
from copy import deepcopy
import json
from selfqa_research_queue import digest
from qa.selfqa_cross_engine_source_review import reconcile_response_reviews

TARGET="candidate"
SHA="actual-trace"
QUESTION="Kiến trúc mẫu có điểm dễ hiểu sai?"

def fixture():
    cid=digest(json.dumps(["Điểm mẫu","ARCHITECTURE",QUESTION],ensure_ascii=False).encode())
    report={"target_sha":TARGET,"failures":[{"entity_name":"Điểm mẫu","expected_domain":"ARCHITECTURE","query":QUESTION}]}
    source={"target_sha":TARGET,"formal_acceptance":"LOCKED","verified":0,"published":0,
            "rows":[{"case_id":cid,"task_id":"research:1","subject":"Điểm mẫu",
                     "domain":"ARCHITECTURE","entity_id":"qa:point","lane":"STABLE_RESEARCH_REVIEW",
                     "verified":False,"publication_authorized":False}]}
    task={"task_id":"response-review:1","intent":"ARCHITECTURE","entity_ids":["qa:point"],
          "question":QUESTION,"focus":"MISCONCEPTION","state":"WAIT_HUMAN_REVIEW",
          "research_execution_authorized":False,"publication_authorized":False,"score_delta":0}
    depth={"target_sha":TARGET,"source_sha256":SHA,"policy":"DEPTH_DIAGNOSTICS_ONLY",
           "publication_authorized":False,"score_delta":0,
           "response_quality":{"policy":"RESPONSE_QUALITY_DIAGNOSTICS_ONLY","score_delta":0,
                               "verified":0,"published":0,"publication_authorized":False,
                               "review_tasks":[task]}}
    return report,source,depth

def run(inputs):
    return reconcile_response_reviews(*inputs,target=TARGET,actual_sha=SHA)

class UnifiedReviewTests(unittest.TestCase):
    def test_exact_match_deduplicated(self):
        inputs=fixture(); before=deepcopy(inputs)
        out=run(inputs)
        self.assertEqual(inputs,before)
        self.assertEqual(out["unique_review_units"],1)
        self.assertEqual(out["linked_response_tasks"],1)
        self.assertEqual(out["formal_assignments"][0]["response_reviews"][0]["task_id"],"response-review:1")
        self.assertEqual(out["formal_acceptance"],"LOCKED")
        self.assertFalse(out["execution_authorized"])
        self.assertEqual(out["score_delta"],0)
    def test_wrong_identity_preserved_as_standalone(self):
        inputs=fixture()
        inputs[2]["response_quality"]["review_tasks"][0]["entity_ids"]=["qa:wrong"]
        out=run(inputs)
        self.assertEqual(out["unique_review_units"],2)
        self.assertEqual(out["standalone_response_tasks"],1)
    def test_different_question_not_merged(self):
        inputs=fixture()
        inputs[2]["response_quality"]["review_tasks"][0]["question"]="Khác"
        self.assertEqual(run(inputs)["linked_response_tasks"],0)
    def test_mixed_revision_rejected(self):
        inputs=fixture();inputs[2]["target_sha"]="other"
        with self.assertRaises(ValueError): run(inputs)
    def test_mixed_trace_rejected(self):
        inputs=fixture();inputs[2]["source_sha256"]="other"
        with self.assertRaises(ValueError): run(inputs)
    def test_dropped_case_rejected(self):
        inputs=fixture();inputs[1]["rows"]=[]
        with self.assertRaises(ValueError): run(inputs)
    def test_unsafe_authorization_rejected(self):
        inputs=fixture();inputs[2]["response_quality"]["review_tasks"][0]["research_execution_authorized"]=True
        with self.assertRaises(ValueError): run(inputs)
    def test_duplicate_task_rejected(self):
        inputs=fixture();tasks=inputs[2]["response_quality"]["review_tasks"];tasks.append(deepcopy(tasks[0]))
        with self.assertRaises(ValueError): run(inputs)

if __name__=="__main__":
    unittest.main()
