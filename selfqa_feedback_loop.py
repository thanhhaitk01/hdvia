"""Run the PR candidate feedback loop against retained data or approved offline replay."""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from threading import Lock
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import tempfile
from unittest.mock import patch

from selfqa_research_queue import build_handoff, digest, json_bytes, require, retained_review
from source_registry import allowed_for_auto

ATTEMPT_CAP = 16
RETRY_CAP = 2
SOURCE_CAP = 5  # Existing acquisition pipeline limit.


# Socket patches are process-wide. Overlapping cycles can finish out of
# order, so only the final exit may restore the original socket methods.
_offline_lock = Lock()
_offline_users = 0
_offline_patches = ExitStack()


@contextmanager
def offline():
    global _offline_users

    def deny(*args, **kwargs):
        raise OSError("Network unavailable in Self-QA feedback sandbox")

    with _offline_lock:
        if not _offline_users:
            with ExitStack() as pending:
                for name in ("connect", "connect_ex", "sendto"):
                    pending.enter_context(patch.object(socket.socket, name, deny))
                for name in ("create_connection", "getaddrinfo"):
                    pending.enter_context(patch.object(socket, name, deny))
                _offline_patches.enter_context(pending.pop_all())
        _offline_users += 1
    try:
        yield
    finally:
        with _offline_lock:
            _offline_users -= 1
            if not _offline_users:
                _offline_patches.close()


def save_checkpoint(path, state):
    raw = json_bytes(state)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return digest(raw)


def checked_json(raw, expected, name):
    require(expected is not None and digest(raw) == expected, f"{name} SHA-256 mismatch")
    return json.loads(raw)


def check_checkpoint(raw, expected, revision, ledger_raw):
    state = checked_json(raw, expected, "Checkpoint")
    require(state["version"] == 1 and state["revision"] == revision, "Stale checkpoint revision")
    require(digest(ledger_raw) == state.get("ledger_sha256"), "Sandbox ledger SHA-256 mismatch; reconciliation required")
    return state


def approve_replay(raw, expected, handoff):
    if raw is None:
        require(expected is None, "Missing approved replay input")
        return {}
    replay = checked_json(raw, expected, "Replay approval")
    require(replay["target_sha"] == handoff["target_sha"], "Replay target mismatch")
    require(replay["report_sha256"] == handoff["report_sha256"], "Replay report mismatch")
    tasks = replay["tasks"]
    plans = {p["task_id"]: p for p in handoff["research_plans"]}
    require(isinstance(tasks, dict) and set(tasks) <= set(plans),
            "Replay contains tasks outside the approved stable scope")
    for task_id, payload in tasks.items():
        require(isinstance(payload, dict) and payload and set(payload) <= {"collection", "answer"},
                "Invalid replay task")
        if "collection" in payload:
            validate_collection(plans[task_id], payload["collection"])
        if "answer" in payload:
            require(isinstance(payload["answer"], dict), "Invalid sandbox answer")
    return tasks


def validate_collection(plan, collection):
    allowed = [source for source in plan["sources"] if allowed_for_auto(source)][:SOURCE_CAP]
    sources, observations = collection.get("sources", []), collection.get("observations", [])
    keys = [source["source"] for source in sources]
    require(len(keys) <= SOURCE_CAP and len(keys) == len(set(keys)) and set(keys) <= set(allowed),
            "Replay exceeds approved provider scope")
    successful = {source["source"] for source in sources if source["result"].get("ok") is True}
    require(len(observations) <= SOURCE_CAP and all(
        row["source"] in successful and row["question"] == plan["question"]
        for row in observations), "Replay observation scope mismatch")


def collect(task, replay):
    if "collection" not in replay:
        reason, pointers = retained_review(task)
        return {"status": "UNVERIFIED"}, reason, pointers

    from evidence_engine import EvidenceEngine
    from internet_acquisition_pipeline import run
    from validation_brain import ValidationBrain

    collection = replay["collection"]

    class ReplayCollector:
        def collect(self, task, limit):
            return collection

    class PublicationDisabled:
        def promote(self, task, evidence):
            raise RuntimeError("Publication disabled in feedback sandbox")

    result = run(task, ReplayCollector(), ValidationBrain(), EvidenceEngine(),
                 PublicationDisabled(), source_limit=SOURCE_CAP)
    evidence = {**result["evidence"], "status": result["state"],
                "collection_sha256": digest(json_bytes(collection)),
                "source_outcomes": [{"source": row["source"], "status": row["status"]}
                                    for row in result["fetch"]["sources"]]}
    return evidence, result["state"], []


def comparison(task, baseline, replay):
    from self_qa_loop import evaluate_case

    after = evaluate_case(task["question"], task["domain"], replay["answer"])
    return {
        "before": {k: baseline[k] for k in ("ok", "failures")},
        "after": {k: after[k] for k in ("ok", "failures")},
        "scope": "APPROVED_SANDBOX_ONLY", "counts_toward_selfqa": False,
    }


