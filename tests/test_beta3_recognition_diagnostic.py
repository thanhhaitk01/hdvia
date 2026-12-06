import unittest
from scripts.beta3_recognition_diagnostic import diagnose,UPSTREAM_COMMIT

class Phase1RecognitionDiagnosticTests(unittest.TestCase):
    def test_reference_and_recognition_results_remain_separate(self):
        ref={"metadata":{"upstream_commit":UPSTREAM_COMMIT,"validation_report":{"ok":True}},
             "communes":[{"ma_xa":"00001","ten":"Xã QA","ten_tinh":"Tỉnh QA"}]}
        base={"group":"recognition","candidate_subject_ids":["adm-commune:00001"],"question":"Xã QA thuộc Tỉnh QA"}
        queue=[{**base,"case_id":"a"},{**base,"case_id":"b","question":"Xã khác thuộc Tỉnh khác"},
               {**base,"case_id":"c","candidate_subject_ids":["adm-commune:00002"]}]
        result=diagnose(queue,ref,lambda q:{"status":"RECOGNIZED","entities":[{"entity_type":"COMMUNE","entity_id":"adm-commune:00001"}]})
        self.assertEqual(result["counts"],{"MATCH":1,"REFERENCE_SCOPE_MISMATCH":1,"REFERENCE_MISSING":1})
        self.assertIsNone(result["official_accuracy"])
        self.assertEqual(result["independent_reviewed"],0)

    def test_ambiguity_is_not_a_match(self):
        ref={"metadata":{"upstream_commit":UPSTREAM_COMMIT,"validation_report":{"ok":True}},
             "communes":[{"ma_xa":"00001","ten":"Xã QA","ten_tinh":"Tỉnh QA"}]}
        q=[{"case_id":"a","group":"recognition","candidate_subject_ids":["adm-commune:00001"],"question":"Xã QA thuộc Tỉnh QA"}]
        result=diagnose(q,ref,lambda q:{"status":"AMBIGUOUS","entities":[{"entity_type":"COMMUNE","entity_id":"adm-commune:00001"}]})
        self.assertEqual(result["counts"],{"AMBIGUOUS":1})
        self.assertEqual(result["match_rate"],0)
        ref["metadata"]["upstream_commit"]="wrong"
        with self.assertRaises(ValueError):diagnose(q,ref)
