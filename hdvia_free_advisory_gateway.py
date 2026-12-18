"""Free-only advisory gateway for approved public-method consultation.

No live calls by default. No unrestricted prompts, tools, paid fallback, training,
production database migration or changes to the legacy user-facing AI gateway.
Account tier and terms must be attested by an authorized operator; application
caps alone cannot guarantee provider-side billing. Persistent quotas use a
dedicated ledger, not Vercel's ephemeral filesystem.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import sqlite3
import urllib.request
import urllib.error

from hdvia_advisory_learning import GEMINI_PROMPT
from hdvia_automation_control import digest, require, read_json

POLICY_VERSION="free-advisory-v1"
# Limits are conservative HDVIA policy, not advertised provider entitlements.
PROVIDERS={
 "gemini":{"model":"gemini-3.8-flash","daily":10,"key":"GEMINI_API_KEY",
    "endpoint":"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent","tier":"FREE"},
 "openrouter":{"model":"openrouter/free","daily":20,"key":"OPENROUTER_API_KEY",
    "endpoint":"https://openrouter.ai/api/v1/chat/completions","tier":"FREE_ONLY"},
 "groq":{"model":"qwen/qwen3.8-27b","daily":30,"key":"GROQ_API_KEY",
    "endpoint":"https://api.groq.com/openai/v1/chat/completions","tier":"FREE"},
 "cloudflare":{"model":"@cf/meta/llama-3.1-8b-instruct-fp8","daily":10,"key":"CLOUDFLARE_AI_TOKEN",
    "endpoint":"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/meta/llama-3.1-8b-instruct-fp8","tier":"WORKERS_FREE"},
}
MAX_GLOBAL_DAILY=40
MAX_OUTPUT=256
MAX_RESPONSE_BYTES=128_000
# Only versioned, code-owned prompts. No user/profile/claim data or fetched instructions.
PROMPTS={
 "PUBLIC_SOURCE_METHOD":GEMINI_PROMPT,
 "EVIDENCE_REVIEW_METHOD":"In Vietnamese, suggest three general criteria for evaluating source independence, date and locality in public tourism research. Do not supply specific facts or private information.",
 "QUALITY_REVIEW_METHOD":"In Vietnamese, suggest three general non-sensitive methods to evaluate factual accuracy and detect contradictions in public tourism information. Return suggestions only.",
}
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):
    return None

def utcnow(): return datetime.now(timezone.utc)

def authorization(provider,now):
    p=PROVIDERS[provider]
    if os.getenv("HDVIA_FREE_ADVISORY_ENABLED","0")!="1" or os.getenv("HDVIA_AUTOMATION_STOP","0")!="0":
        return "DISABLED"
    prefix="HDVIA_"+provider.upper()+"_"
    if os.getenv(prefix+"TIER")!=p["tier"] or os.getenv(prefix+"TERMS_APPROVED")!="1" or os.getenv(prefix+"BILLING_DISABLED")!="1":
        return "ACCOUNT_FREE_TIER_NOT_ATTESTED"
    if provider=="gemini" and (os.getenv("HDVIA_GEMINI_MODEL","").strip()!=p["model"] or os.getenv("HDVIA_GEMINI_APPROVED_MODEL","").strip()!=p["model"]):
        return "MODEL_NOT_APPROVED"
    try: until=datetime.fromisoformat(os.getenv(prefix+"REVIEW_UNTIL",""))
    except ValueError:return "REVIEW_EXPIRED"
    if until.tzinfo is None or not now<until<=now+timedelta(days=7):
        return "REVIEW_EXPIRED"
    if not os.getenv(p["key"],"").strip():return "NOT_CONFIGURED"
    if provider=="cloudflare" and not re.fullmatch(r"[a-fA-F0-9]{32}",os.getenv("CLOUDFLARE_ACCOUNT_ID","")):
        return "NOT_CONFIGURED"
    return "READY"

class QuotaLedger:
    """Dedicated SQLite ledger for a persistent, single shared worker volume.

    Transactions serialize concurrent processes. Failed attempts still count.
    A failed or interrupted call is never silently retried. Vercel and ephemeral
    CI cannot perform live calls through this class. Production multi-instance
    storage integration is a separate, unverified release gate.
    """
    def __init__(self,path):
        self.path=Path(path)
        require(str(path)!=":memory:","persistent ledger required")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(str(self.path),timeout=10,isolation_level=None)
        self.db.execute("PRAGMA busy_timeout=10000")
        self.db.execute("""CREATE TABLE IF NOT EXISTS advisory_attempt(
          request_id TEXT NOT NULL, provider TEXT NOT NULL, day TEXT NOT NULL,
          status TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(request_id,provider))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS advisory_stop(
          provider TEXT PRIMARY KEY, reason TEXT NOT NULL)""")
    def close(self): self.db.close()
    def reserve(self,request_id,provider,now):
        day=now.date().isoformat()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.db.execute("SELECT 1 FROM advisory_stop WHERE provider IN (?,?)",(provider,"*")).fetchone():
                result="CIRCUIT_OPEN"
            elif self.db.execute("SELECT 1 FROM advisory_attempt WHERE request_id=? AND provider=?",(request_id,provider)).fetchone():
                result="ALREADY_ATTEMPTED"
            elif self.db.execute("SELECT count(*) FROM advisory_attempt WHERE day=?",(day,)).fetchone()[0]>=MAX_GLOBAL_DAILY:
                result="GLOBAL_DAILY_LIMIT"
            elif self.db.execute("SELECT count(*) FROM advisory_attempt WHERE day=? AND provider=?",(day,provider)).fetchone()[0]>=PROVIDERS[provider]["daily"]:
                result="PROVIDER_DAILY_LIMIT"
            else:
                self.db.execute("INSERT INTO advisory_attempt VALUES(?,?,?,?,?)",(request_id,provider,day,"RESERVED",now.isoformat()))
                result="RESERVED"
            self.db.commit()
            return result
        except BaseException:
            self.db.rollback()
            raise
    def finish(self,request_id,provider,status,stop=False):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            require(self.db.execute("UPDATE advisory_attempt SET status=? WHERE request_id=? AND provider=? AND status='RESERVED'",(status,request_id,provider)).rowcount==1,"missing reservation")
            if stop:self.db.execute("INSERT OR IGNORE INTO advisory_stop VALUES(?,?)",(provider,status))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

def request_body(provider,method):
    require(provider in PROVIDERS and method in PROMPTS,"unsupported advisory route")
    if provider=="gemini":
        return {"contents":[{"role":"user","parts":[{"text":PROMPTS[method]}]}],
                "generationConfig":{"temperature":0.1,"maxOutputTokens":MAX_OUTPUT,
                                    "thinkingConfig":{"thinkingLevel":"LOW"},"candidateCount":1}}
    body={"model":PROVIDERS[provider]["model"],"messages":[{"role":"user","content":PROMPTS[method]}],
          "temperature":0.1,"max_tokens":MAX_OUTPUT,"stream":False}
    if provider=="openrouter":
        body["provider"]={"max_price":{"prompt":0,"completion":0,"request":0,"image":0},
                          "allow_fallbacks":False,"data_collection":"deny"}
    elif provider=="groq":
        body.pop("max_tokens");body["max_completion_tokens"]=MAX_OUTPUT
        body["service_tier"]="on_demand"
    elif provider=="cloudflare":
        body.pop("model");body.pop("stream")
    return body

def zero(value):
    try:return Decimal(str(value)).is_finite() and Decimal(str(value))==0
    except (InvalidOperation,ValueError,TypeError):return False

def send(provider,body):
    p=PROVIDERS[provider]
    url=p["endpoint"].format(account=os.getenv("CLOUDFLARE_ACCOUNT_ID",""))
    key=os.environ[p["key"]].strip()
    headers={"Content-Type":"application/json","Accept":"application/json"}
    if provider=="gemini": headers["x-goog-api-key"]=key
    else: headers["Authorization"]="Bearer "+key
    req=urllib.request.Request(url,data=json.dumps(body).encode("utf8"),method="POST",headers=headers)
    # No redirects, retries, user-controlled endpoints, or secret-bearing URLs.
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as response:
        raw=response.read(MAX_RESPONSE_BYTES+1)
    require(len(raw)<=MAX_RESPONSE_BYTES,"response size")
    return json.loads(raw)

def result_shape(provider,data):
    require(isinstance(data,dict) and not data.get("error"),"invalid response")
    if provider=="openrouter":
        usage=data.get("usage") or {}
        # Fail closed if the cost is unknown or nonzero. This is post-call
        # detection in addition to request max_price and the free-only account.
        require("cost" in usage and zero(usage["cost"]),"cost not confirmed zero")
    if provider=="gemini":
        candidates=data.get("candidates") or []
        require(isinstance(candidates,list) and len(candidates)==1,"invalid Gemini candidates")
        candidate=candidates[0]
        require(candidate.get("finishReason")=="STOP","incomplete or blocked Gemini advice")
        parts=(candidate.get("content") or {}).get("parts") or []
        require(isinstance(parts,list) and all(isinstance(p,dict) and set(p)<= {"text","thought","thoughtSignature"} and isinstance(p.get("text"),str) for p in parts),"invalid Gemini response parts")
        text="\n".join(p["text"] for p in parts if p.get("thought") is not True)
    elif provider=="cloudflare":
        require(data.get("success") is True,"cloudflare error")
        text=data["result"]["response"]
    else:
        text=data["choices"][0]["message"]["content"]
    require(isinstance(text,str) and 0<len(text)<=6000,"invalid advice")
    return text

def consult(provider,method,ledger,*,now=None,transport=None):
    require(provider in PROVIDERS and method in PROMPTS,"unsupported advisory route")
    now=now or utcnow()
    require(now.tzinfo is not None,"timezone required")
    now=now.astimezone(timezone.utc)
    # Deterministic method identity; no duplicate calls on subsequent cycles.
    rid=digest([POLICY_VERSION,provider,method])
    def output(status,**extra):
        return {"request_id":rid,"provider":provider,"model":PROVIDERS[provider]["model"],"status":status,
                "advice_is_evidence":False,"publication_authorized":False,"automatic_rollout":False,**extra}
    state=authorization(provider,now)
    if state!="READY":return output(state,external_ai_calls=0)
    # Do not accidentally run live from disposable serverless or CI runners.
    # A real operator must configure a dedicated persistent mount.
    if transport is None:
        root=os.getenv("HDVIA_FREE_ADVISORY_PERSISTENT_ROOT","")
        if not root or os.getenv("VERCEL") or os.getenv("GITHUB_ACTIONS") or not Path(root).is_dir():
            return output("DURABLE_RUNTIME_REQUIRED",external_ai_calls=0)
        if ledger.path.resolve().parent!=Path(root).resolve():
            return output("DURABLE_RUNTIME_REQUIRED",external_ai_calls=0)
    state=ledger.reserve(rid,provider,now)
    if state!="RESERVED":return output(state,external_ai_calls=0)
    try:
        data=(transport or send)(provider,request_body(provider,method))
        text=result_shape(provider,data)
    except Exception:
        ledger.finish(rid,provider,"PROVIDER_ERROR_OR_COST_UNKNOWN",stop=True)
        return output("PROVIDER_ERROR_OR_COST_UNKNOWN",external_ai_calls=1)
    candidate=output("CANDIDATE_ADVICE",external_ai_calls=1,advice=text)
    try:
        # The atomic review sink is exercised only with injected test transport.
        # This does not enable live calls through PostgreSQL or Vercel.
        if transport is not None and callable(getattr(ledger,"finish_candidate",None)):
            ledger.finish_candidate(rid,provider,candidate)
        else:
            ledger.finish(rid,provider,"CANDIDATE_ADVICE")
    except Exception:
        # The provider may already have been called. Never retry automatically
        # or expose advice when completion could not be confirmed.
        return output("ADVICE_PERSISTENCE_UNCONFIRMED",external_ai_calls=1)
    return candidate

def plan_free_advice(advisory):
    require(advisory.get("schema")=="hdvia-advisory-learning-v1" and advisory.get("formal_acceptance")=="LOCKED" and advisory.get("external_ai_calls")==0 and advisory.get("verified_facts")==0 and advisory.get("published_facts")==0 and advisory.get("production_write") is False,"invalid advisory input")
    counts=advisory.get("request_counts",{})
    require(isinstance(counts,dict) and all(type(x) is int and 0<=x<=1360 for x in counts.values()),"bad request count")
    methods=[]
    if counts.get("GEMINI",0):methods.append("PUBLIC_SOURCE_METHOD")
    if counts.get("AUTHORITATIVE_SOURCE",0):methods.append("EVIDENCE_REVIEW_METHOD")
    if counts.get("INTERNAL_QA",0):methods.append("QUALITY_REVIEW_METHOD")
    # One specialist per general method, not per cell. No paid or automatic fallback.
    order={"PUBLIC_SOURCE_METHOD":"gemini","EVIDENCE_REVIEW_METHOD":"groq","QUALITY_REVIEW_METHOD":"cloudflare"}
    return {"schema":POLICY_VERSION,"state":"PLANNED_ONLY","daily_caps":{k:v["daily"] for k,v in PROVIDERS.items()},
            "global_daily_cap":MAX_GLOBAL_DAILY,"max_output_tokens":MAX_OUTPUT,
            "tasks":[{"request_id":digest([POLICY_VERSION,order[m],m]),"provider":order[m],"method":m,"status":"WAITING_FREE_TIER_ATTESTATION_AND_DURABLE_RUNTIME"} for m in methods],
            "external_ai_calls":0,"verified_facts":0,"publication_authorized":False,"automatic_rollout":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--advisory",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();require(a.advisory.resolve()!=a.output.resolve(),"distinct output required")
    result=plan_free_advice(read_json(a.advisory))
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":main()
