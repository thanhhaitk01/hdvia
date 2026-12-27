"""HDVIA 1.0: bounded evolution planning and operational recovery coordination.

This is deliberately not a source-code agent or release authority.
Existing capability IDs 01–26 and their acceptance evidence stay unchanged.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path

from hdvia_process_registry import EXTENSIONS, ABILITY_GROUPS, PROCESS_IDS, owner_for, technology_inventory
ROADMAP = (
    ("2.0", 1, 30, "supervised evolution"),
    ("3.0", 31, 60, "tourism intelligence"),
    ("4.0", 61, 90, "ecosystem"),
    ("5.0", 91, 120, "commercialization"),
    ("6.0", 121, 150, "internationalization"),
    ("7.0", 151, 180, "international tourism platform"),
)
OUTCOMES = {"success", "failure", "cancelled", "skipped", "unknown"}





def capability_review(sha, observations=None):
    """Plan evidence collection from exact-commit, per-process observations.

    An observation is a reported check, not independent acceptance. No status
    is inferred from a module's presence, a related process, or aggregate CI.
    """
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("exact commit SHA required")
    if observations is None:
        observations = {}
    if not isinstance(observations, dict) or any(i not in PROCESS_IDS for i in observations):
        raise ValueError("invalid process observations")
    if set(i for ids in ABILITY_GROUPS.values() for i in ids) != set(PROCESS_IDS):
        raise ValueError("incomplete process coverage")
    rows = {}
    for i in PROCESS_IDS:
        observation = observations.get(i)
        if observation is None:
            state = "unknown"
        else:
            if (not isinstance(observation, dict)
                    or set(observation) != {"sha", "outcome", "evidence_id"}
                    or observation["sha"] != sha
                    or not isinstance(observation["outcome"], str)
                    or observation["outcome"] not in OUTCOMES
                    or not isinstance(observation["evidence_id"], str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}", observation["evidence_id"])):
                raise ValueError("invalid or stale process evidence")
            state = observation["outcome"]
        action = {"success": "INDEPENDENT_REVIEW_REQUIRED",
                  "failure": "DIAGNOSE_AND_PROPOSE_TESTED_PATCH"}.get(state, "COLLECT_MISSING_EVIDENCE")
        rows[i] = {"id": i, **owner_for(i), "reported_outcome": state, "next_action": action,
                   "evidence_id": observation["evidence_id"] if observation else None,
                   "acceptance": "NOT_VERIFIED"}
    groups = [{"id": name, "process_ids": list(ids),
               "reported_success": sum(rows[i]["reported_outcome"] == "success" for i in ids),
               "reported_failure": sum(rows[i]["reported_outcome"] == "failure" for i in ids),
               "acceptance": "NOT_VERIFIED"} for name, ids in ABILITY_GROUPS.items()]
    priority = {"failure": 0, "unknown": 1, "cancelled": 1, "skipped": 1, "success": 2}
    return {"mode": "PLAN_ONLY", "sha": sha, "groups": groups,
            "processes": sorted(rows.values(), key=lambda row: (priority[row["reported_outcome"]], row["id"])),
            "formal_acceptance": "LOCKED", "production_write": False,
            "release_authorized": False, "external_ai_calls": 0}


def technical_runtime_review(rows):
    """Connect local runtime observations to existing technical review owners.

    No answer score, facts, deployment, execution or incident clearance.
    Missing observations remain unverified and cannot grant privileges.
    """
    if not isinstance(rows, list) or len(rows) != len(PROCESS_IDS):
        raise ValueError("incomplete process observations")
    seen = set()
    tasks = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid process observation")
        pid = row.get("id")
        state = row.get("runtime_state")
        if (pid not in PROCESS_IDS or pid in seen or not isinstance(state, str)
                or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,95}", state)
                or any(row.get(k) != v for k,v in owner_for(pid).items())
                or row.get("acceptance") != "NOT_VERIFIED"):
            raise ValueError("invalid process observation")
        seen.add(pid)
        if state.startswith("HOLD_"):
            action = "RECONCILE_RUNTIME_HOLD"
        elif state == "PLAN_ONLY":
            action = "REVIEW_SUPERVISED_IMPLEMENTATION"
        elif state == "PARTIAL_TICK_RECEIPT_REVIEW":
            action = "REVIEW_PARTIAL_RECEIPT"
        else:
            action = "COLLECT_RUNTIME_EVIDENCE"
        tasks.append({"process_id":pid, **owner_for(pid), "runtime_state":state,
                      "next_action":action, "execution_authorized":False})
    return {"mode":"TECHNICAL_REVIEW_ONLY", "tasks":tasks,
            "independent_monitor_verified":False, "formal_acceptance":"NOT_VERIFIED",
            "release_authorized":False, "production_write":False}


def extension_inventory():
    return [{"id": i, "group": group, "name": name, **owner_for(i), "acceptance": "NOT_VERIFIED"}
            for i, group, name in EXTENSIONS]


def compare_technology_trial(base_sha, trial):
    """Compare reported offline benchmark receipts on identical test cases.

    Inputs are observations requiring independent verification, not evidence
    of trusted execution. No download, installation, model or release action.
    Integer latency and cost units avoid non-finite or rounded float metrics.
    """
    if not isinstance(base_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", base_sha):
        raise ValueError("exact base revision required")
    if not isinstance(trial, dict) or set(trial) != {"baseline", "candidate"}:
        raise ValueError("paired technology trial required")
    expected = {"sha", "suite_digest", "cases", "passed", "critical_failures",
                "p95_ms", "cost_microusd"}
    old, new = trial["baseline"], trial["candidate"]
    for row in (old, new):
        if (not isinstance(row, dict) or set(row) != expected
                or not isinstance(row["sha"], str) or not re.fullmatch(r"[0-9a-f]{40}", row["sha"])
                or not isinstance(row["suite_digest"], str) or not re.fullmatch(r"[0-9a-f]{64}", row["suite_digest"])
                or any(type(row[k]) is not int or not 0 <= row[k] <= 10**12
                       for k in expected - {"sha", "suite_digest"})
                or not 0 < row["cases"] <= 100000
                or row["passed"] > row["cases"] or row["critical_failures"] > row["cases"]):
            raise ValueError("invalid technology benchmark receipt")
    if (old["sha"] != base_sha or new["sha"] == base_sha
            or old["suite_digest"] != new["suite_digest"] or old["cases"] != new["cases"]):
        raise ValueError("technology trial scope mismatch")
    regression = (new["critical_failures"] > 0 or new["passed"] < old["passed"]
                  or new["p95_ms"] > old["p95_ms"] or new["cost_microusd"] > old["cost_microusd"])
    improved = (new["passed"] > old["passed"] or new["p95_ms"] < old["p95_ms"]
                or new["cost_microusd"] < old["cost_microusd"])
    state = ("HOLD_REGRESSION" if regression else
             "INDEPENDENT_REVIEW_REQUIRED" if improved else "NO_MEASURED_BENEFIT")
    return {"state": state, "base_sha": base_sha, "candidate_sha": new["sha"],
            "suite_digest": old["suite_digest"], "observations_verified": False,
            "integration_authorized": False, "release_authorized": False}


def review_quality_trial(base_sha, trial):
    """Reuse the existing per-case acceptance guard, never an aggregate score.

    Receipts and suite digest must come from independent QA. This is a pure
    comparison, not runner attestation or authority to apply a candidate.
    """
    from qa.evolution_safety import compare_quality_receipts
    if not isinstance(trial,dict) or set(trial)!={"candidate_sha","baseline","candidate","suite_sha256"}:
        raise ValueError("paired exact-case quality trial required")
    report=compare_quality_receipts(base_sha,trial["candidate_sha"],trial["baseline"],
                                   trial["candidate"],expected_suite_sha256=trial["suite_sha256"])
    return {**report,"integration_authorized":False,
            "data_acquisition_authorized":False,"score_delta_authorized":False}


def plan(sha, *, self_qa="unknown", integrity="unknown", threshold="unknown",
         regression="unknown", learning="unknown", process_observations=None,
         technology_trial=None, quality_trial=None, quality_history=None,
         guide_training_history=None, guide_curriculum_history=None):
    """Evaluate explicit CI outcomes; never infer production acceptance."""
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("exact commit SHA required")
    if quality_history is not None:
        from qa.evolution_safety import review_quality_history
        if (not isinstance(quality_history,dict)
                or set(quality_history)!={"reports","suite_sha256"}):
            raise ValueError("Invalid quality history request")
        history=review_quality_history(sha,quality_history["reports"],
                            expected_suite_sha256=quality_history["suite_sha256"])
    else:
        history={"state":"NO_COMPARABLE_QUALITY_HISTORY","integration_authorized":False,
                 "release_authorized":False}
    checks = {"self_qa": self_qa, "integrity": integrity, "threshold": threshold,
              "regression": regression, "learning": learning}
    if any(not isinstance(v, str) or v not in OUTCOMES for v in checks.values()):
        raise ValueError("invalid check outcome")
    actions = []
    for name, outcome in checks.items():
        if outcome == "success":
            continue
        action = "COLLECT_MISSING_EVIDENCE"
        if outcome == "failure":
            action = ("PRESERVE_AND_REVIEW_LEARNING_OUTPUT" if name == "learning"
                      else "DIAGNOSE_AND_PROPOSE_TESTED_PATCH")
        actions.append({"check": name, "outcome": outcome, "action": action,
                        "automatic_production_write": False})
    result = {"sha": sha, "mode": "PLAN_ONLY", "legacy_capabilities": 26,
            "extensions": extension_inventory(), "inventory_total": 28,
            "checks": checks, "actions": actions,
            "capability_review": capability_review(sha, process_observations),
            "technology_review":technology_inventory(),
            "technology_next_review": {
                "mode":"OFFLINE_ENTRYPOINT_REVIEW",
                "groups":[{"id":g["id"],"owner_file":g["owner_file"],
                           "entrypoint_count":len(g["offline_entrypoints"]),
                           "pending_trials":g["pending_technology_trials"],
                           "acceptance":"NOT_VERIFIED"}
                          for g in technology_inventory()],
                "external_calls_authorized":False,"data_acquisition_authorized":False,
                "release_authorized":False},
            "technology_adaptation": (compare_technology_trial(sha, technology_trial)
                                      if technology_trial is not None else
                                      {"state": "NO_COMPARABLE_TRIAL", "integration_authorized": False}),
            "quality_adaptation": (review_quality_trial(sha,quality_trial)
                                   if quality_trial is not None else
                                   {"state":"NO_COMPARABLE_QUALITY_TRIAL",
                                    "integration_authorized":False,
                                    "release_authorized":False}),
            "quality_history_review":history,
            "project_180": {"state": "LOCKED_PENDING_1_0_RELEASE_APPROVAL",
                            "roadmap": [{"version": v, "day_from": a, "day_to": b, "goal": g}
                                        for v, a, b, g in ROADMAP]},
            "automatic_recovery_scope": ["bounded_read_retry", "checkpoint_resume",
                                         "non_force_conflict_free_sync"],
            "formal_acceptance": "LOCKED", "production_write": False,
            "release_authorized": False, "schema_change_authorized": False,
            "role_change_authorized": False, "external_ai_calls": 0}
    if guide_training_history is not None:
        result["guide_training_review"] = review_guide_training(sha, guide_training_history)
    if guide_curriculum_history is not None:
        result["guide_curriculum_review"] = review_guide_curriculum(sha, guide_curriculum_history)
    return result


# Explicit diagnostic routes map to existing process responsibilities.
# These are review assignments, not executable code or publication grants.
REPAIR_OWNERS = {
    "RETRIEVAL_RUNTIME_REPAIR": ("28", ("24","19","20")),
    "RECHECK_EVIDENCE_AFTER_RETRIEVAL_REPAIR": ("28", ("24","03","10")),
    "ANSWER_EXECUTION_REPAIR": ("28", ("19","08","10")),
    "INTENT_OR_IDENTITY_REVIEW": ("27", ("04","07","10")),
    "LIVE_PROVIDER_AND_FRESHNESS_REVIEW": ("27", ("06","09","23")),
    "IMAGE_IDENTITY_AND_RIGHTS_REVIEW": ("27", ("05","03","22")),
    "EVIDENCE_AND_SCOPE_REVIEW": ("27", ("01","02","03","07","22")),
    "ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW": ("27", ("07","08","10","22")),
    "EDITORIAL_QUALITY_REVIEW": ("27", ("07","10","22")),
    "UNCLASSIFIED_REVIEW": ("27", ("10","19","22")),
}

def retain_quality_history(base_sha, reports, *, expected_suite_sha256):
    """Explicit stopped-QA checkpoint, never invoked by an ordinary answer.

    The trusted caller must supply the original reports again for prefix
    validation. Only digests, case IDs and counts are retained. This bounded
    checkpoint is not proof of runner identity, actual commit ancestry, or
    authorization to integrate a patch.
    """
    import os
    from knowledge_ledger import LedgerUnavailable
    from task_checkpoint_store import configured_task_checkpoints
    from qa.evolution_safety import review_quality_history
    if (os.environ.get("VERCEL_ENV")!="qa"
            or os.environ.get("HDVIA_AUTOMATION_STOP")!="1"
            or os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND")!="postgres"):
        raise LedgerUnavailable("Stopped isolated QA required for quality history")
    def compact(history):
        return {"policy":"QUALITY_HISTORY_CHECKPOINT_V1","history_id":history["history_id"],
                "base_sha":history["base_sha"],"current_sha":history["current_sha"],
                "suite_sha256":history["suite_sha256"],"state":history["state"],
                "rounds":[{k:row[k] for k in ("round","base_sha","candidate_sha",
                    "baseline_report_sha256","candidate_report_sha256","baseline_passed",
                    "candidate_passed","state")} for row in history["rounds"]],
                "historical_regression_case_ids":history["historical_regression_case_ids"],
                "open_regression_case_ids":history["open_regression_case_ids"],
                "execution_authorized":False,"publication_authorized":False,
                "release_authorized":False,"quality_gaps_closed":0}
    history=review_quality_history(base_sha,reports,expected_suite_sha256=expected_suite_sha256)
    proposed=compact(history)
    key="qa:quality-history:"+_fingerprint([base_sha,expected_suite_sha256])
    store=configured_task_checkpoints()
    def outcome(state, revision, persisted=False):
        return {"state":state,"checkpoint_key":key,"checkpoint_revision":revision,
                "history_id":history["history_id"],"persisted":persisted,
                "review_state":history["state"],"independent_runner_verified":False,
                "execution_authorized":False,"data_acquisition_authorized":False,
                "integration_authorized":False,"publication_authorized":False,
                "release_authorized":False,"quality_gaps_closed":0}
    with store.catalog_execution_guard(key) as acquired:
        if not acquired:
            return outcome("HOLD_CHECKPOINT_BUSY",None)
        current=store.current(key)
        if current:
            old=current["payload"]
            revision=current["revision"]
            if old==proposed:
                return outcome("ALREADY_RETAINED",revision,True)
            rounds=old.get("rounds")
            n=len(rounds) if isinstance(rounds,list) else 0
            # Verify the entire previous prefix from the supplied reports;
            # a changed report, skipped revision or truncated history is held.
            if n<1 or revision!=n or len(reports)!=n+2:
                return outcome("HOLD_HISTORY_SEQUENCE",revision)
            prefix=compact(review_quality_history(base_sha,reports[:-1],
                                expected_suite_sha256=expected_suite_sha256))
            if old!=prefix:
                return outcome("HOLD_HISTORY_PREFIX_MISMATCH",revision)
        else:
            revision=0
            if len(reports)!=2:
                return outcome("HOLD_HISTORY_SEQUENCE",revision)
        state=store.append(key,proposed,expected_revision=revision)
        if state not in {"COMMITTED","ALREADY_CURRENT"}:
            return outcome("HOLD_CHECKPOINT_REVISION",revision)
        confirmed=store.current(key)
        if not confirmed or confirmed["revision"]!=revision+1 or confirmed["payload"]!=proposed:
            return outcome("HOLD_CHECKPOINT_CONFIRMATION",revision)
        return outcome("RETAINED_FOR_REVIEW",confirmed["revision"],True)


def retain_scoped_patch_review(request,path,baseline,patch,*,expected_base_sha256):
    """Persist an immutable review receipt, not source bytes or a write grant.

    Explicit stopped QA only; the authorized operator supplies the independently
    obtained exact-revision baseline. Competing candidates are individually
    retained and held together for independent resolution.
    """
    import os
    from knowledge_ledger import LedgerUnavailable
    from task_checkpoint_store import configured_task_checkpoints
    from qa.evolution_safety import digest, scoped_patch_review
    if (os.environ.get("VERCEL_ENV")!="qa"
            or os.environ.get("HDVIA_AUTOMATION_STOP")!="1"
            or os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND")!="postgres"):
        raise LedgerUnavailable("Stopped isolated QA required for patch review")
    review=scoped_patch_review(request,path,baseline,patch,expected_base_sha256=expected_base_sha256)
    key="qa:scoped-patch:"+review["patch_review_id"]
    scope=(review["base_sha"],review["path"],review["target"])
    scope_key="qa:patch-scope:"+digest(scope)
    store=configured_task_checkpoints()
    def outcome(state,revision,retained=False,conflicts=()):
        return {"state":state,"checkpoint_key":key,"checkpoint_revision":revision,
                "patch_review_id":review["patch_review_id"],"review_state":review["state"],
                "conflicting_review_ids":list(conflicts),
                "retained":retained,"independent_runner_verified":False,
                "execution_authorized":False,"source_write_authorized":False,
                "integration_authorized":False,"publication_authorized":False,
                "release_authorized":False,"quality_gaps_closed":0}
    with store.catalog_execution_guard(key) as acquired, store.catalog_execution_guard(scope_key) as scope_acquired:
        if not acquired or not scope_acquired:
            return outcome("HOLD_CHECKPOINT_BUSY",None)
        limit=32
        peers=store.scoped_patch_reviews(*scope,limit=limit+1)
        if len(peers)>limit:
            return outcome("HOLD_PATCH_SCOPE_LIMIT",None)
        conflicts=[]
        for peer_key,revision,payload in peers:
            peer_id=payload.get("patch_review_id")
            if (revision!=1 or not isinstance(peer_id,str)
                    or peer_key!="qa:scoped-patch:"+peer_id
                    or any(not isinstance(payload.get(k),str) or not re.fullmatch(r"[0-9a-f]{64}",payload[k])
                           for k in ("base_sha256","candidate_sha256"))
                    or digest({k:v for k,v in payload.items() if k!="patch_review_id"})!=peer_id):
                return outcome("HOLD_CHECKPOINT_MISMATCH",revision)
            if payload["base_sha256"]!=review["base_sha256"]:
                return outcome("HOLD_PATCH_SCOPE_BASE_MISMATCH",None)
            if payload["candidate_sha256"]!=review["candidate_sha256"]:
                conflicts.append(peer_id)
        prior=store.current(key)
        if prior:
            if prior["revision"]==1 and prior["payload"]==review:
                if conflicts:
                    return outcome("HOLD_COMPETING_PATCH_REVIEW",1,True,conflicts)
                return outcome("ALREADY_RETAINED",1,True)
            return outcome("HOLD_CHECKPOINT_MISMATCH",prior["revision"])
        if len(peers)==limit:
            return outcome("HOLD_PATCH_SCOPE_LIMIT",None)
        if store.append(key,review,expected_revision=0)!="COMMITTED":
            return outcome("HOLD_CHECKPOINT_REVISION",0)
        confirmed=store.current(key)
        if not confirmed or confirmed["revision"]!=1 or confirmed["payload"]!=review:
            return outcome("HOLD_CHECKPOINT_CONFIRMATION",0)
        if conflicts:
            return outcome("HOLD_COMPETING_PATCH_REVIEW",1,True,conflicts)
        return outcome("RETAINED_FOR_REVIEW",1,True)


def request_improvement_review(audit):
    """Map request-local diagnostics to existing improvement responsibilities.

    No raw text, entity identifiers, durable task creation, score change or
    repair authorization. An independent exact-revision review is required
    before any diagnostic becomes a proposed repair.
    """
    if not isinstance(audit, dict):
        raise ValueError("invalid request audit")
    meta=audit.get("metacognition") or {}
    quality=audit.get("quality_review") or {}
    feedback=audit.get("research_feedback") or {}
    if not all(isinstance(x,dict) for x in (meta,quality,feedback)):
        raise ValueError("invalid diagnostic")
    if (meta.get("truth_verified") is not False
            or meta.get("execution_authorized") is not False
            or meta.get("publication_authorized") is not False
            or quality.get("publication_authorized") is not False
            or quality.get("verified_truth") is not False):
        raise ValueError("unsafe diagnostic")
    mapping={
        "RESOLVE_CONFLICT":"EVIDENCE_AND_SCOPE_REVIEW",
        "REVIEW_SCOPE":"INTENT_OR_IDENTITY_REVIEW",
        "REVIEW_GUIDE_DELIVERY":"EDITORIAL_QUALITY_REVIEW",
        "RETRIEVE_MISSING_EVIDENCE":"EVIDENCE_AND_SCOPE_REVIEW",
        "INDEPENDENT_QUALITY_REVIEW":None,
    }
    actions=quality.get("review_actions")
    if (not isinstance(actions,list) or not actions or len(actions)>len(mapping)
            or any(not isinstance(a,str) or a not in mapping for a in actions)):
        raise ValueError("invalid review actions")
    routes=[]
    if feedback.get("state") in {"HOLD_FEEDBACK_UNAVAILABLE","HOLD_FEEDBACK_RECONCILIATION"}:
        routes.append("ANSWER_EXECUTION_REPAIR")
    state=meta.get("state")
    if state=="SCOPE_UNCERTAIN":
        routes.append("INTENT_OR_IDENTITY_REVIEW")
    elif state=="CONFLICT":
        routes.append("EVIDENCE_AND_SCOPE_REVIEW")
    elif state=="INSUFFICIENT_OBSERVATION":
        routes.append("ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW")
    for action in actions:
        route=mapping[action]
        if route is not None:
            routes.append(route)
    tasks=[]
    for route in dict.fromkeys(routes):
        process,related=REPAIR_OWNERS[route]
        tasks.append({"route":route,"process_id":process,
                      "related_process_ids":list(related),
                      **owner_for(process),
                      "state":"EXACT_REVISION_AND_INDEPENDENT_REVIEW_REQUIRED",
                      "execution_authorized":False,"publication_authorized":False})
    return {"mode":"LOCAL_DIAGNOSTIC_ROUTING_ONLY","tasks":tasks,
            "revision_bound":False,"persisted":False,"quality_gaps_closed":0,
            "score_delta":0,"execution_authorized":False,
            "publication_authorized":False,"release_authorized":False,
            "data_acquisition_authorized":False}


def _fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,
        separators=(",",":"),allow_nan=False).encode()).hexdigest()


def review_guide_curriculum(sha, request):
    """Route development gaps and checkpoint recovery through existing owners."""
    from qa.evolution_safety import FLAGS, require
    from qa.guide_curriculum import GuideCurriculum, review

    require(isinstance(request, dict)
            and set(request) == {"curriculum", "expected_curriculum_sha256", "split", "rounds"}
            and isinstance(request["curriculum"], GuideCurriculum), "Pinned guide curriculum required")
    outcome = review(request["curriculum"], sha, request["split"], request["rounds"],
                     expected_curriculum_sha256=request["expected_curriculum_sha256"])
    if request["split"] == "acceptance":
        return {**outcome, "tasks": []}

    routes = {
        "reasoning": "ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW",
        "conversation": "INTENT_OR_IDENTITY_REVIEW",
        "history_culture_geography": "EVIDENCE_AND_SCOPE_REVIEW",
        "narration": "EDITORIAL_QUALITY_REVIEW",
        "tour_operations": "ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW",
        "incident_response": "LIVE_PROVIDER_AND_FRESHNESS_REVIEW",
        "multimodal": "IMAGE_IDENTITY_AND_RIGHTS_REVIEW",
        "evidence_security": "EVIDENCE_AND_SCOPE_REVIEW",
    }
    tasks = []
    for category, gap in sorted(outcome["development_gaps"].items()):
        route = routes[category]
        process, related = REPAIR_OWNERS[route]
        tasks.append({"route": route, "process_id": process, "related_process_ids": list(related),
                      "category": category, **gap,
                      "state": "INDEPENDENT_REVIEW_AND_SAME_CURRICULUM_RETEST_REQUIRED", **FLAGS})
    if outcome["pending"]:
        tasks.append({"process_id": "28", "related_process_ids": ["24", "19", "10"],
                      "state": "REPLAY_FROM_LAST_PINNED_BATCH",
                      **outcome["rounds"][-1], **FLAGS})
    return {**outcome, "tasks": [{
        **task, "task_id": "evolution:" + _fingerprint([sha, outcome["curriculum_sha256"], task]),
        "target_sha": sha, "curriculum_sha256": outcome["curriculum_sha256"],
    } for task in tasks]}


def review_guide_training(sha, history):
    """Replay exact synthetic practice receipts as Project 180 review work.

    The maintainer supplies the suite digest and reports from reviewed QA
    runs. A reproduced receipt is advisory, with no attestation of its runner,
    revision ancestry or changes to a model, knowledge base or release score.
    """
    from qa.evolution_safety import FLAGS, MAX_QUALITY_ROUNDS, require, sha as exact_sha
    from qa.guide_fixture_benchmark import (
        CASES, FAILURE_CODES, PHASES, VERSION, expected_fulfilment,
    )

    require(isinstance(history, dict) and set(history) == {"reports", "suite_sha256"},
            "Exact guide practice history required")
    reports, suite = history["reports"], history["suite_sha256"]
    require(isinstance(suite, str) and re.fullmatch(r"[0-9a-f]{64}", suite)
            and isinstance(reports, list) and 1 <= len(reports) <= MAX_QUALITY_ROUNDS,
            "Invalid guide practice history")
    flags = ("independent_factual_review", "independent_editorial_review", "release_authorized")
    report_fields = {"version", "target_sha", "suite_sha256", "phase", "cases",
                     "controls_pass", "synthetic_requests_fulfilled", "rows", *flags}
    checks = []
    receipts = {}
    phase = None
    for report in reports:
        require(isinstance(report, dict) and set(report) == report_fields,
                "Invalid guide practice receipt")
        revision = report["target_sha"]
        phase = phase or report["phase"]
        rows = report["rows"]
        require(exact_sha(revision) and revision not in receipts
                and report["version"] == VERSION and report["suite_sha256"] == suite
                and phase in PHASES and report["phase"] == phase
                and report["cases"] == len(CASES) and isinstance(rows, list)
                and len(rows) == len(CASES) and all(report[key] is False for key in flags),
                "Changed or unsafe guide practice scope")
        failures = set()
        for ident, row in zip(CASES, rows, strict=True):
            require(isinstance(row, dict)
                    and set(row) == {"case_id", "controls_pass", "request_fulfilled", "failure_codes"}
                    and row["case_id"] == ident, "Changed guide practice case inventory")
            codes = row["failure_codes"]
            require(isinstance(codes, list) and len(codes) <= len(FAILURE_CODES)
                    and all(isinstance(code, str) and code in FAILURE_CODES for code in codes)
                    and len(codes) == len(set(codes))
                    and row["controls_pass"] is (not codes)
                    and row["request_fulfilled"] is (not codes and expected_fulfilment(ident, phase)),
                    "Inconsistent guide practice case outcome")
            failures.update((ident, code) for code in codes)
        for total, field in (("controls_pass", "controls_pass"),
                             ("synthetic_requests_fulfilled", "request_fulfilled")):
            require(type(report[total]) is int and report[total] == sum(row[field] for row in rows),
                    "Inconsistent guide practice totals")
        receipts[revision] = _fingerprint(report)
        checks.append(failures)
    require(revision == sha, "Stale guide practice history")

    historical_regressions, open_regressions = set(), set()
    rounds = []
    for candidate, previous, current in zip(list(receipts)[1:], checks[:-1], checks[1:], strict=True):
        regressed = current - previous
        improved = previous - current
        rounds.append({"target_sha": candidate, "receipt_sha256": receipts[candidate],
                       "improved_case_ids": sorted({case for case, _ in improved}),
                       "regressed_case_ids": sorted({case for case, _ in regressed})})
        historical_regressions.update(regressed)
        open_regressions.difference_update(improved)
        open_regressions.update(regressed)
    state = ("BASELINE_REVIEW_REQUIRED" if not rounds else
             "HOLD_REGRESSION" if open_regressions else
             "HOLD_PRIOR_REGRESSION_REVIEW" if historical_regressions else
             "IMPROVEMENT_REVIEW_REQUIRED" if checks[0] - checks[-1] else
             "HOLD_NO_MEASURED_IMPROVEMENT")
    by_route = {}
    for row in reports[-1]["rows"]:
        if row["request_fulfilled"]:
            continue
        ident = row["case_id"]
        codes = row["failure_codes"]
        if "ANSWER_EXECUTION_FAILED" in codes:
            route = "ANSWER_EXECUTION_REPAIR"
        elif ident in {"G01", "G02"}:
            route = "EDITORIAL_QUALITY_REVIEW"
        elif ident == "E02":
            route = "IMAGE_IDENTITY_AND_RIGHTS_REVIEW"
        elif ident in {"O01", "O02", "S01"}:
            route = "LIVE_PROVIDER_AND_FRESHNESS_REVIEW"
        elif "VISIBLE_DELIVERY_CONTRACT" in codes:
            route = "ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW"
        else:
            route = "EVIDENCE_AND_SCOPE_REVIEW"
        by_route.setdefault(route, []).append({
            "case_id": ident, "failure_codes": sorted(codes), "controls_pass": row["controls_pass"],
        })
    tasks = []
    for route, cases in sorted(by_route.items()):
        process, related = REPAIR_OWNERS[route]
        tasks.append({
            "task_id": "evolution:" + _fingerprint([receipts[sha], route, cases]),
            "route": route, "process_id": process, "related_process_ids": list(related),
            "cases": cases, "state": "INDEPENDENT_REVIEW_AND_SAME_FIXTURE_RETEST_REQUIRED",
            "suite_sha256": suite, "target_sha": sha,
            "data_acquisition_authorized": False, **FLAGS,
        })
    return {
        "mode": "SYNTHETIC_GUIDE_TRAINING_REVIEW", "state": state,
        "base_sha": next(iter(receipts)), "target_sha": sha, "suite_sha256": suite,
        "phase": phase, "receipt_sha256_by_revision": receipts, "rounds": rounds, "tasks": tasks,
        "historical_regression_case_ids": sorted({case for case, _ in historical_regressions}),
        "open_regression_case_ids": sorted({case for case, _ in open_regressions}),
        "controls_pass": reports[-1]["controls_pass"],
        "synthetic_requests_fulfilled": reports[-1]["synthetic_requests_fulfilled"],
        "independent_runner_verified": False, "integration_authorized": False,
        "data_acquisition_authorized": False, "project_180_authorized": False,
        "formal_acceptance": "LOCKED", "model_weights_changed": False,
        "quality_gaps_closed": 0, "score_delta": 0, **FLAGS,
    }


def quality_feedback_plan(sha, report):
    """Derive bounded work groups from the exact 300-case QA artifact.

    Do not turn user text into research commands, close a gap, or alter the
    existing release score. The case hashes link to the independent artifact.
    """
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("exact commit SHA required")
    from qa.score_policy import RUBRIC_VERSION
    if (not isinstance(report,dict) or report.get("target_sha")!=sha
            or report.get("review_version") != RUBRIC_VERSION
            or report.get("questions_evaluated")!=300
            or type(report.get("passed")) is not int or not 0<=report["passed"]<=300):
        raise ValueError("invalid exact QA report")
    cases=report.get("quality_checks")
    failures=report.get("failures")
    if (not isinstance(cases,list) or len(cases)!=300 or not isinstance(failures,list)
            or len(failures)!=300-report["passed"]):
        raise ValueError("incomplete QA report")
    def identity(row,domain):
        if not isinstance(row,dict):
            raise ValueError("invalid case")
        fields=[row.get("entity_name"),row.get(domain),row.get("query")]
        if any(not isinstance(x,str) or not x or len(x)>50000 for x in fields):
            raise ValueError("invalid case identity")
        return _fingerprint(fields)
    failed={identity(row,"expected_domain") for row in failures}
    if len(failed)!=len(failures):
        raise ValueError("duplicate failures")
    seen=set(); groups={}
    for case in cases:
        cid=identity(case,"domain")
        if cid in seen or type(case.get("ok")) is not bool or case["ok"]==(cid in failed):
            raise ValueError("inconsistent QA case")
        seen.add(cid)
        routes=case.get("repair_routes",[])
        if not isinstance(routes,list) or len(routes)>len(REPAIR_OWNERS) or any(
                not isinstance(r,str) or r not in REPAIR_OWNERS for r in routes):
            raise ValueError("invalid repair route")
        editorial=case.get("editorial") or {}
        if not isinstance(editorial,dict):
            raise ValueError("invalid editorial receipt")
        flags=editorial.get("flags",[])
        if not isinstance(flags,list) or any(not isinstance(v,str) for v in flags):
            raise ValueError("invalid editorial flags")
        actionable=set(routes)
        if set(flags)&{"REVIEW_EXACT_REPETITION","REVIEW_PARAGRAPH_READABILITY","REVIEW_EMPTY_BODY"}:
            actionable.add("EDITORIAL_QUALITY_REVIEW")
        if not case["ok"] and not actionable:
            actionable.add("UNCLASSIFIED_REVIEW")
        for route in actionable:
            groups.setdefault(route,[]).append(cid)
    if not failed<=seen or sum(not c["ok"] for c in cases)!=len(failed):
        raise ValueError("QA inventory mismatch")
    tasks=[]
    for route,ids in sorted(groups.items(),key=lambda x:(REPAIR_OWNERS[x[0]][0]!="28",-len(x[1]),x[0])):
        process,owners=REPAIR_OWNERS[route]
        tasks.append({"task_id":"evolution:"+_fingerprint([sha,route,sorted(ids)]),
            "process_id":process,"related_process_ids":list(owners),"route":route,
            "case_ids":sorted(ids),"case_count":len(ids),"state":"REVIEW_AND_TEST_REQUIRED",
            "execution_authorized":False,"publication_authorized":False})
    # Process 27 can request a bounded, independently reviewed code proposal.
    # No case text, executable commands, source credentials or write grants.
    from qa.evolution_safety import proposal_request
    for task in tasks:
        if task["route"] in {"RETRIEVAL_RUNTIME_REPAIR","ANSWER_EXECUTION_REPAIR",
                             "ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW"}:
            task["code_proposal_request"]=proposal_request(sha,task["task_id"],task["route"])
    return {"target_sha":sha,"mode":"ACTUAL_QA_FEEDBACK_PLANNED","qa_report_sha256":_fingerprint(report),
        "evaluated":300,"passed":report["passed"],"unresolved":len(failed),
        "tasks":tasks,"quality_gaps_closed":0,"score_delta":0,"formal_acceptance":"LOCKED",
        "project_180_authorized":False,"production_write":False,"release_authorized":False}

def preview_recovery_plan(sha, rows):
    """Route exact independent review receipts without repeating provider work.

    Store only task IDs and reason codes in the existing review checkpoint.
    Changed receipts must be re-read next cycle; no automatic mutation.
    """
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("exact commit SHA required")
    if not isinstance(rows,list) or len(rows)>6:
        raise ValueError("invalid review window")
    seen=set(); tasks=[]
    for row in rows:
        if (not isinstance(row,dict) or any(row.get(k) is not False for k in
                ("quality_gap_closed","publication_authorized","execution_authorized","source_read_authorized"))
                or row.get("review_only") is not True):
            raise ValueError("unsafe review receipt")
        tid,state=row.get("task_id"),row.get("state")
        if (not isinstance(tid,str) or not 0<len(tid)<=200 or tid in seen
                or not isinstance(state,str) or not 0<len(state)<=100):
            raise ValueError("invalid review identity")
        seen.add(tid)
        recover=state in {"HOLD_MISSING_CURRENT_COMPLETION","HOLD_COMPLETION_CHANGED_DURING_REVIEW",
            "HOLD_COMPLETION_CHANGED_DURING_RETEST","HOLD_LEDGER_CHANGED_DURING_RETEST",
            "HOLD_CURRENT_REVISION_MISMATCH","HOLD_MISSING_EXACT_CONSUMER_RECEIPT"}
        editorial=row.get("editorial") or {}
        if not isinstance(editorial,dict):
            raise ValueError("invalid editorial diagnostic")
        if editorial.get("reference_state")=="HOLD_MISSING_DURABLE_REFERENCE":
            recover=True
        task={"task_id":tid,"process_id":"28" if recover else "27",
            "reason":state,"next_action":"RECONCILE_CURRENT_CHECKPOINT_BEFORE_RETRY" if recover
                else "REVIEW_EVIDENCE_OR_ACTUAL_ANSWER",
            "execution_authorized":False,"publication_authorized":False}
        if (not recover and state=="HOLD_RESEARCH_OR_EDITORIAL_REVIEW"
                and row.get("next_action")=="REVIEW_MISSING_EVIDENCE"
                and editorial.get("editorial_action")=="EXACT_EVIDENCE_REQUIRED"):
            # A missing-evidence receipt must produce a specific recovery
            # request, not return to the generic editorial queue indefinitely.
            # It is not permission to execute or to reuse a stale task.
            receipt=row.get("receipt_sha256")
            cid,rid=row.get("completion_id"),row.get("record_id")
            valid=(re.fullmatch(r"r:[0-9a-f]{20}",tid)
                   and isinstance(cid,str) and re.fullmatch(r"rc:[0-9a-f]{24}",cid)
                   and isinstance(rid,str) and re.fullmatch(r"rcr:[0-9a-f]{24}",rid)
                   and isinstance(receipt,str) and re.fullmatch(r"[0-9a-f]{64}",receipt)
                   and row.get("actual_answer_retested") is False
                   and editorial.get("claim_verified") is False
                   and editorial.get("identity_verified") is False
                   and editorial.get("source_access_granted") is False
                   and editorial.get("publication_authorized") is False)
            if not valid:
                task.update(process_id="28",next_action="RECONCILE_CURRENT_CHECKPOINT_BEFORE_RETRY")
            else:
                reference=editorial.get("reference_state")
                if reference=="NO_EXACT_REFERENCE_LOCATOR":
                    action="PLAN_ALTERNATE_SOURCE_DISCOVERY"
                elif reference=="EXACT_REFERENCE_METADATA_CONFIRMED_NOT_VERIFIED":
                    action="PLAN_SCOPED_EVIDENCE_VERIFICATION"
                else:
                    action="RECONCILE_REFERENCE_BEFORE_RETRY"
                task.update(process_id="28",next_action=action,
                    recovery_request={
                        "target_sha":sha,"task_id":tid,"completion_id":cid,
                        "record_id":rid,"receipt_sha256":receipt,
                        "request_kind":action,
                        "required_processes":["02","03","04","10","28"],
                        "source_policy":"RECHECK_IDENTITY_AND_APPROVED_SOURCE_REGISTRY",
                        "max_tasks":1,"state":"HOLD_TRUSTED_EXECUTOR_REVIEW",
                        "execution_authorized":False,"source_read_authorized":False,
                        "publication_authorized":False,"quality_gap_closed":False})
        # A traceable answer retest is a scoped observation, not a quality
        # acceptance. Bind its diagnostic to the exact reviewed receipt and
        # current claim revision. Missing or contradictory metadata must go
        # back to checkpoint reconciliation, never an editorial-only queue.
        if state=="TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED" and not recover:
            valid=(all(row.get(k) is True for k in ("actual_answer_retested",
                       "exact_revision_delivered","revision_unchanged","contract_pass"))
                   and row.get("scope_review")=="TRACEABLE_SCOPE"
                   and isinstance(row.get("knowledge_id"),str) and 0<len(row["knowledge_id"])<=200
                   and type(row.get("revision")) is int and row["revision"]>0
                   and all(isinstance(row.get(k),str) and re.fullmatch(r"[0-9a-f]{64}",row[k])
                           for k in ("receipt_sha256","answer_sha256"))
                   and all(isinstance(row.get(k),str) and 0<len(row[k])<=200
                           for k in ("completion_id","record_id")))
            if valid:
                task["review_target"]={
                    "target_sha":sha,"completion_id":row["completion_id"],
                    "record_id":row["record_id"],"receipt_sha256":row["receipt_sha256"],
                    "knowledge_id":row["knowledge_id"],"revision":row["revision"],
                    "answer_sha256":row["answer_sha256"],
                    "route":"EDITORIAL_QUALITY_REVIEW",
                    "state":"INDEPENDENT_EDITORIAL_REVIEW_REQUIRED",
                    "execution_authorized":False,"publication_authorized":False,
                    "quality_gap_closed":False}
            else:
                task.update(process_id="28",next_action="RECONCILE_CURRENT_CHECKPOINT_BEFORE_RETRY")
        if "recovery_request" in task:
            from qa.evolution_safety import recovery_key
            task["recovery_request"]["recovery_key"]=recovery_key(task["recovery_request"])
        tasks.append(task)
    return {"target_sha":sha,"mode":"INDEPENDENT_REVIEW_FEEDBACK_PLANNED","tasks":tasks,
        "quality_gaps_closed":0,"score_delta":0,"release_authorized":False,
        "production_write":False,"project_180_authorized":False}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sha", required=True)
    for flag in ("self-qa", "integrity", "threshold", "regression", "learning"):
        p.add_argument("--" + flag, choices=sorted(OUTCOMES), default="unknown")
    p.add_argument("--qa-report", type=Path)
    p.add_argument("--guide-training-history", type=Path,
                   help="Reviewed synthetic guide practice receipts and pinned suite digest")
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    guide_history = None
    if a.guide_training_history is not None:
        with a.guide_training_history.open("rb") as stream:
            raw_history = stream.read(128_001)
        if len(raw_history) > 128_000:
            p.error("Guide training history exceeds 128000 bytes")
        guide_history = json.loads(raw_history)
        if not isinstance(guide_history, dict):
            p.error("Expected a guide training history object")
    report = plan(a.sha, self_qa=a.self_qa, integrity=a.integrity,
                  threshold=a.threshold, regression=a.regression, learning=a.learning,
                  guide_training_history=guide_history)
    if a.qa_report is not None:
        if not a.qa_report.is_file():
            report["actual_qa_feedback"]={"mode":"HOLD_MISSING_QA_REPORT","tasks":[]}
        else:
            report["actual_qa_feedback"]=quality_feedback_plan(a.sha,json.loads(a.qa_report.read_text(encoding="utf-8")))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"sha": report["sha"], "inventory_total": 28,
                      "open_checks": len(report["actions"]),
                      "formal_acceptance": "LOCKED"}))


if __name__ == "__main__":
    main()


def clean_batch_feedback(sha, observation):
    """Route clean QA receipt gaps to existing processes 24, 27 and 28."""
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("exact commit SHA required")
    if (not isinstance(observation,dict)
            or observation.get("runtime_accepted") is not False
            or observation.get("independent_monitor_verified") is not False
            or observation.get("execution_authorized") is not False
            or type(observation.get("revision")) is not int
            or observation["revision"]<0
            or type(observation.get("confirmed_completions")) is not int
            or not 0<=observation["confirmed_completions"]<=4):
        raise ValueError("invalid clean QA receipt")
    state=observation.get("state")
    if not isinstance(state,str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,95}",state):
        raise ValueError("invalid clean QA state")
    held=state.startswith("HOLD_")
    if not held and state not in {"NO_BATCH_RECEIPT","BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED","ARCHIVED_EDITORIAL_REVIEW_REQUIRED"}:
        raise ValueError("unknown clean QA state")
    action=("RECONCILE_DURABLE_CHECKPOINT" if held else
            "COLLECT_MISSING_EXECUTION_EVIDENCE" if state=="NO_BATCH_RECEIPT" else
            "REVIEW_EXACT_CANDIDATE_OUTCOMES")
    return {"target_sha":sha,"receipt_revision":observation["revision"],
            "state":state,"process_id":"28" if held else "27",
            "support_process_ids":["24","19","10","22"],
            "next_action":action,"execution_authorized":False,
            "publication_authorized":False,"release_authorized":False,
            "independent_monitor_verified":False,"quality_gaps_closed":0}


def local_interoperability_review(request, *, sha):
    """Offline JSON-RPC discovery/status subset for future MCP/A2A adapters.

    Never accepts tool execution, a URL, user content, or remote task input.
    This is not an MCP server, an A2A endpoint, or protocol conformance.
    """
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("exact commit SHA required")
    request_id = request.get("id") if isinstance(request,dict) else None
    if type(request_id) not in (int,str) or (isinstance(request_id,str) and
            not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}",request_id)):
        request_id = None
    def error(code,message):
        return {"jsonrpc":"2.0","id":request_id,"error":{"code":code,"message":message}}
    if (request_id is None or not isinstance(request,dict)
            or set(request)!={"jsonrpc","id","method","params"}
            or request["jsonrpc"]!="2.0" or not isinstance(request["params"],dict)):
        return error(-32600,"Invalid request")
    method, params = request["method"],request["params"]
    if method=="tools/list" and not params:
        payload={"tools":[]}
    elif method=="tasks/get" and set(params)=={"id"}:
        pid=params["id"]
        if not isinstance(pid,str) or pid not in PROCESS_IDS:
            return error(-32602,"Unknown local process")
        # This is an internal review receipt, not a remotely executed task.
        payload={"id":pid,"sha":sha,"owner":owner_for(pid),
                 "state":"NOT_OBSERVED","acceptance":"NOT_VERIFIED",
                 "execution_authorized":False,"release_authorized":False}
    else:
        return error(-32601,"Method not available in offline review")
    return {"jsonrpc":"2.0","id":request_id,"result":payload}
