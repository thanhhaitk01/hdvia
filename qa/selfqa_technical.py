"""Separate CI execution integrity from editorial quality and web acceptance."""
from collections import Counter

from qa.release_reference_cases import CASES, TOUR_CASES, evaluate
from self_qa_loop import UNESCO_INSCRIPTION_CASES, evaluate_inscription


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _text_list(value):
    return isinstance(value, list) and all(_text(item) for item in value)


def _valid_evidence(value):
    if not isinstance(value, list):
        return False
    for row in value:
        if (not isinstance(row, dict)
                or not all(_text(row.get(key)) for key in ("subject", "status", "fact"))
                or not _text_list(row.get("source_urls"))
                or any(row.get(key) is not None and not _text(row[key])
                       for key in ("valid_to", "publication_status"))
                or ("claim_ids" in row and not _text_list(row["claim_ids"]))
                or ("revision" in row and (type(row["revision"]) is not int or row["revision"] < 1))):
            return False
    return True


def _valid_answer(observed, *, standard):
    if (not isinstance(observed, dict) or not _text(observed.get("answer"))
            or not _text(observed.get("intent")) or observed.get("ok", True) is not True):
        return False
    if standard:
        return (_text(observed.get("data_status")) and _text_list(observed.get("names"))
                and _valid_evidence(observed.get("evidence")))
    return "data_status" not in observed or _text(observed["data_status"])


def _valid_itinerary(observed):
    if (not isinstance(observed, dict) or not _text(observed.get("source"))
            or not _text(observed.get("kind")) or observed.get("ok", True) is not True):
        return False
    days = observed.get("days")
    return isinstance(days, list) and bool(days) and all(
        isinstance(day, list) and len(day) == 2 and type(day[0]) is int and day[0] > 0
        and _text_list(day[1]) for day in days
    )


def _reference_rows(section, expected):
    rows = section.get("cases") if isinstance(section, dict) else None
    if (not isinstance(rows, list) or len(rows) != len(expected)
            or any(not isinstance(row, dict) or not _text(row.get("case_id")) for row in rows)
            or {row["case_id"] for row in rows} != set(expected)):
        return None
    return rows


def _valid_outcomes(section, rows):
    counts = section.get("outcomes")
    return (isinstance(counts, dict) and all(type(n) is int for n in counts.values())
            and all(_text(row.get("status")) for row in rows)
            and counts == Counter(row["status"] for row in rows))


def _reference_integrity_failures(refs):
    """Validate what ran and what was reported for the fixed references."""
    rows = _reference_rows(refs, UNESCO_INSCRIPTION_CASES)
    if rows is None:
        return ["REFERENCE_SET_INVALID"]
    errors = []
    for row in rows:
        key = row["case_id"]
        subject, year, url, question = UNESCO_INSCRIPTION_CASES[key]
        answer = row.get("observed_answer")
        data_status = row.get("observed_data_status")
        evidence = row.get("observed_evidence")
        if (row.get("question"), row.get("source_url"), row.get("expected_inscription_year")) != (question, url, year):
            errors.append(f"{key}:REFERENCE_METADATA_INVALID")
        elif (not _text(answer) or not _text(data_status) or not _valid_evidence(evidence)
              or row.get("observed_ok", True) is not True):
            errors.append(f"{key}:INVALID_REFERENCE_OBSERVATION")
        else:
            status = evaluate_inscription(dict(answer=answer, data_status=data_status,
                                               knowledge_evidence=evidence), subject, year, url)
            urls = list(dict.fromkeys(value for entry in evidence for value in entry["source_urls"]))[:8]
            if row.get("status") != status or row.get("evidence_urls") != urls:
                errors.append(f"{key}:INVALID_REFERENCE_REPORT")
    if not _valid_outcomes(refs, rows):
        errors.append("INVALID_REFERENCE_OUTCOMES")

    independent = refs.get("independent")
    prompts = {**{key: case.question for key, case in CASES.items()}, **TOUR_CASES}
    rows = _reference_rows(independent, prompts)
    if rows is None:
        return errors + ["INDEPENDENT_SET_INVALID"]
    for row in rows:
        key = row["case_id"]
        obs = row.get("observed")
        case = CASES.get(key)
        valid = _valid_itinerary(obs) if key == "source-itinerary-order" else _valid_answer(
            obs, standard=case is not None)
        if case and case.context_question:
            valid = (valid and row.get("context_question") == case.context_question
                     and _valid_answer(row.get("context_observed"), standard=True))
        if not valid:
            errors.append(f"{key}:INVALID_REFERENCE_OBSERVATION")
        elif row.get("question") != prompts[key] or row.get("status") != evaluate(key, obs):
            errors.append(f"{key}:INVALID_INDEPENDENT_REPORT")
    if not _valid_outcomes(independent, rows):
        errors.append("INVALID_INDEPENDENT_OUTCOMES")
    return errors


