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
import re
from pathlib import Path
import socket
import statistics
import tempfile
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

EXPECTED_ITINERARY = ("Huế", "Đà Nẵng", "Hội An")
CONVERSATION_REPEATS = 20
DYNAMIC_QUERY = "Thời tiết ở Huế hôm nay thế nào?"
LOCAL_MODE = "ISOLATED_LOCAL_SERVER_RESPONSE_ONLY"
EXPECTED_INTENTS = {"destination": {"DESTINATION", "TOURISM"}, "history": {"HISTORY"},
                    "food": {"FOOD"}, "guide_script": {"GUIDE_SCRIPT"},
                    "itinerary": {"ITINERARY"}, "weather": {"WEATHER"}}


def conversation_outcome(response, *, expected_stops=(), expected_intents=()):
    if response.status_code != 200:
        return f"HTTP_{response.status_code}"
    body = response.get_json(silent=True)
    if not isinstance(body, dict) or body.get("ok") is not True or not str(body.get("answer") or "").strip():
        return "INVALID_RESPONSE"
    if body.get("error"):
        return "DEGRADED"
    result = body.get("result")
    if not isinstance(result, dict) or not result:
        return "EMPTY_RESULT"
    if expected_intents and result.get("intent") not in expected_intents:
        return "WRONG_INTENT"
    if result.get("central_nervous_system", {}).get("stage") == "CNS_DEGRADED":
        return "DEGRADED"
    if result.get("journey_intelligence_24", {}).get("status") == "DEGRADED":
        return "DEGRADED"
    if expected_stops:
        days = result.get("days")
        if not isinstance(days, list) or len(days) != len(expected_stops) or any(
            not isinstance(day, dict) or type(day.get("day")) is not int
            or day["day"] != number or day.get("places") != [stop]
            for number, (day, stop) in enumerate(zip(days, expected_stops), 1)
        ):
            return "INCOMPLETE_ITINERARY"
        payload_places = result.get("places")
        if payload_places is not None and (
            not isinstance(payload_places, list)
            or [place.get("name") if isinstance(place, dict) else None
                for place in payload_places] != list(expected_stops)
        ):
            return "INCOMPLETE_ITINERARY"
        answer = body["answer"]
        routes = re.findall(r"^\s*\*{0,2}Lộ trình:\*{0,2}\s*([^\n]+)", answer, re.M)
        if (not re.search(rf"\b{len(days)} ngày/chặng, {len(expected_stops)} điểm\b", answer)
                or len(routes) != 1
                or tuple(stop.strip() for stop in routes[0].rstrip(". ").split("→")) != expected_stops
                or re.search(r"chưa (?:có )?đủ dữ liệu để lập", answer, re.I)):
            return "INCONSISTENT_ANSWER"
    return "OK"


def required_conversation_failures(result):
    failures = {}
    for name, _, _ in QUERIES:
        row = result["conversation"].get(name, {})
        outcomes = row.get("outcomes", {})
        if not row.get("n") or outcomes != {"OK": row["n"]}:
            failures[name] = outcomes
    return failures


