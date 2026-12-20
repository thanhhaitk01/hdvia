import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from hdvia_free_advisory_gateway import (PROVIDERS,QuotaLedger,consult,request_body,plan_free_advice,authorization,MAX_GLOBAL_DAILY,MAX_OUTPUT)

NOW=datetime(2026,12,7,8,tzinfo=timezone.utc)
METHOD="PUBLIC_SOURCE_METHOD"
def env(provider="openrouter"):
    p=PROVIDERS[provider];prefix="HDVIA_"+provider.upper()+"_"
    return {"HDVIA_FREE_ADVISORY_ENABLED":"1",prefix+"TIER":p["tier"],prefix+"TERMS_APPROVED":"1",prefix+"BILLING_DISABLED":"1",prefix+"REVIEW_UNTIL":(NOW+timedelta(days=2)).isoformat(),p["key"]:"test-not-a-real-key","CLOUDFLARE_ACCOUNT_ID":"a"*32,"HDVIA_GEMINI_MODEL":"gemini-3.8-flash","HDVIA_GEMINI_APPROVED_MODEL":"gemini-3.8-flash"}
def fake(provider,body):
    return {"choices":[{"message":{"content":"Candidate methods only."}}],"usage":{"cost":0}}
class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"quota.sqlite";self.ledger=QuotaLedger(self.path)
    def tearDown(self):
        self.ledger.close();self.tmp.cleanup()
    def test_disabled_even_with_key(self):
        with patch.dict(os.environ,{"OPENROUTER_API_KEY":"fake"},clear=True):
            self.assertEqual(consult("openrouter",METHOD,self.ledger,now=NOW,transport=fake)["status"],"DISABLED")
        e=env();e["HDVIA_OPENROUTER_BILLING_DISABLED"]="0"
        with patch.dict(os.environ,e,clear=True):
            self.assertEqual(authorization("openrouter",NOW),"ACCOUNT_FREE_TIER_NOT_ATTESTED")
        e=env();e["HDVIA_OPENROUTER_REVIEW_UNTIL"]=NOW.isoformat()
        with patch.dict(os.environ,e,clear=True):
            self.assertEqual(authorization("openrouter",NOW),"REVIEW_EXPIRED")
    def test_free_only_and_no_retry(self):
        with patch.dict(os.environ,env(),clear=True):
            a=consult("openrouter",METHOD,self.ledger,now=NOW,transport=fake)
            self.assertEqual(a["status"],"CANDIDATE_ADVICE")
            self.assertFalse(a["advice_is_evidence"])
            self.assertEqual(consult("openrouter",METHOD,self.ledger,now=NOW,transport=fake)["status"],"ALREADY_ATTEMPTED")
        b=request_body("openrouter",METHOD)
        self.assertEqual(b["model"],"openrouter/free")
        self.assertTrue(all(v==0 for v in b["provider"]["max_price"].values()))
        self.assertFalse(b["provider"]["allow_fallbacks"])
        self.assertEqual(b["max_tokens"],MAX_OUTPUT)
        with self.assertRaises(ValueError):request_body("openai",METHOD)
        with self.assertRaises(ValueError):request_body("groq","arbitrary user prompt")
    def test_paid_or_unknown_cost_stops_provider(self):
        with patch.dict(os.environ,env(),clear=True):
            def paid(p,b):return {"choices":[{"message":{"content":"advice"}}],"usage":{"cost":0.01}}
            r=consult("openrouter",METHOD,self.ledger,now=NOW,transport=paid)
            self.assertEqual(r["status"],"PROVIDER_ERROR_OR_COST_UNKNOWN")
            self.assertNotIn("advice",r)
            self.assertEqual(consult("openrouter","QUALITY_REVIEW_METHOD",self.ledger,now=NOW,transport=fake)["status"],"CIRCUIT_OPEN")
    def test_caps_persist_and_reset_day(self):
        for i in range(20):self.assertEqual(self.ledger.reserve("or"+str(i),"openrouter",NOW),"RESERVED")
        self.assertEqual(self.ledger.reserve("over","openrouter",NOW),"PROVIDER_DAILY_LIMIT")
        for i in range(20):self.assertEqual(self.ledger.reserve("g"+str(i),"groq",NOW),"RESERVED")
        self.assertEqual(self.ledger.reserve("over","cloudflare",NOW),"GLOBAL_DAILY_LIMIT")
        self.ledger.close();self.ledger=QuotaLedger(self.path)
        self.assertEqual(self.ledger.reserve("over","cloudflare",NOW),"GLOBAL_DAILY_LIMIT")
        self.assertEqual(self.ledger.reserve("over","cloudflare",NOW+timedelta(days=1)),"RESERVED")
        self.assertEqual(self.ledger.reserve("or0","openrouter",NOW+timedelta(days=1)),"ALREADY_ATTEMPTED")
    def test_concurrent_cap(self):
        def attempt(i):
            l=QuotaLedger(self.path)
            try:return l.reserve("c"+str(i),"cloudflare",NOW)
            finally:l.close()
        with ThreadPoolExecutor(max_workers=8) as pool:r=list(pool.map(attempt,range(30)))
        self.assertEqual(r.count("RESERVED"),10)
        self.assertEqual(r.count("PROVIDER_DAILY_LIMIT"),20)
    def test_live_runtime_requires_durable_volume(self):
        with patch.dict(os.environ,{**env(),"VERCEL":"1","HDVIA_FREE_ADVISORY_PERSISTENT_ROOT":self.tmp.name},clear=True):
            self.assertEqual(consult("openrouter",METHOD,self.ledger,now=NOW)["status"],"DURABLE_RUNTIME_REQUIRED")
    def test_provider_adapters(self):
        self.assertEqual(request_body("groq",METHOD)["model"],"qwen/qwen3.8-27b")
        self.assertEqual(request_body("groq",METHOD)["max_completion_tokens"],MAX_OUTPUT)
        self.assertNotIn("model",request_body("cloudflare",METHOD))
        with patch.dict(os.environ,env("cloudflare"),clear=True):
            r=consult("cloudflare",METHOD,self.ledger,now=NOW,transport=lambda p,b:{"success":True,"result":{"response":"Candidate method"}})
            self.assertEqual(r["status"],"CANDIDATE_ADVICE")
        with patch.dict(os.environ,env("groq"),clear=True):
            r=consult("groq",METHOD,self.ledger,now=NOW,transport=fake)
            self.assertEqual(r["status"],"CANDIDATE_ADVICE")
    def test_gemini_advisory_free_gate_and_no_retry(self):
        def response(provider,body):
            self.assertEqual(provider,"gemini")
            self.assertEqual(body["generationConfig"]["maxOutputTokens"],MAX_OUTPUT)
            self.assertNotIn("tools",body)
            self.assertEqual(body["generationConfig"]["thinkingConfig"],{"thinkingLevel":"LOW"})
            self.assertEqual(PROVIDERS["gemini"]["model"],"gemini-3.8-flash")
            return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"Candidate method"}]}}]}
        with patch.dict(os.environ,env("gemini"),clear=True):
            first=consult("gemini",METHOD,self.ledger,now=NOW,transport=response)
            self.assertEqual(first["status"],"CANDIDATE_ADVICE")
            self.assertFalse(first["advice_is_evidence"])
            self.assertFalse(first["publication_authorized"])
            self.assertEqual(consult("gemini",METHOD,self.ledger,now=NOW,transport=response)["status"],"ALREADY_ATTEMPTED")
        e=env("gemini");e["HDVIA_GEMINI_BILLING_DISABLED"]="0"
        with patch.dict(os.environ,e,clear=True):
            self.assertEqual(authorization("gemini",NOW),"ACCOUNT_FREE_TIER_NOT_ATTESTED")
    def test_gemini_model_mismatch_blocks_call(self):
        for key in ("HDVIA_GEMINI_MODEL","HDVIA_GEMINI_APPROVED_MODEL"):
            e=env("gemini");e[key]="gemini-2.5-flash-lite"
            with patch.dict(os.environ,e,clear=True):
                result=consult("gemini",METHOD,self.ledger,now=NOW,transport=lambda *_:self.fail("Unexpected provider call"))
                self.assertEqual(result["status"],"MODEL_NOT_APPROVED")
                self.assertEqual(result["external_ai_calls"],0)
    def test_gemini_incomplete_response_stops_provider(self):
        with patch.dict(os.environ,env("gemini"),clear=True):
            r=consult("gemini",METHOD,self.ledger,now=NOW,transport=lambda p,b:{"candidates":[{"finishReason":"MAX_TOKENS","content":{"parts":[{"text":"Incomplete"}]}}]})
            self.assertEqual(r["status"],"PROVIDER_ERROR_OR_COST_UNKNOWN")
            self.assertNotIn("advice",r)
            self.assertEqual(consult("gemini","QUALITY_REVIEW_METHOD",self.ledger,now=NOW,transport=fake)["status"],"CIRCUIT_OPEN")
    def test_plan_real_scope_shape(self):
        r={"schema":"hdvia-advisory-learning-v1","formal_acceptance":"LOCKED","external_ai_calls":0,"verified_facts":0,"published_facts":0,"production_write":False,"request_counts":{"AUTHORITATIVE_SOURCE":947,"INTERNAL_QA":413,"GEMINI":1}}
        a=plan_free_advice(r)
        self.assertEqual(len(a["tasks"]),3)
        self.assertEqual(next(t["provider"] for t in a["tasks"] if t["method"]=="PUBLIC_SOURCE_METHOD"),"gemini")
        self.assertEqual(a["global_daily_cap"],MAX_GLOBAL_DAILY)
        self.assertEqual(a["external_ai_calls"],0)
        self.assertFalse(a["publication_authorized"])
        with self.assertRaises(ValueError):plan_free_advice({**r,"verified_facts":1})
if __name__=="__main__":unittest.main()