def technical_failures(report, target):
    if not isinstance(report, dict) or not target or report.get("target_sha") != target:
        return ["SHA_MISMATCH"]
    rows, missed = report.get("quality_checks"), report.get("failures")
    if (not isinstance(rows, list) or len(rows) != 300 or not isinstance(missed, list)
            or type(report.get("questions_evaluated")) is not int or report["questions_evaluated"] != 300
            or type(report.get("passed")) is not int or type(report.get("failed")) is not int
            or report["failed"] != len(missed) or report["passed"] != 300 - len(missed)):
        return ["INCOMPLETE_REPORT"]
    if any(not isinstance(r, dict) or not isinstance(r.get("query"), str)
           or not r["query"].strip() or type(r.get("ok")) is not bool for r in rows + missed):
        return ["INVALID_ROW"]
    if (len({r["query"] for r in rows}) != 300
            or {r["query"] for r in rows if not r["ok"]} != {r["query"] for r in missed}
            or sum(r["ok"] for r in rows) != report["passed"] or any(r["ok"] for r in missed)):
        return ["INCONSISTENT_RESULTS"]
    errors = []
    if any(not _text_list(r.get("failures")) or not r["failures"]
           or {"answer_execution_failed", "empty_answer"}.intersection(r["failures"])
           or not isinstance(r.get("answer"), str) or not r["answer"].strip() for r in missed):
        errors.append("ANSWER_EXECUTION_FAILED")
    return errors + _reference_integrity_failures(report.get("reference_checks"))


def execution_receipt(report, observations, target):
    """Measure execution coverage, never correctness or permission to release."""
    from selfqa_catalog import CATALOG_SHA, catalog
    errors = technical_failures(report, target)
    questions = catalog()
    if (not isinstance(observations, dict) or observations.get("target_sha") != target
            or type(observations.get("count")) is not int or observations["count"] != 300
            or not isinstance(observations.get("answers"), list)
            or len(observations["answers"]) != 300):
        return dict(errors=errors + ["INVALID_ANSWER_SET"], executed=0, total=300,
                    catalog_sha=CATALOG_SHA)
    rows = report.get("quality_checks") if isinstance(report, dict) else None
    if not isinstance(rows, list) or len(rows) != 300:
        rows = [{}] * 300
    failed_answers = {}
    if isinstance(report, dict) and isinstance(report.get("failures"), list):
        failed_answers = {row["query"]: row.get("answer") for row in report["failures"]
                          if isinstance(row, dict) and isinstance(row.get("query"), str)}
    executed = 0
    for question, check, observed in zip(questions, rows, observations["answers"]):
        if (not isinstance(check, dict) or check.get("query") != question
                or not isinstance(observed, dict) or observed.get("question") != question):
            errors.append("QUESTION_IDENTITY_MISMATCH")
        elif not _text(observed.get("answer")):
            errors.append("EMPTY_OBSERVATION")
        elif (observed.get("ok") is not True or not _text(observed.get("intent"))
              or not _text(observed.get("data_status"))
              or type(observed.get("evidence_count")) is not int or observed["evidence_count"] < 0):
            errors.append("INVALID_OBSERVATION")
        elif question in failed_answers and observed["answer"].strip() != failed_answers[question]:
            errors.append("ANSWER_REPORT_MISMATCH")
        else:
            executed += 1
    return dict(errors=sorted(set(errors)), executed=executed, total=300, catalog_sha=CATALOG_SHA)


def web_review_index(report, receipt):
    """Static trace IDs only. This does not enqueue, ask, approve or grade any web case."""
    from collections import Counter
    from selfqa_catalog import catalog, fingerprint, reference_catalog
    if receipt["errors"] or receipt["executed"] != 300:
        raise ValueError("Invalid execution receipt")
    work = report["investigation_queue"]["items"]
    pending = {row["question"]: row for row in work}
    missed = {row["query"] for row in report["failures"]}
    if len(pending) != len(work) or set(pending) != missed:
        raise ValueError("Incomplete or ambiguous investigation queue")
    cases = []
    states = Counter()
    for number, question in enumerate(catalog(), 1):
        row = pending.get(question)
        ledger = row["input"]["ledger"] if row else None
        if row:
            states[ledger] += 1
        cases.append(dict(number=number, question_sha256=fingerprint(question),
                          diagnostic=row["action"] if row else None, ledger=ledger))
    refs = [dict(case_id=key, question_sha256=fingerprint(q),
                 context_sha256=fingerprint(context) if context else None)
            for key, q, context in reference_catalog()]
    return dict(target_sha=report["target_sha"], catalog_sha=receipt["catalog_sha"],
                unresolved_ledger_states=dict(states), cases=cases, references=refs,
                web_acceptance="PENDING", deployment_authorized=False)
