"""One-shot free Wikimedia discovery for sealed Self-QA cases. Reference leads only."""
import json
import os
from pathlib import Path
from selfqa_research_queue import SUBJECTS, digest, require
from source_registry import free_reference_access, get_source
from public_apis import PublicProvider
from provider_budget import provider_budget

CAP = 8
TOPICS = {"MEDIA": "", "FESTIVAL": "lễ hội", "CURRENT": "",
          "SERVICE": "du lịch", "SAFETY": "du lịch"}
PREFERRED = {"MEDIA": ("wikimedia_commons",),
             "FESTIVAL": ("wikipedia", "wikivoyage"),
             "CURRENT": ("wikipedia", "wikivoyage"),
             "SERVICE": ("wikivoyage", "wikipedia"),
             "SAFETY": ("wikivoyage", "wikipedia")}


def plan(review):
    groups = {}
    for row in review["rows"]:
        subject, domain = row["subject"], row["domain"]
        require(subject in SUBJECTS, "Unexpected subject")
        if not row.get("entity_id") or domain not in TOPICS:
            continue
        source = next((s for s in PREFERRED[domain]
                       if s in row["free_reference_candidates"]
                       and free_reference_access(s) == "FREE_REFERENCE_CANDIDATE"), None)
        if not source:
            continue
        key = (subject, domain, source)
        groups.setdefault(key, []).append(row["case_id"])
    # Alternate media and reference research; don't let one domain starve all others.
    media = sorted(k for k in groups if k[1] == "MEDIA")
    other = sorted((k for k in groups if k[1] != "MEDIA"), key=lambda k: (k[1] != "FESTIVAL", k[0], k[1], k[2]))
    ordered = []
    while media or other:
        if media:
            ordered.append(media.pop(0))
        if other:
            ordered.append(other.pop(0))
    return [{"subject": s, "domain": d, "source": src, "case_ids": sorted(set(groups[(s,d,src)]))}
            for s,d,src in ordered]


def execute(tasks, *, collector=None):
    results = []
    stopped = None
    calls = 0
    if collector is None:
        def collector(task):
            source = get_source(task["source"])
            provider = PublicProvider(task["source"], source["base_url"].removesuffix("/w/api.php"),
                                      source["attribution"])
            query = task["subject"] + (" " + TOPICS[task["domain"]] if TOPICS[task["domain"]] else "")
            return provider.get("/w/api.php", {"action":"query", "list":"search", "srsearch":query,
                                "srnamespace":6 if task["source"] == "wikimedia_commons" else 0,
                                "srlimit":3, "srprop":"", "format":"json", "formatversion":2,
                                "maxlag":5}, timeout=8, max_attempts=1, follow_redirects=False)
    with provider_budget(85):
        for task in tasks[:CAP]:
            require(task["subject"] in SUBJECTS and task["domain"] in TOPICS
                    and task["source"] in PREFERRED[task["domain"]]
                    and free_reference_access(task["source"]) == "FREE_REFERENCE_CANDIDATE",
                    "Unsafe reference request")
            calls += 1
            payload = collector(task)
            data = payload.get("data")
            error = data.get("error") if isinstance(data, dict) else None
            code = payload.get("status_code")
            raw = (data.get("query") or {}).get("search", []) if isinstance(data, dict) and isinstance(data.get("query"), dict) else []
            leads = []
            if payload.get("ok") is True and not error and isinstance(raw, list):
                for row in raw[:3]:
                    if (isinstance(row, dict) and type(row.get("pageid")) is int and row["pageid"] > 0
                            and isinstance(row.get("title"), str) and 0 < len(row["title"]) <= 300):
                        leads.append({"page_id":row["pageid"], "title":row["title"]})
            results.append({**task, "http_status": code, "leads": leads,
                            "state": "REFERENCE_LEADS_ONLY" if leads else "HOLD_NO_REFERENCE",
                            "verified": False, "published": False})
            if code in (403, 429, 503) or (isinstance(error, dict) and error.get("code") in
                                            {"maxlag", "ratelimited", "readonly"}):
                stopped = "PROVIDER_LIMIT_OR_UNAVAILABLE"
                break
    return {"policy":"FREE_WIKIMEDIA_DISCOVERY_BATCH_V1", "planned_groups":len(tasks),
            "max_calls":CAP, "attempted_calls":calls, "deferred_groups":len(tasks)-calls,
            "stopped":stopped, "results":results, "verified":0, "published":0, "score_delta":0}


def main():
    require(os.environ.get("HDVIA_AUTOMATION_STOP", "0") == "0", "Paused")
    raw = Path("qa-results/selfqa-cross-engine-source-review.json").read_bytes()
    review = json.loads(raw)
    target = os.environ["SELFQA_TARGET_SHA"]
    handoff = Path("qa-results/selfqa-handoff.json").read_bytes()
    report = Path("data/self_qa/latest_report.json").read_bytes()
    require(review["target_sha"] == target and review["handoff_sha256"] == digest(handoff)
            and review["report_sha256"] == digest(report) and review["verified"] == review["published"] == 0,
            "Unsealed research input")
    require(review["failed"] == len(review["rows"]) == len({r["case_id"] for r in review["rows"]}),
            "Invalid case inventory")
    result = execute(plan(review))
    result.update(target_sha=target, review_sha256=digest(raw))
    print("SELFQA_FREE_REFERENCE_BATCH " + json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
