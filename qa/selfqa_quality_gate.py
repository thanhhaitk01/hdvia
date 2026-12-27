"""Verify a signed, stopped-QA report against independently selected inputs."""
import argparse
import json
from pathlib import Path
import re

from qa.reference_source_registry import URLS, VERSION as SOURCE_POLICY
from qa.selfqa_web_receipts import _unique_json
from qa.score_policy import RUBRIC_VERSION, TOTAL, REFERENCE_TOTAL, meets_content, summary
from release_integrity_signature import verify_manifest
from selfqa_catalog import CATALOG_SHA, catalog, fingerprint, reference_catalog

ARTIFACT = "selfqa-stopped-diagnostic.json"
REFERENCE_OUTCOMES = frozenset({"PASS", "FACT_MISMATCH", "INSUFFICIENT_DATA", "EVIDENCE_GAP"})
NON_AUTHORIZING = {"execution_authorized": False, "publication_authorized": False,
                   "deployment_authorized": False, "production_write": False}


def evaluation_identity():
    references = json.dumps(reference_catalog(), ensure_ascii=False, separators=(",", ":"))
    sources = json.dumps(URLS, sort_keys=True, separators=(",", ":"))
    return {"rubric_version": RUBRIC_VERSION, "catalog_sha": CATALOG_SHA,
            "reference_catalog_sha": fingerprint(references),
            "source_policy": SOURCE_POLICY, "source_policy_sha": fingerprint(sources)}


def _code(value):
    return (isinstance(value, str) and bool(value)
            and value.isascii() and all(char.isupper() or char.isdigit() or char == "_" for char in value))


def _counts(cases, references):
    if not isinstance(cases, list) or len(cases) != TOTAL:
        raise ValueError("Invalid original case inventory")
    expected = {i: fingerprint(q) for i, q in enumerate(catalog(), 1)}
    passed = 0
    for row in cases:
        if (not isinstance(row, dict)
                or set(row) != {"number", "question_sha256", "diagnostic", "ledger", "reason"}
                or type(row["number"]) is not int
                or expected.pop(row["number"], None) != row["question_sha256"]
                or row["question_sha256"] is None):
            raise ValueError("Original case identity mismatch")
        if row["diagnostic"] is None:
            if row["ledger"] is not None or row["reason"] is not None:
                raise ValueError("Inconsistent original case result")
            passed += 1
        elif not (_code(row["diagnostic"]) and _code(row["ledger"]) and _code(row["reason"])):
            raise ValueError("Invalid original case diagnostic")
    if not isinstance(references, list) or len(references) != REFERENCE_TOTAL:
        raise ValueError("Invalid reference case inventory")
    expected = {key: (fingerprint(q), fingerprint(ctx) if ctx else None)
                for key, q, ctx in reference_catalog()}
    failures = []
    for row in references:
        if (not isinstance(row, dict)
                or set(row) != {"case_id", "question_sha256", "context_sha256", "content_diagnostic"}
                or not isinstance(row["case_id"], str)
                or expected.pop(row["case_id"], None) != (row["question_sha256"], row["context_sha256"])
                or not isinstance(row["content_diagnostic"], str)
                or row["content_diagnostic"] not in REFERENCE_OUTCOMES):
            raise ValueError("Reference question, context, or result mismatch")
        if row["content_diagnostic"] != "PASS":
            failures.append(f'{row["case_id"]}:{row["content_diagnostic"]}')
    return passed, failures


def _verify_content_binding(binding, score, expected_sha, expected_tree):
    from qa.selfqa_technical import observation_digest
    from qa.reference_diagnostics_v2 import _instant
    from datetime import datetime

    digest = lambda value: isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))
    if (not isinstance(binding, dict) or set(binding) != {"target_sha", "target_tree", "evaluation",
                    "assessed_at", "cases", "references", "content_sha256"}
            or binding["target_sha"] != expected_sha
            or not isinstance(expected_tree, str) or not re.fullmatch(r"[a-f0-9]{40}", expected_tree)
            or binding["target_tree"] != expected_tree or binding["evaluation"] != evaluation_identity()
            or not digest(binding["content_sha256"])
            or binding["content_sha256"] != observation_digest({k: v for k, v in binding.items() if k != "content_sha256"})):
        raise ValueError("Invalid content binding")
    _instant(datetime.fromisoformat(binding["assessed_at"]))
    cases, references = binding["cases"], binding["references"]
    if not isinstance(cases, list) or len(cases) != TOTAL or not isinstance(references, list) or len(references) != REFERENCE_TOTAL:
        raise ValueError("Incomplete content binding")
    for position, (case, row) in enumerate(zip(cases, score["cases"], strict=True), 1):
        if (not isinstance(case, dict) or set(case) != {"number", "question_sha256", "observation_sha256",
                                                         "decision_sha256", "accepted"}
                or type(case["number"]) is not int or case["number"] != position or case["number"] != row["number"]
                or case["question_sha256"] != row["question_sha256"] or not digest(case["observation_sha256"])
                or not digest(case["decision_sha256"]) or case["accepted"] is not (row["diagnostic"] is None)):
            raise ValueError("Content decision binding mismatch")
    for (key, _, _), case, row in zip(reference_catalog(), references, score["references"], strict=True):
        if (not isinstance(case, dict) or set(case) != {"case_id", "question_sha256", "context_sha256",
                                                         "observation_sha256", "status"}
                or case["case_id"] != key or any(case[k] != row[k] for k in ("case_id", "question_sha256", "context_sha256"))
                or not digest(case["observation_sha256"]) or case["status"] != row["content_diagnostic"]):
            raise ValueError("Reference decision binding mismatch")


