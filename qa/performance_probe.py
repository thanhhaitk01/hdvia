"""Bounded release performance diagnostics. Run ONLY inside isolated CI.

Measure real Flask handlers and intent routing, using synthetic users and local
SQLite. External sockets are blocked, so results are not production/SLA
evidence; degraded responses are counted separately from usable responses.
"""
from __future__ import annotations
import concurrent.futures
import json
import math
import os
from pathlib import Path
import socket
import statistics
import threading
import time
from collections import Counter
from unittest.mock import patch

BLOCKED=Counter()
LOCK=threading.Lock()
def deny(*args,**kwargs):
    with LOCK: BLOCKED["attempts"]+=1
    raise OSError("Outbound network disabled for isolated performance QA")

QUERIES=[
    ("destination","Giới thiệu Hội An",3.0),
    ("history","Lịch sử Cố đô Huế",3.0),
    ("food","Ẩm thực Đà Nẵng",3.0),
    ("guide_script","Viết bài thuyết minh về Văn Miếu Quốc Tử Giám",10.0),
    ("itinerary","Lập hành trình 3 ngày: Ngày 1 Huế; Ngày 2 Đà Nẵng; Ngày 3 Hội An",15.0),
]
def stats(times):
    ordered=sorted(times)
    if not ordered:return {}
    return {"n":len(times),"p50_ms":round(statistics.median(times)*1000,2),
            "p95_ms":round(ordered[math.ceil(.95*len(times))-1]*1000,2),
            "max_ms":round(max(times)*1000,2)}

def measure(fn,repeat=3,target=None):
    times=[];outcomes=Counter();errors=Counter()
    for _ in range(repeat):
        start=time.perf_counter()
        try:
            status=fn()
            outcomes[status]+=1
        except Exception as exc:
            outcomes["ERROR"]+=1;errors[type(exc).__name__]+=1
        times.append(time.perf_counter()-start)
    return {**stats(times),"outcomes":dict(outcomes),"error_types":dict(errors),
            "target_ms":None if target is None else target*1000,
            "target_met":None if target is None else (outcomes["OK"]==repeat and max(times)<=target)}

def run():
    assert os.getenv("GITHUB_ACTIONS")=="true","CI only"
    assert os.getenv("HDVIA_PERFORMANCE_ISOLATED")=="1","explicit isolated run required"
    for k in ("VERCEL","NEON_DATABASE_URL","NEON_POSTGRES_URL","NEON_DATABASE_URL_UNPOOLED","DATABASE_URL","POSTGRES_URL","POSTGRES_PRISMA_URL","SUPABASE_DB_URL","GEMINI_API_KEY","OPENAI_API_KEY","HDVIA_OPENAI_COMPAT_API_KEY","OPENROUTER_API_KEY","GROQ_API_KEY","CLOUDFLARE_AI_TOKEN"):
        assert not os.getenv(k),f"unexpected live configuration: {k}"
    # Network guard covers DNS, TCP and UDP. Never target hdvia.vn or any provider.
    with patch.object(socket.socket,"connect",deny),patch.object(socket.socket,"connect_ex",deny),patch.object(socket.socket,"sendto",deny),patch.object(socket,"getaddrinfo",deny):
        start=time.perf_counter()
        import app as hd
        import conversation_engine
        boot=time.perf_counter()-start
        # Use only the fresh CI runner's local test database, no external connection.
        assert str(hd.DB).startswith("/tmp/hdvia/")
        hd.init_db()
        c=hd.db()
        cur=c.execute("INSERT INTO users(name,phone,email,password_hash,role,trust_level,status,created_at,session_version) VALUES(?,?,?,?,?,?,?,?,?)",
                      ("Synthetic QA","","performance-qa@example.invalid","","USER","L1","ACTIVE",hd.now(),1))
        uid=cur.lastrowid;c.commit();c.close()
        def client():
            cl=hd.app.test_client()
            with cl.session_transaction() as sess:
                sess["uid"]=uid;sess["session_version"]=1
            return cl
        def get(route):
            with client() as cl:
                r=cl.get(route)
                return "OK" if r.status_code==200 and len(r.data)>0 else "HTTP_"+str(r.status_code)
        engine=conversation_engine.ConversationIntelligenceEngine()
        def route(q):
            return "OK" if engine.detect_intents(q) else "EMPTY_INTENT"
        import hashlib,hmac
        token=hmac.new(hd.app.secret_key.encode(),f"hdvia-csrf:{uid}".encode(),hashlib.sha256).hexdigest()
        def conversation(q):
            with client() as cl:
                r=cl.post("/api/v1/conversation",json={"message":q},headers={"X-CSRF-Token":token})
                if r.status_code!=200:return "HTTP_"+str(r.status_code)
                body=r.get_json(silent=True) or {}
                if body.get("ok") is not True or not str(body.get("answer") or "").strip():return "INVALID_RESPONSE"
                if body.get("error"):return "DEGRADED"
                result=body.get("result") or {}
                if not isinstance(result,dict) or not result:return "EMPTY_RESULT"
                if result.get("central_nervous_system",{}).get("stage")=="CNS_DEGRADED":return "DEGRADED"
                if result.get("journey_intelligence_24",{}).get("status")=="DEGRADED":return "DEGRADED"
                return "OK"
        results={"cold_import_ms":round(boot*1000,2),"home_server":measure(lambda:get("/"),repeat=5,target=2),
                 "health_server":measure(lambda:get("/health"),repeat=5,target=2),
                 "intent_routing":{},"conversation":{}}
        for name,q,target in QUERIES:
            results["intent_routing"][name]=measure(lambda:route(q),repeat=5,target=.5)
            results["conversation"][name]=measure(lambda:conversation(q),repeat=3,target=target)
        # Small controlled parallel smoke: five synthetic sessions, not a load test against public site.
        def timed_get(_):
            t=time.perf_counter();status=get("/");return time.perf_counter()-t,status
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            rows=list(pool.map(timed_get,range(10)))
        results["parallel_home_5"]={**stats([v for v,s in rows]),"outcomes":dict(Counter(s for v,s in rows))}
        results["blocked_external_attempts"]=BLOCKED["attempts"]
        results["mode"]="ISOLATED_LOCAL_SERVER_RESPONSE_ONLY"
        results["limitations"]=["Network deliberately blocked; not live provider latency or verified factual accuracy",
            "Flask test client measures server handling, not browser paint, internet latency or Vercel cold start",
            "Three samples per conversation category: p95 is descriptive, not a stable percentile estimate",
            "HTTP OK and nonempty answer do not establish answer relevance or quality",
            "No real-user load, production database, OAuth or live AI calls"]
        results["formal_acceptance"]="LOCKED"
        results["target_sha"]=os.environ.get("GITHUB_SHA")
        return results

if __name__=="__main__":
    result=run()
    p=Path("performance-evidence");p.mkdir(exist_ok=True)
    (p/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result,ensure_ascii=False))
