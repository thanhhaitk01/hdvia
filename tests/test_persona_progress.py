import unittest
from qa.persona_progress import select_run,previous_entries,REPO,BRANCH,WORKFLOW
class PersonaProgressTests(unittest.TestCase):
    def test_select_only_successful_ancestor(self):
        sha="a"*40
        good={"id":1,"head_sha":sha,"head_branch":BRANCH,"head_repository":{"full_name":REPO},
              "repository":{"full_name":REPO},"event":"pull_request","conclusion":"success",
              "run_attempt":1,"path":WORKFLOW,"run_number":5}
        bad=[dict(good,id=2,head_sha="b"*40,run_number=6),
             dict(good,id=3,run_attempt=2,run_number=6),
             dict(good,id=4,head_repository={"full_name":"other/repo"},run_number=6),
             dict(good,id=5,run_number=8)]
        self.assertEqual(select_run(bad+[good],[sha],8),good)
        self.assertIsNone(select_run(bad,[sha],8))
    def test_bootstrap_exact_bank_only(self):
        case={"case_id":"one","question":"Lịch sử Huế","domain":"HISTORY","role":"GUIDE",
              "scope":"PROVINCE","province_code":"46"}
        row={**case,"entity_id":"adm:46","status":"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW"}
        doc={"target_sha":"a"*40,"run_number":5,"policy":"BOUNDED_LIVE_REFERENCE_RESEARCH_ONLY",
             "production_writes":0,"published_claims":0,
             "cases":[row,dict(row,case_id="untrusted",question="Untrusted text")]}
        out=previous_entries(doc,{"one":case},"a"*40,5,100)
        self.assertEqual(set(out),{"one"})
        self.assertEqual(out["one"]["research_run_id"],100)
        self.assertFalse(out["one"]["publication_authorized"])
        self.assertFalse(out["one"]["contract_pass"])
        with self.assertRaises(ValueError):
            previous_entries(doc,{"one":case},"b"*40,5,100)
    def test_reject_impossible_lineage(self):
        case={"case_id":"one","question":"Lịch sử Huế","domain":"HISTORY","role":"GUIDE",
              "scope":"PROVINCE","province_code":"46"}
        row={**case,"entity_id":"adm:46","last_research_run_number":6,
             "research_run_id":100,"last_retest_run_number":6}
        doc={"target_sha":"a"*40,"run_number":5,"policy":"BOUNDED_LIVE_REFERENCE_RESEARCH_ONLY",
             "production_writes":0,"published_claims":0,
             "progress":{"policy":"RESEARCH_PROGRESS_ONLY","entries":[row]}}
        with self.assertRaises(ValueError):
            previous_entries(doc,{"one":case},"a"*40,5,100)
if __name__=="__main__":
    unittest.main()