def verify(raw, signed_manifest, signature, *, trusted_key, expected_sha, expected_tree=None,
           expected_generation, expected_evaluation):
    if not verify_manifest(signed_manifest, signature, trusted_key, checkout=expected_sha,
                           artifacts={ARTIFACT: raw}):
        raise ValueError("Invalid diagnostic signature or checkout")
    report = json.loads(raw, object_pairs_hook=_unique_json)
    if (not isinstance(report, dict) or report.get("candidate_sha") != expected_sha
            or type(expected_generation) is not int or expected_generation < 0
            or type(report.get("generation")) is not int or report["generation"] != expected_generation
            or report.get("state") != "QA_DIAGNOSTIC_ONLY" or report.get("stage") != "complete"
            or report.get("web_acceptance") != "PENDING"
            or any(report.get(key) is not False for key in NON_AUTHORIZING)):
        raise ValueError("Invalid stopped-QA scope")
    score = report.get("selfqa")
    if (not isinstance(score, dict) or score.get("formal_acceptance") != "LOCKED"
            or score.get("evaluation") != expected_evaluation
            or expected_evaluation != evaluation_identity()):
        raise ValueError("Unexpected evaluator identity")
    execution, states = score.get("execution"), score.get("ledger_states")
    if (execution != {"executed": 300, "total": 300, "catalog_sha": CATALOG_SHA, "errors": []}
            or type(execution["executed"]) is not int or type(execution["total"]) is not int
            or not isinstance(states, dict)
            or not set(states) <= {"QA_LEDGER_AVAILABLE", "NOT_REQUESTED"}
            or any(type(n) is not int or n <= 0 for n in states.values())
            or not states.get("QA_LEDGER_AVAILABLE") or sum(states.values()) != 300):
        raise ValueError("Incomplete technical execution or ledger coverage")
    passed, reference_failures = _counts(score.get("cases"), score.get("references"))
    _verify_content_binding(score.get("content_receipt"), score, expected_sha, expected_tree)
    failures = ([] if meets_content(passed, TOTAL) else ["QUESTION_GATE"]) + reference_failures
    content = score.get("content")
    if (not isinstance(content, dict) or type(content.get("passed")) is not int
            or type(content.get("evaluated")) is not int or content["evaluated"] != 300
            or content["passed"] != passed or not isinstance(content.get("gate_failures"), list)
            or any(not isinstance(item, str) for item in content["gate_failures"])
            or sorted(content["gate_failures"]) != sorted(failures)):
        raise ValueError("Inconsistent quality result")
    card = summary(execution["executed"], passed, REFERENCE_TOTAL - len(reference_failures))
    if "scorecard" in score and json.dumps(score["scorecard"], sort_keys=True) != json.dumps(card, sort_keys=True):
        raise ValueError("Inconsistent scorecard")
    return {"scorecard": card, "state": "BELOW_QUALITY_GATE" if failures else "QUALITY_PASS",
            "candidate_sha": expected_sha, "generation": expected_generation,
            "candidate_tree": expected_tree, "content_sha256": score["content_receipt"]["content_sha256"],
            "evaluation": expected_evaluation, "technical_execution": 300, "passed": passed,
            "references_passed": card["references"], "gate_failures": failures,
            "web_acceptance": "PENDING", "formal_acceptance": "LOCKED",
            "release_authorized": False, "deployment_authorized": False}


def main():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("report", "manifest", "signature", "trusted_public_key", "expected_evaluation"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--expected-tree", required=True)
    parser.add_argument("--expected-generation", required=True, type=int)
    args = parser.parse_args()

    def read_json(path):
        return json.loads(path.read_bytes(), object_pairs_hook=_unique_json)

    try:
        key = load_pem_public_key(args.trusted_public_key.read_bytes())
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("Reviewer key must be Ed25519")
        with args.report.open("rb") as stream:
            raw = stream.read(2_000_001)
        result = verify(raw, read_json(args.manifest), args.signature.read_text(encoding="ascii").strip(),
                        trusted_key=key, expected_sha=args.expected_sha, expected_tree=args.expected_tree,
                        expected_generation=args.expected_generation,
                        expected_evaluation=read_json(args.expected_evaluation))
    except (OSError, ValueError, TypeError, RecursionError):
        print(json.dumps({"state": "HOLD", "release_authorized": False, "deployment_authorized": False}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["state"] == "QUALITY_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
