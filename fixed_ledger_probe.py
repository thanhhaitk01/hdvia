"""Aggregate-only diagnostic for the fixed SelfQA catalogue, outside promotion.

The clean checkout has no private ledger. Probe one stable public question in
the authenticated campaign's existing Production read scope instead. No data
from the diagnostic participates in a campaign vote or a publication decision.
"""
from functools import lru_cache
from selfqa_catalog import CATALOG_SHA, PLACES, catalog

_STABLE = frozenset(("GEOGRAPHY", "HISTORY", "CULTURE", "PEOPLE", "ARCHITECTURE",
                     "FOOD", "RELIGION"))
_ISSUES = {"evidence_missing": "MISSING", "evidence_unconfirmed": "UNCONFIRMED",
           "evidence_snapshot_mismatch": "SNAPSHOT_MISMATCH"}
_RESULTS = ("PASS", "OPEN", "READER_UNCONFIRMED", "ERROR", "BUDGET_SKIPPED", *_ISSUES.values())


@lru_cache(maxsize=1)
def stable_cases():
    """Pair domains with the original prompts and check the full pinned catalogue."""
    from question_brain import QuestionBrain
    questions = catalog()
    brain = QuestionBrain()
    n, extra = divmod(len(questions), len(PLACES))
    rows = tuple((row["domain"], row["question"].strip())
                 for i, (name, code) in enumerate(PLACES)
                 for row in brain.generate({"name": name, "entity_id": "selfqa-" + code},
                                           limit=n + (i < extra)))
    if tuple(question for _, question in rows) != questions:
        raise ValueError("SelfQA catalogue drift")
    return tuple(pair for pair in rows if pair[0] in _STABLE)


def summary(state):
    if state not in _RESULTS:
        raise ValueError("Invalid probe result")
    return {"catalog_sha": CATALOG_SHA, "outcome": state,
            "publication_authorized": False, "release_authorized": False}


def valid_summary(value):
    return (isinstance(value, dict) and value.get("outcome") in _RESULTS
            and value.get("publication_authorized") is False
            and value.get("release_authorized") is False
            and value == summary(value["outcome"]))


def probe(*, answer, seed, admitted):
    """Select from server-owned prompts only. Do not return records or answers."""
    try:
        if not admitted():
            return summary("BUDGET_SKIPPED")
        from self_qa_loop import evaluate_case
        cases = stable_cases()
        domain, question = cases[int(seed, 16) % len(cases)]
        if not admitted():
            return summary("BUDGET_SKIPPED")
        result = answer(question)
        if not isinstance(result, dict) or result.get("ok") is not True:
            return summary("ERROR")
        trace = result.get("knowledge_input_diagnostics")
        if (not isinstance(trace, dict) or trace.get("authority") != "PRODUCTION_READER"
                or trace.get("state") != "LEDGER_VIEW_AVAILABLE"):
            return summary("READER_UNCONFIRMED")
        from qa.frozen_answer_scope import live_probe_scope
        with live_probe_scope():
            verdict = evaluate_case(question, domain, result)
        if verdict.get("ok") is True:
            return summary("PASS")
        issue = verdict.get("quality_feedback", {}).get("evidence_issue")
        return summary(_ISSUES.get(issue, "OPEN"))
    except Exception:
        # A diagnostic exception must not leak an answer, source or DB detail.
        return summary("ERROR")
