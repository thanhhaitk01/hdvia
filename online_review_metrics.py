"""Aggregate extra diagnostics for the fixed catalog. No text, IDs, scores or I/O."""

from time import perf_counter

LAYERS = {
    "STABLE_KNOWLEDGE": "stable",
    "DYNAMIC_OR_OPERATIONAL": "operational",
    "MEDIA_REVIEW": "media",
}
PHASES = (
    "resolve_ms",
    "recognition_ms",
    "ledger_ms",
    "typed_read_ms",
    "retrieval_ms",
    "evidence_filter_ms",
    "synthesis_ms",
)
TIMES = PHASES + ("answer_ms", "grade_ms")
FAILURES = (
    "empty_answer",
    "answer_execution_failed",
    "intent",
    "knowledge_gap_declared",
    "guide_draft_review_required",
    "place_context_missing",
    "guide_delivery_contract",
    "other",
)
EVIDENCE = (
    "missing",
    "unconfirmed",
    "conflict",
    "source",
    "subject",
    "coverage",
    "revision",
    "operational",
    "media",
    "other",
    "none",
)
CELLS = tuple(
    f"read{r}_evidence{e}_pass{p}" for r in (0, 1) for e in (0, 1) for p in (0, 1)
)
COUNTS = (
    CELLS
    + tuple(f"fail_{f}" for f in FAILURES)
    + tuple(f"issue_{e}" for e in EVIDENCE)
    + tuple(f"{k}_{s}" for k in LAYERS.values() for s in ("total", "passed"))
)
SCHEMA = COUNTS + TIMES


def empty():
    return dict.fromkeys(SCHEMA, 0)


def elapsed_ms(start):
    return max(0, round((perf_counter() - start) * 1000))


def _issue(value):
    if not value:
        return "none"
    if isinstance(value, str):
        if value.startswith(("operational_", "media_")):
            return value.split("_", 1)[0]
        if value.startswith("evidence_"):
            stem = value.split("_", 2)[1]
            if stem in EVIDENCE and stem != "none":
                return stem
    return "other"


def record(bucket, read, evidence, decision):
    passed = decision["ok"] is True
    layer = LAYERS[decision["evidence_layer"]]
    bucket[layer + "_total"] += 1
    bucket[layer + "_passed"] += int(passed)
    bucket[f"read{int(read)}_evidence{int(evidence)}_pass{int(passed)}"] += 1
    if not passed:
        primary = (decision.get("failures") or ["other"])[0]
        key = primary.split(":", 1)[0] if isinstance(primary, str) else "other"
        bucket["fail_" + (key if key in FAILURES else "other")] += 1
    issue = (decision.get("quality_feedback") or {}).get("evidence_issue")
    bucket["issue_" + _issue(issue)] += 1


def valid(metrics, report, deadline_ms=16000):
    if type(metrics) is not dict or set(metrics) != set(SCHEMA):
        return False
    n, passed = report["evaluated"], report["passed"]
    if any(
        type(v) is not int or v < 0 or v > (deadline_ms + n if k in TIMES else n)
        for k, v in metrics.items()
    ):
        return False
    if sum(metrics[k] for k in CELLS) != n:
        return False
    for tag, field in (
        ("read1", "ledger_reads"),
        ("evidence1", "with_evidence"),
        ("pass1", "passed"),
    ):
        if sum(metrics[k] for k in CELLS if tag in k) != report[field]:
            return False
    layers = LAYERS.values()
    return (
        all(metrics[k + "_passed"] <= metrics[k + "_total"] for k in layers)
        and sum(metrics[k + "_total"] for k in layers) == n
        and sum(metrics[k + "_passed"] for k in layers) == passed
        and sum(metrics["fail_" + k] for k in FAILURES) == n - passed
        and sum(metrics["issue_" + k] for k in EVIDENCE) == n
    )
