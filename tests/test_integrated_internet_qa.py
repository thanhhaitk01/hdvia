import unittest
from qa.integrated_internet_qa import choose,MAX_CASES,MAX_HTTP_CALLS,LiveTransport
from qa.rotating_knowledge_qa import pool

class IntegratedInternetQATests(unittest.TestCase):
    def test_bank_selection_is_balanced_and_no_repeat(self):
        rows=pool()
        self.assertEqual(len(rows),1200)
        selected=choose(rows,{})
        self.assertEqual(len(selected),MAX_CASES)
        self.assertEqual(len({r["domain"] for r in selected}),MAX_CASES)
        self.assertEqual(sum(r["role"]=="GUIDE" for r in selected),3)
        seen={r["case_id"]:{} for r in selected}
        self.assertFalse(set(seen)&{r["case_id"] for r in choose(rows,seen)})
    def test_all_bank_cases_can_be_selected_without_offline_answers(self):
        rows=pool();seen={}
        while True:
            selected=choose(rows,seen)
            if not selected:break
            seen.update({r["case_id"]:{} for r in selected})
        self.assertEqual(len(seen),1200)
    def test_retest_exact_unresolved_cases_and_nature_routing(self):
        from source_registry import source_keys_for
        rows=pool()
        selected=choose(rows,{})
        seen={r["case_id"]:{"contract_pass":i==0} for i,r in enumerate(selected)}
        retest=choose(rows,seen,retest_unresolved=True)
        self.assertEqual({r["case_id"] for r in retest},{k for k,v in seen.items() if not v["contract_pass"]})
        for domain in ("NATURE","RELIGION","DESTINATION","EVENT"):
            self.assertTrue(source_keys_for(domain))
        self.assertIn("wikipedia",source_keys_for("NATURE"))
    def test_transport_cap_and_refusal(self):
        # Unit-test the safety gate only, not a live question or provider success.
        class P:
            base_url="https://vi.wikipedia.org"
            name="wikipedia"
        def refusal(*a,**kw):
            self.assertEqual(kw["max_attempts"],1)
            self.assertFalse(kw["follow_redirects"])
            return {"ok":False,"status_code":429,"failure_class":"RATE_LIMIT"}
        t=LiveTransport(refusal)
        self.assertFalse(t.get(P())["ok"])
        self.assertTrue(t.stopped)
        self.assertEqual(t.get(P())["failure_class"],"QA_SCOPE_HOLD")
        self.assertEqual(len(t.calls),1)
        t=LiveTransport(refusal);t.calls=[{}]*MAX_HTTP_CALLS
        self.assertEqual(t.get(P())["failure_class"],"QA_SCOPE_HOLD")
if __name__=="__main__":
    unittest.main()
