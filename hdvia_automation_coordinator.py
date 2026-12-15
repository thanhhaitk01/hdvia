"""HDVIA 1.0 integration control plane (isolated planning mode).
Reuses the research, gap and priority engines. Does not publish knowledge,
grant user roles, modify source code, call paid APIs, or deploy. Each capability
must have its own acceptance evidence; finding a module is not acceptance.
"""
from __future__ import annotations
import argparse
import json
import pathlib
import re
from collections import Counter
from urllib.parse import urlsplit
from knowledge_gap_engine import KnowledgeGapEngine
from learning_priority_engine import LearningPriorityEngine
from research_brain import ResearchBrain

CAPABILITIES = (
    ("01", "knowledge", "Detect knowledge gaps", ("knowledge_gap_engine.py",)),
    ("02", "knowledge", "Discover source leads", ("source_auto_discovery_engine.py", "source_research_engine.py")),
    ("03", "knowledge", "Verify evidence", ("evidence_engine.py", "verification_policy_engine.py")),
    ("04", "knowledge", "Resolve entity and duplicate records", ("entity_resolution.py", "research_completion_ledger.py")),
    ("05", "knowledge", "Verify place images", ("image_entity_resolution.py",)),
    ("06", "knowledge", "Detect stale/change observations", ("knowledge_change_detector.py", "continuous_learning_worker.py")),
    ("07", "intelligence", "Plan research questions and feedback", ("question_brain.py", "research_brain.py", "adaptive_research_engine.py")),
    ("08", "intelligence", "Plan multi-stop journeys", ("journey_intelligence_2_4.py",)),
    ("09", "intelligence", "Travel weather, risk and alternatives", ("journey_data_fusion.py",)),
    ("10", "intelligence", "Evaluate knowledge and answers", ("self_qa_engine.py", "knowledge_health.py", "research_result_evaluator.py")),
    ("11", "ecosystem", "Guide verification", ("auto_verification_policy.py", "app.py")),
    ("12", "ecosystem", "Partner verification; Shopping manual", ("auto_verification_policy.py", "app.py")),
    ("13", "ecosystem", "License validity and review lifecycle", ("auto_verification_policy.py", "app.py")),
    ("14", "ecosystem", "Role and account moderation", ("app.py",)),
    ("15", "champion", "Question bank and review", ("championship.py",)),
    ("16", "champion", "Exam scheduling, scoring, integrity", ("championship.py",)),
    ("17", "champion", "Rankings and recognition", ("championship.py",)),
    ("18", "operations", "Parallel diagnostic coordination", (".github/workflows/hdvia-five-phase-parallel-qa.yml",)),
    ("19", "operations", "Detect errors and propose corrections", ("self_qa_engine.py", "release_qa.py")),
    ("20", "operations", "Monitor budgets, recovery and performance", ("scripts/safe_commit_sync.py", "release_qa.py")),
    ("21", "control", "Dependency scheduling and idempotency", ("hdvia_automation_control.py",)),
    ("22", "control", "Output quality and scope gates", ("hdvia_automation_control.py", "verification_policy_engine.py")),
    ("23", "control", "Resource and work limits", ("hdvia_automation_control.py",)),
    ("24", "control", "Checkpoint and recovery", ("hdvia_automation_control.py", "research_completion_ledger.py")),
    ("25", "control", "Measure progress and detect regressions", ("hdvia_automation_control.py", "knowledge_health.py")),
    ("26", "control", "Safety, pause and administrator boundaries", ("hdvia_automation_control.py", "auto_verification_policy.py")),
)
# An inventory of related implementation files, not an assertion that the
# named business process has been completely implemented.
def inventory(root):
    out = []
    for cid, group, name, paths in CAPABILITIES:
        missing = [p for p in paths if not (root / p).is_file()]
        out.append({"id": cid, "group": group, "name": name, "related_files": list(paths),
                    "missing_files": missing, "acceptance": "NOT_VERIFIED"})
    return out

def wiki_leads(row):
    result = {}
    for lead in row.get("leads", []):
        if not isinstance(lead, dict):
            raise ValueError("invalid lead")
        url = lead.get("url", "")
        p = urlsplit(url)
        if p.scheme != "https" or p.netloc != "vi.wikipedia.org" or not p.path.startswith("/wiki/") or p.query or p.fragment:
            raise ValueError("unexpected lead host or format")
        if lead.get("verified") is not False or lead.get("publication_authorized") is not False:
            raise ValueError("lead must remain unverified")
        result[url] = {"url": url, "source_family": "wikimedia", "status": "CANDIDATE"}
    return list(result.values())