def _valid_ms(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def _complete_stats(row, count):
    if not isinstance(row, dict) or type(row.get("n")) is not int or row["n"] != count:
        return False
    values = [row.get(key) for key in ("p50_ms", "p95_ms", "max_ms")]
    return all(_valid_ms(value) for value in values) and values == sorted(values)


def performance_gate_failures(report, expected_sha):
    """Validate the local benchmark contract using measured values, not flags."""
    failures = []
    if report.get("mode") != LOCAL_MODE or not expected_sha or report.get("target_sha") != expected_sha:
        failures.append("MODE_OR_SHA_MISMATCH")
    if not all(_valid_ms(report.get(metric)) for metric in ("cold_import_ms", "sqlite_init_ms")):
        failures.append("MISSING_LOCAL_BOOT_TIMING")

    def verify(label, row, count, target=None, *, phases=True, server_timing=False):
        if (not _complete_stats(row, count) or row.get("outcomes") != {"OK": count}
                or row.get("error_types", {})):
            failures.append(f"{label}:INCOMPLETE_SAMPLES")
            return
        if phases and (not _valid_ms(row.get("first_sample_ms"))
                       or not _complete_stats(row.get("subsequent_samples"), count - 1)
                       or row["max_ms"] != max(row["first_sample_ms"], row["subsequent_samples"]["max_ms"])):
            failures.append(f"{label}:INCOMPLETE_LOCAL_FIRST_OR_WARM_SAMPLES")
        if target is not None and (row.get("target_ms") != target or row["max_ms"] > target):
            failures.append(f"{label}:LOCAL_BUDGET_EXCEEDED")
        if server_timing:
            timings = row.get("server_timing")
            if not isinstance(timings, dict) or not all(
                _complete_stats(timings.get(metric), count) for metric in ("app", "db_connect", "db_sql", "ai", "context", "analysis", "reference", "postprocess")
            ):
                failures.append(f"{label}:MISSING_SERVER_TIMING")

    def group(name):
        value = report.get(name)
        return value if isinstance(value, dict) else {}

    for name, _, seconds in QUERIES:
        verify("route." + name, group("intent_routing").get(name), 5, 500)
        verify("conversation." + name, group("conversation").get(name), CONVERSATION_REPEATS,
               seconds * 1000, server_timing=True)
    verify("home", report.get("home_server"), 5, 2000)
    verify("health", report.get("health_server"), 5, 2000)
    verify("fallback.weather", group("dynamic_fallback").get("weather"), 3, server_timing=True)
    verify("parallel.home", report.get("parallel_home_5"), 10, phases=False)
    return failures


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
            "first_sample_ms":round(times[0]*1000,2),
            "subsequent_samples":stats(times[1:]),
            "target_ms":None if target is None else target*1000,
            "target_met":None if target is None else (outcomes["OK"]==repeat and max(times)<=target)}


# Fixed numeric labels only. Optional diagnostics do not alter the release checks.
_SERVER_TIMING_LABELS = frozenset({
    "app", "db_connect", "db_open", "db_verify", "db_sql", "ai", "bootstrap",
    "learning_probe", "context", "analysis", "resolve", "recognition", "ledger",
    "typed_read", "retrieval", "evidence_filter", "synthesis", "reference", "postprocess",
})


def record_server_timing(response, metrics):
    for header in response.headers.getlist("Server-Timing"):
        for field in header.split(","):
            name, sep, milliseconds = field.strip().partition(";dur=")
            if sep and name in _SERVER_TIMING_LABELS:
                try:
                    value = float(milliseconds) / 1000
                    if math.isfinite(value) and value >= 0:
                        metrics.setdefault(name, []).append(value)
                except ValueError:
                    continue


