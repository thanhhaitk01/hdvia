"""Separate CI execution integrity from editorial quality and web acceptance."""
from self_qa_loop import UNESCO_INSCRIPTION_CASES, evaluate_inscription, release_gate_failures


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
    if any(not isinstance(r.get("failures"), list) or not r["failures"]
           or {"answer_execution_failed", "empty_answer"}.intersection(r["failures"])
           or not isinstance(r.get("answer"), str) or not r["answer"].strip() for r in missed):
        errors.append("ANSWER_EXECUTION_FAILED")
    # The legacy validator still checks case identity, metadata and evidence.
    # Only ordinary quality shortfalls are diagnostic in this CI job.
    for code in release_gate_failures(report, target):
        if code != "QUESTION_GATE" and not code.endswith(":INSUFFICIENT_DATA"):
            errors.append(code)
    refs = report.get("reference_checks") or {}
    if not isinstance(refs, dict):
        return errors
    for row in refs.get("cases") or []:
        if not isinstance(row, dict) or row.get("case_id") not in UNESCO_INSCRIPTION_CASES:
            continue
        subject, year, url, _ = UNESCO_INSCRIPTION_CASES[row["case_id"]]
        answer = row.get("observed_answer")
        if (not isinstance(answer, str) or not answer.strip()
                or not isinstance(row.get("observed_evidence"), list)
                or evaluate_inscription(dict(answer=answer, data_status=row.get("observed_data_status"),
                                             knowledge_evidence=row["observed_evidence"]),
                                        subject, year, url) != row.get("status")):
            errors.append("INVALID_REFERENCE_OBSERVATION")
    independent = refs.get("independent")
    if isinstance(independent, dict):
        for row in independent.get("cases") or []:
            if not isinstance(row, dict) or not isinstance(row.get("observed"), dict) or not row["observed"]:
                errors.append("MISSING_OBSERVATION")
    return errors
