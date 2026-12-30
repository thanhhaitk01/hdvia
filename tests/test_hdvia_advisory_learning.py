import pytest
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from phase2_v23_handoff import cycle
from hdvia_advisory_learning import build_advisory,compare_trial,route,GEMINI_PROMPT

SCOPE=json.loads((Path(__file__).resolve().parents[1]/"qa/phase2-v23-handoff-scope.json").read_text())
class Provider:
    def get(self,*a,**kw):return {"ok":True,"data":{"query":{"search":[]}}}

class AdvisoryTests(unittest.TestCase):
    @pytest.mark.usefixtures("model_research_stop")
    def test_full_scope_and_grouped_gemini(self):
        with TemporaryDirectory() as d:
            r=cycle(SCOPE,Path(d)/"checkpoint.json",Provider())
            a=build_advisory(SCOPE,r)
            self.assertEqual(a["measurement"],{"depth_without_leads":251})
            self.assertEqual(a["request_counts"],{"INTERNAL_DATA_OWNER":696,"AUTHORITATIVE_SOURCE":947,"INTERNAL_QA":413,"GEMINI":251})
            self.assertEqual(len(a["grouped_gemini_requests"]),1)
            g=a["grouped_gemini_requests"][0]
            self.assertEqual(g["prompt"],GEMINI_PROMPT)
            self.assertEqual(g["max_provider_calls"],1)
            self.assertEqual(g["state"],"WAITING_APPROVED_BUDGET")
            self.assertEqual(a["external_ai_calls"],0)
            self.assertEqual(a,build_advisory(SCOPE,r))
    def test_report_tampering_rejected(self):
        with TemporaryDirectory() as d:
            r=cycle(SCOPE,Path(d)/"checkpoint.json",Provider(),max_calls=2)
            for key,value in (("publication_authorized",True),("verified_facts",1),("scope_hash","bad")):
                changed={**r,key:value}
                with self.assertRaises(ValueError):build_advisory(SCOPE,changed)
            changed=copy.deepcopy(r);changed["tasks"][0]["question"]="changed"
            with self.assertRaises(ValueError):build_advisory(SCOPE,changed)
    def test_privileged_and_conflict_routing(self):
        self.assertEqual(route("PRIVILEGED_ACTION")["channel"],"ADMIN")
        self.assertEqual(route("EVIDENCE_CONFLICT")["channel"],"AUTHORITATIVE_SOURCE")
        self.assertFalse(route("EVIDENCE_CONFLICT")["advice_is_evidence"])
        with self.assertRaises(ValueError):route("AUTO_DEPLOY")
    def test_paired_improvement_no_rollout(self):
        a=[{"case_id":str(i),"reviewed":True,"fact_match":True,"scope_match":True,
            "independent_evidence":i!=0,"safety_pass":True,"provider_calls":2} for i in range(10)]
        b=copy.deepcopy(a);b[0]["independent_evidence"]=True
        self.assertEqual(compare_trial(a,b)["decision"],"PROPOSE_FOR_REVIEW")
        self.assertFalse(compare_trial(a,b)["automatic_rollout"])
        b[1]["scope_match"]=False
        self.assertEqual(compare_trial(a,b)["decision"],"KEEP_EXISTING_METHOD")
        b=copy.deepcopy(a);b[0]["safety_pass"]=False
        self.assertEqual(compare_trial(a,b)["decision"],"KEEP_EXISTING_METHOD")
        b=copy.deepcopy(a);b[0]["reviewed"]=False
        with self.assertRaises(ValueError):compare_trial(a,b)
        with self.assertRaises(ValueError):compare_trial(a,a[:-1])
if __name__=="__main__":unittest.main()