def run():
    assert os.getenv("GITHUB_ACTIONS")=="true","CI only"
    assert os.getenv("HDVIA_PERFORMANCE_ISOLATED")=="1","explicit isolated run required"
    for k in ("VERCEL","NEON_DATABASE_URL","NEON_POSTGRES_URL","NEON_DATABASE_URL_UNPOOLED","DATABASE_URL","POSTGRES_URL","POSTGRES_PRISMA_URL","SUPABASE_DB_URL","HDVIA_QA_KNOWLEDGE_DATABASE_URL","GEMINI_API_KEY","OPENAI_API_KEY","HDVIA_OPENAI_COMPAT_API_KEY","OPENROUTER_API_KEY","GROQ_API_KEY","CLOUDFLARE_AI_TOKEN"):
        assert not os.getenv(k),f"unexpected live configuration: {k}"
    # Network guard covers DNS, TCP and UDP. Never target hdvia.vn or any provider.
    with tempfile.TemporaryDirectory(prefix="hdvia-performance-") as temp_dir, \
         patch.object(socket.socket,"connect",deny),patch.object(socket.socket,"connect_ex",deny), \
         patch.object(socket.socket,"sendto",deny),patch.object(socket,"getaddrinfo",deny):
        start=time.perf_counter()
        import app as hd
        import conversation_engine
        boot=time.perf_counter()-start
        # Each invocation gets its own SQLite database.
        hd.DB = str(Path(temp_dir) / "hdvia.db")
        init_start = time.perf_counter()
        hd.init_db()
        sqlite_init = time.perf_counter() - init_start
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
        def conversation(name, q, timings):
            with client() as cl:
                r=cl.post("/api/v1/conversation",json={"message":q},headers={"X-CSRF-Token":token})
                record_server_timing(r, timings)
                return conversation_outcome(r, expected_stops=EXPECTED_ITINERARY if name == "itinerary" else (),
                                            expected_intents=EXPECTED_INTENTS[name])
        results={"cold_import_ms":round(boot*1000,2),"sqlite_init_ms":round(sqlite_init*1000,2),"home_server":measure(lambda:get("/"),repeat=5,target=2),
                 "health_server":measure(lambda:get("/health"),repeat=5,target=2),
                 "intent_routing":{},"conversation":{}}
        for name,q,target in QUERIES:
            timings = {}
            results["intent_routing"][name]=measure(lambda:route(q),repeat=5,target=.5)
            row=measure(lambda:conversation(name,q,timings),repeat=CONVERSATION_REPEATS,target=target)
            row["server_timing"]={metric: stats(samples) for metric, samples in timings.items()}
            results["conversation"][name]=row
        # With forecast providers disabled, this measures the local fallback path.
        timings = {}
        dynamic = measure(lambda: conversation("weather", DYNAMIC_QUERY, timings), repeat=3)
        dynamic["server_timing"] = {metric: stats(samples) for metric, samples in timings.items()}
        results["dynamic_fallback"] = {"weather": dynamic}
        # Small controlled parallel smoke: five synthetic sessions, not a load test against public site.
        def timed_get(_):
            t=time.perf_counter();status=get("/");return time.perf_counter()-t,status
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            rows=list(pool.map(timed_get,range(10)))
        results["parallel_home_5"]={**stats([v for v,s in rows]),"outcomes":dict(Counter(s for v,s in rows))}
        results["blocked_external_attempts"]=BLOCKED["attempts"]
        results["mode"] = LOCAL_MODE
        results["production_performance"] = "NOT_MEASURED"
        results["limitations"]=["Network deliberately blocked; not live provider latency or verified factual accuracy",
            "Flask test client measures server handling, not browser paint, internet latency or Vercel cold start",
            "Twenty samples per required conversation category; percentiles describe this local run",
            "First and subsequent samples share a process; no cache is explicitly flushed between categories",
            "HTTP OK and nonempty answer do not establish answer relevance or quality",
            "No real-user load, production database, OAuth or live AI calls"]
        results["latency_targets_enforced"] = True
        results["formal_acceptance"]="LOCKED"
        results["target_sha"]=os.environ.get("GITHUB_SHA")
        results["required_conversation_failures"]=required_conversation_failures(results)
        return results

def main():
    result=run()
    result["gate_failures"] = performance_gate_failures(result, os.environ.get("GITHUB_SHA"))
    p = Path(os.environ.get("HDVIA_PERFORMANCE_OUTPUT_DIR", "performance-evidence"))
    p.mkdir(parents=True, exist_ok=True)
    (p/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf8")
    print(json.dumps(result,ensure_ascii=False))
    if result.get("required_conversation_failures"):
        raise SystemExit("Required conversation probe returned unusable results")
    if result["gate_failures"]:
        raise SystemExit("Local performance gate failed: " + ", ".join(result["gate_failures"]))


if __name__=="__main__":
    main()
