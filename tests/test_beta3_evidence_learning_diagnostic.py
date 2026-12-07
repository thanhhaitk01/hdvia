import unittest
from scripts.beta3_evidence_learning_diagnostic import diagnose

class Phase1EvidenceLearningDiagnosticTests(unittest.TestCase):
    def test_exact_evidence_and_learning_are_separate(self):
        base={"candidate_subject_ids":["adm:01"],"candidate_topic_ids":["topic:09"]}
        queue=[{**base,"case_id":"a","group":"knowledge"},{**base,"case_id":"b","group":"learning"}]
        claim={"entity_id":"adm:01","topic_id":"topic:09","status":"VERIFIED","value":"QA fixture","sources":["https://example.invalid/qa"],"provenance":[{"source":"QA fixture"}]}
        report=diagnose(queue,[claim])
        self.assertEqual(report["groups"]["knowledge"],{"TYPED_EVIDENCE_PRESENT":1})
        self.assertEqual(report["groups"]["learning"],{"GAP_POLICY_MATCH":1})
        self.assertIsNone(report["official_accuracy"])
        self.assertEqual(diagnose(queue,[{**claim,"status":"REVOKED"}])["groups"]["knowledge"],{"TYPED_EVIDENCE_MISSING":1})
        self.assertEqual(diagnose(queue,[{**claim,"entity_id":"adm:02"}])["groups"]["knowledge"],{"TYPED_EVIDENCE_MISSING":1})

    def test_unsupported_learning_topic_is_visible(self):
        from autonomous_learning_loop import TYPED_DOMAINS
        unsupported=next("topic:"+str(i).zfill(2) for i in range(1,41) if "topic:"+str(i).zfill(2) not in TYPED_DOMAINS)
        q={"case_id":"a","group":"learning","candidate_subject_ids":["adm:01"],"candidate_topic_ids":[unsupported]}
        self.assertEqual(diagnose([q],[])["groups"]["learning"],{"TOPIC_NOT_SUPPORTED_BY_TYPED_LEARNING":1})