def run_cycle(root, report_raw, handoff_raw, *, handoff_sha, expected_checkpoint, cycle_id,
              event_sha, checkout_sha, target_sha, replay_raw=None, replay_sha=None, paused=False):
    """Apply one operation to a local checkpoint using a caller-pinned prior digest.

    The caller supplies the SHA-256 from the last trusted run when restoring an artifact.
    """
    require(all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (event_sha, checkout_sha, target_sha)),
            "Invalid event, checkout or target SHA")
    require(bool(re.fullmatch(r"[A-Za-z0-9:_-]{1,100}", cycle_id)), "Invalid cycle ID")
    paused = paused or os.environ.get("HDVIA_AUTOMATION_STOP", "0") != "0"
    handoff = checked_json(handoff_raw, handoff_sha, "Handoff")
    with offline():
        require(handoff == build_handoff(report_raw, event_sha=event_sha, checkout_sha=checkout_sha,
                                        target_sha=target_sha), "Handoff/report provenance or scope mismatch")
        replay = approve_replay(replay_raw, replay_sha, handoff)
        root = Path(root).resolve() / "selfqa-feedback"
        root.mkdir(parents=True, exist_ok=True)
        with (root / "checkpoint.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return _apply(root, handoff, json.loads(report_raw), replay, handoff_sha,
                          expected_checkpoint, cycle_id, replay_sha, paused)


def validate_retained_plan(plan, prior):
    """A stable question ID is not an approval to reuse changed claim scope."""
    from research_brain import requested_claim_scopes, claim_qualifiers
    require(all(plan.get(k) == prior.get(k) for k in
                ("task_id", "question_id", "question", "domain", "entity",
                 "entity_id", "topic_id", "related_entity_id"))
            and requested_claim_scopes(plan) == requested_claim_scopes(prior)
            and claim_qualifiers(plan) == claim_qualifiers(prior),
            "Retained research scope changed; independent reconciliation required")