def build_review_queue(report, limit=638):
    if type(limit) is not int or not 1 <= limit <= 638:
        raise ValueError("bounded queue required")
    if report.get("verified_facts") != 0 or report.get("publication_authorized") is not False:
        raise ValueError("report is not a candidate-only discovery report")
    rows = report.get("rows")
    if not isinstance(rows, list) or report.get("planned") != 638 or len(rows) != 638:
        raise ValueError("complete 638-cell discovery artifact required")
    seen = set()
    candidates = []
    gap = KnowledgeGapEngine()
    research = ResearchBrain()
    priority = LearningPriorityEngine()
    meta = {}
    for row in rows:
        cid = row.get("cell_id", "")
        if not re.fullmatch(r"adm:\d{2}:topic:(0[1-9]|[1-3]\d|40)", cid) or cid in seen:
            raise ValueError("invalid or duplicate cell id")
        seen.add(cid)
        if row.get("verified") is not False or row.get("publication_authorized") is not False:
            raise ValueError("row must remain unverified")
        if row.get("status") not in {"LEADS_FOUND", "NO_NEW_LEADS"}:
            raise ValueError("discovery incomplete")
        province, topic = row.get("province"), row.get("topic")
        if not isinstance(province,str) or not province.strip() or not isinstance(topic,str) or not topic.strip():
            raise ValueError("missing scope")
        leads = wiki_leads(row)
        if bool(leads) != (row["status"] == "LEADS_FOUND"):
            raise ValueError("lead count disagrees with status")
        question = f"Kiểm chứng dữ kiện về {topic} tại {province} theo phạm vi địa phương và thời điểm áp dụng."
        domain = "GENERAL"
        tid = int(cid.rsplit(":", 1)[1])
        if 1 <= tid <= 8 or tid == 14: domain = "GEOGRAPHY"
        elif 9 <= tid <= 16: domain = "HISTORY"
        elif 17 <= tid <= 25: domain = "CULTURE"
        elif tid == 26: domain = "FOOD"
        elif tid >= 36: domain = "TOURISM"
        # Other subjects remain generic rather than misroute into an irrelevant domain.
        detected = gap.detect(question, place=province, domain=domain, sources=[], coverage=0.0)
        if not detected.get("gaps"):
            raise ValueError("gap was not created")
        severity = detected["gaps"][0]["severity"]
        entity_id, topic_number = cid.rsplit(":topic:",1)
        candidates.append({"question_id": "phase2:" + cid, "entity_id": entity_id,
                           "topic_id":"topic:"+topic_number,
                           "entity": province, "domain": domain, "question": question,
                           "review_only":True,"execution_authorized":False,
                           "source_read_authorized":False,"publication_policy":"REVIEW_REQUIRED",
                           "curator_approved_for_publication":False,
                           "status": "OPEN"})
        meta["phase2:" + cid] = {"cell_id": cid, "topic": topic, "province": province,
                                  "leads": leads, "gap_severity": severity}
    planned = research.plan(candidates, max_tasks=len(candidates))
    ranked = priority.rank([{**t, **meta[t["question_id"]], "freshness_need": .4, "risk": .5,
                             "geo_relevance": 1., "source_availability": .5 if meta[t["question_id"]]["leads"] else .1}
                            for t in planned])
    if len(ranked) != 638 or len({t["task_id"] for t in ranked}) != 638:
        raise ValueError("queue identity mismatch")
    queue = [{**t, "state": "PENDING_FACT_AND_SCOPE_REVIEW", "publication_authorized": False,
              "authoritative_source_review_required": True, "external_ai_calls": 0}
             for t in ranked[:limit]]
    return {"mode": "PLANNING_ONLY", "total": len(ranked), "queued": len(queue),
            "remaining": len(ranked)-len(queue), "verified_facts": 0, "published_facts": 0,
            "production_write": False, "formal_acceptance": "LOCKED", "tasks": queue}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--discovery-report", required=True, type=pathlib.Path)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    args = parser.parse_args()
    root = pathlib.Path(__file__).resolve().parent
    payload = build_review_queue(json.loads(args.discovery_report.read_text(encoding="utf8")))
    payload["inventory"] = inventory(root)
    payload["release_blockers"] = ["FACT_VERIFICATION_PENDING", "LIVE_IDENTITY_REGISTRY_NOT_AUTHORIZED",
        "PRODUCTION_ROLE_GRANT_NOT_IMPLEMENTED", "APPROVED_UI_NOT_FULLY_ATTESTED",
        "FULL_INTEGRATED_RELEASE_REGRESSION_PENDING", "PILOT_AND_RECOVERY_EVIDENCE_PENDING"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps({k:v for k,v in payload.items() if k not in {"tasks","inventory"}}, ensure_ascii=False))
    print(json.dumps({"capabilities": len(payload["inventory"]), "related_files_missing": sum(bool(c["missing_files"]) for c in payload["inventory"]), "acceptance_verified": 0}))

if __name__ == "__main__":
    main()
