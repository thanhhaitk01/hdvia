"""Read-only production diagnostic for the fixed public Self-QA catalogue.

The server scores each answer with the existing evaluator. Nothing here
publishes knowledge, changes a training checkpoint or certifies a release.
"""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import re
from time import monotonic, perf_counter

import online_review_metrics as metrics
import online_gap_review as gaps
from request_timing import trace_phases

from qa.score_policy import RUBRIC_VERSION, TOTAL
from selfqa_catalog import CATALOG_SHA, PLACES, catalog

MAX_CASES = 20
STATUS = "LIVE_CATALOG_PAGE_COMPLETE"
COUNTERS = ("evaluated", "ledger_reads", "not_requested", "with_evidence", "passed")
FLAGS = {"publication_authorized": False, "release_authorized": False,
         "training_credit": False}


def hold(reason):
    return {"ok": False, "status": reason, "evaluated": 0, **FLAGS}


@lru_cache(maxsize=1)
def _inventory():
    """Use the same question/domain pairing as SelfQALoop.run_many."""
    from question_brain import QuestionBrain
    brain = QuestionBrain()
    count, extra = divmod(TOTAL, len(PLACES))
    rows = tuple((name, row["question"].strip(), row["domain"].upper())
                 for i, (name, code) in enumerate(PLACES)
                 for row in brain.generate({"name": name, "entity_id": "selfqa-" + code},
                                           limit=count + (i < extra)))
    if tuple(q for _, q, _ in rows) != catalog():
        raise ValueError("Unexpected Self-QA inventory")
    return rows


@lru_cache(maxsize=1)
def cases():
    return tuple((q, domain) for _, q, domain in _inventory())


def valid_window(offset, limit):
    return (type(offset) is int and type(limit) is int and limit == MAX_CASES
            and offset in range(0, TOTAL, MAX_CASES) and offset + limit <= TOTAL)


def identity(sha, offset, snapshot):
    return {"ok": True, "status": STATUS, "sha": sha, "catalog_sha": CATALOG_SHA,
            "rubric": RUBRIC_VERSION, "authority": "PRODUCTION_READER",
            "snapshot_sha256": snapshot, "offset": offset, **FLAGS}


def review(*, sha, expected_sha, approved_rows, answer, enabled, limit, offset, snapshot):
    """Process one fixed window using the preflight's read-only claim view."""
    from knowledge_layer import (load_typed_claims, observe_ledger_reads,
                                 request_knowledge_diagnostic)
    from qa.frozen_answer_scope import live_probe_scope, review_claims
    from self_qa_loop import evaluate_case

    if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{40}", sha) or sha != expected_sha:
        return hold("HOLD_VERSION_MISMATCH")
    if not valid_window(offset, limit):
        return hold("HOLD_INVALID_WINDOW")
    if not enabled():
        return hold("HOLD_DISABLED")
    diagnostic = request_knowledge_diagnostic()
    if (diagnostic.get("authority") != "PRODUCTION_READER"
            or diagnostic["state"] != "LEDGER_VIEW_AVAILABLE"
            or not approved_rows or approved_rows != load_typed_claims()):
        return hold("HOLD_LEDGER_UNAVAILABLE")
    # Production orders by claim ID. Include content, revisions and evidence,
    # so a changed public view in a later request invalidates the entire run.
    current = hashlib.sha256(json.dumps(approved_rows, sort_keys=True, allow_nan=False,
                                        separators=(",", ":")).encode()).hexdigest()
    if (offset == 0 and snapshot is not None) or (offset and snapshot != current):
        return hold("HOLD_SNAPSHOT_MISMATCH")
    page = identity(sha, offset, current)
    page.update(dict.fromkeys(COUNTERS, 0))
    deadline = monotonic() + 16
    now = datetime.now(timezone.utc)
    observed_answers = []
    detail = metrics.empty()
    for subject, query, domain in _inventory()[offset:offset + limit]:
        if not enabled():
            return hold("HOLD_DISABLED")
        phases = {}
        started = perf_counter()
        with observe_ledger_reads() as observed, trace_phases(phases):
            result = answer(query)
        detail["answer_ms"] += metrics.elapsed_ms(started)
        for phase in metrics.PHASES:
            detail[phase] += max(0, round(phases.get(phase, 0)))
        if not isinstance(result, dict):
            return hold("HOLD_ANSWER_UNAVAILABLE")
        if observed["lookups"]:
            trace = result.get("knowledge_input_diagnostics") or {}
            if (trace.get("state") != "LEDGER_VIEW_AVAILABLE"
                    or trace.get("authority") != "PRODUCTION_READER"):
                return hold("HOLD_LEDGER_UNAVAILABLE")
            page["ledger_reads"] += 1
        else:
            page["not_requested"] += 1
        page["with_evidence"] += int(bool(result.get("knowledge_evidence")))
        observed_answers.append((subject, query, domain, result, bool(observed["lookups"]),
                                 bool(result.get("knowledge_evidence"))))
        if monotonic() >= deadline:
            return hold("HOLD_TIME_BUDGET")
    # The independent reader decodes the immutable records once per page.
    # Keep that verifier context unavailable while producing the answers.
    with live_probe_scope():
        claims = review_claims()
        if not any(r.get("knowledge_id") in claims for r in approved_rows):
            return hold("HOLD_NO_APPROVED_REVISIONS")
        failures = []
        for subject, query, domain, result, read, has_evidence in observed_answers:
            if not enabled():
                return hold("HOLD_DISABLED")
            started = perf_counter()
            decision = evaluate_case(query, domain, result, review_time=now)
            detail["grade_ms"] += metrics.elapsed_ms(started)
            metrics.record(detail, read, has_evidence, decision)
            if decision["ok"] is False:
                failures.append((subject, query, domain, decision))
            page["passed"] += int(decision["ok"] is True)
            page["evaluated"] += 1
            if monotonic() >= deadline:
                return hold("HOLD_TIME_BUDGET")
        # Read-only follow-up after all scoring. It cannot supply evidence to answers.
        priorities = gaps.review_priorities(
            failures, claims, admitted=lambda: enabled() and monotonic() < deadline)
        if priorities is None or monotonic() >= deadline:
            return hold("HOLD_TIME_BUDGET" if enabled() else "HOLD_DISABLED")
        page["gap_review"] = priorities
    page["diagnostics"] = detail
    return page if enabled() else hold("HOLD_DISABLED")


def valid_page(page, sha, offset, snapshot):
    if not isinstance(page, dict) or not valid_window(offset, MAX_CASES):
        return False
    digest = page.get("snapshot_sha256")
    if (not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
            or (digest if offset else None) != snapshot):
        return False
    fixed = identity(sha, offset, digest)
    fields = set(fixed).union(COUNTERS)
    if "diagnostics" in page:
        fields.add("diagnostics")
        if "gap_review" in page:
            fields.add("gap_review")
    return (set(page) == fields
            and all(type(page[k]) is type(v) and page[k] == v for k, v in fixed.items())
            and all(type(page[k]) is int and 0 <= page[k] <= MAX_CASES for k in COUNTERS)
            and page["evaluated"] == page["ledger_reads"] + page["not_requested"] == MAX_CASES
            and ("diagnostics" not in page or metrics.valid(page["diagnostics"], page))
            and ("gap_review" not in page or gaps.valid(page["gap_review"], page["diagnostics"])))