def _apply(root, handoff, report, replay, handoff_sha, expected_checkpoint, cycle_id, replay_sha, paused):
    from adaptive_research_engine import AdaptiveResearchEngine
    from continuous_learning_worker import run_once
    from research_completion_ledger import ResearchCompletionLedger
    from research_result_evaluator import ResearchResultEvaluator

    path = root / "checkpoint.json"
    sandbox = root / "sandbox"
    ledger_path = sandbox / "data/warehouse/research_completion_ledger.jsonl"
    revision = {k: handoff[k] for k in ("checkout_sha", "target_sha")}
    provenance = {**revision, "event_sha": handoff["event_sha"],
                  "report_sha256": handoff["report_sha256"], "handoff_sha256": handoff_sha}
    if path.exists():
        ledger_raw = ledger_path.read_bytes() if ledger_path.exists() else b""
        state = check_checkpoint(path.read_bytes(), expected_checkpoint, revision, ledger_raw)
    else:
        require(expected_checkpoint is None and not sandbox.exists(), "Missing checkpoint")
        state = {"version": 1, "revision": revision, "tasks": {}, "cycles": {},
                 "ledger_sha256": digest(b"")}

    inputs = {**provenance, "replay_sha256": replay_sha, "paused": paused}
    tasks, cycles = state["tasks"], state["cycles"]
    # Refuse a scope change before saving a new cycle, spending an attempt,
    # reading a replay collection, or attributing an old completion.
    for plan in handoff["research_plans"]:
        if plan["task_id"] in tasks:
            validate_retained_plan(plan, tasks[plan["task_id"]]["task"])
    cycle = cycles.setdefault(cycle_id, {"inputs": inputs})
    require(cycle["inputs"] == inputs, "Cycle ID reused with different inputs")
    if "result" in cycle:
        return {**cycle["result"], "checkpoint_sha256": expected_checkpoint, "replayed": True}

    previous = {task_id for task_id, entry in tasks.items() if "completion" in entry
                and entry["last_attempt_cycle"] != cycle_id}
    candidates = []
    for plan in handoff["research_plans"]:
        task_id = plan["task_id"]
        if task_id not in tasks:
            candidates.append({
                **plan, "place": plan["entity"], "coverage": 0.0,
                "sources": ["QA_PROVENANCE_NOT_CAPTURED"], "provenance": provenance,
                "publication_policy": "REVIEW_REQUIRED", "curator_approved_for_publication": False,
            })

    def remaining():
        return ATTEMPT_CAP - sum(entry["attempts"] for entry in tasks.values())

    # Persist cycle identity before the worker produces any sandbox files.
    save_checkpoint(path, state)
    if not paused and candidates and remaining() > 0:
        queued = run_once(candidates, sandbox_root=sandbox, task_cap=remaining())["tasks"]
        for task in queued:
            tasks[task["task_id"]] = {"task": task, "attempts": 0, "status": "QUEUED",
                                      "review_pending": True, "quality_gap": "OPEN"}
        save_checkpoint(path, state)

    baseline = {case["case_id"]: row for case, row in zip(handoff["cases"], report["failures"])}
    eligible_ids = [p["task_id"] for p in handoff["research_plans"]]
    for task_id in eligible_ids:
        entry = tasks.get(task_id)
        if paused or not entry:
            continue
        task = entry["task"]
        approved = replay.get(task_id, {})
        if (task_id in previous and entry["status"] in {"REVIEW_REQUIRED", "HOLD"}
                and "answer" in approved and "retest" not in entry):
            row = baseline[task["question_id"].removeprefix("selfqa:")]
            entry["retest"] = {**comparison(task, row, approved), "provenance": inputs, "cycle_id": cycle_id}
        if entry["status"] not in {"QUEUED", "RETRY_PENDING"} or entry.get("last_attempt_cycle") == cycle_id:
            continue
        if remaining() <= 0:
            continue

        # Debit before calling the collector so an interrupted run cannot gain attempts.
        entry["attempts"] += 1
        entry.update(last_attempt_cycle=cycle_id,
                     status="RETRY_PENDING" if entry["attempts"] < RETRY_CAP else "HOLD",
                     reason="INTERRUPTED_ATTEMPT")
        save_checkpoint(path, state)
        evidence, reason, pointers = collect(task, approved)
        decision = ResearchResultEvaluator().evaluate(
            task, evidence, AdaptiveResearchEngine().followups(task, evidence, max_questions=2)
            if evidence["status"] in {"CANDIDATE", "CONFLICT"} else [])
        completion = ResearchCompletionLedger(sandbox).mark(task, decision, evidence)
        status = "HOLD"
        if evidence["status"] == "CANDIDATE_REVIEW" or pointers:
            status = "REVIEW_REQUIRED"
        elif evidence["status"] == "LIVE_UNAVAILABLE" and entry["attempts"] < RETRY_CAP:
            status = "RETRY_PENDING"
        entry.update(status=status, reason=reason, pointers=pointers, decision=decision,
                     evidence={k: evidence[k] for k in ("status", "confidence", "source_families",
                                                        "collection_sha256", "source_outcomes") if k in evidence},
                     completion={k: completion[k] for k in ("completion_id", "record_id", "status")},
                     research_provenance=inputs, completed_cycle=cycle_id)
        state["ledger_sha256"] = digest(ledger_path.read_bytes() if ledger_path.exists() else b"")
        save_checkpoint(path, state)

    scoped = [tasks[task_id] for task_id in eligible_ids if task_id in tasks]
    result = {
        "policy": "SELFQA_CANDIDATE_FEEDBACK_OFFLINE", "cycle_id": cycle_id, "provenance": inputs,
        "status": "PAUSED" if paused else ("BUDGET_EXHAUSTED" if remaining() <= 0 else "REVIEW_REQUIRED"),
        "eligible": len(eligible_ids), "candidate": len(scoped),
        "executed": sum("completion" in row for row in scoped),
        "executed_this_cycle": sum(row.get("completed_cycle") == cycle_id for row in scoped),
        "candidate_review": sum(row.get("evidence", {}).get("status") == "CANDIDATE_REVIEW" for row in scoped),
        "verified": 0, "published": 0, "re_tested": sum("retest" in row for row in scoped),
        "attempts_remaining": remaining(), "external_calls": 0,
        "selfqa_evaluated": handoff["evaluated"], "selfqa_passed": handoff["passed"],
        "selfqa_score_delta": 0, "quality_gaps_closed": 0, "formal_acceptance": "LOCKED",
        "hold_lanes": {k: v for k, v in handoff["lanes"].items() if k.startswith("HOLD_")},
        "outcomes": [
            {**{key: row["task"][key] for key in ("task_id", "question_id", "task_key")},
             "status": row["status"], "review_pending": row["review_pending"],
             "quality_gap": row["quality_gap"], "retest": row.get("retest")}
            for row in scoped
        ],
    }
    from adaptive_learning_review import cycle_review
    result["adaptive_learning_review"] = cycle_review(scoped, eligible_ids)
    cycle["result"] = result
    state["ledger_sha256"] = digest(ledger_path.read_bytes() if ledger_path.exists() else b"")
    return {**result, "checkpoint_sha256": save_checkpoint(path, state), "replayed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "report", "handoff"):
        parser.add_argument(name, type=Path)
    for name in ("handoff-sha", "cycle-id", "event-sha", "checkout-sha", "target-sha"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--expected-checkpoint", help="Digest from the last trusted cycle result when resuming")
    parser.add_argument("--replay", type=Path, help="Approved local JSON scoped to this report and its task IDs")
    parser.add_argument("--replay-sha", help="SHA-256 pinned by the sandbox approver")
    parser.add_argument("--paused", action="store_true")
    args = parser.parse_args()
    result = run_cycle(args.root, args.report.read_bytes(), args.handoff.read_bytes(),
                       handoff_sha=args.handoff_sha, expected_checkpoint=args.expected_checkpoint,
                       cycle_id=args.cycle_id, event_sha=args.event_sha, checkout_sha=args.checkout_sha,
                       target_sha=args.target_sha, replay_raw=args.replay.read_bytes() if args.replay else None,
                       replay_sha=args.replay_sha, paused=args.paused)
    print(json_bytes(result).decode(), end="")


if __name__ == "__main__":
    main()
