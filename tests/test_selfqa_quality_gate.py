import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qa import selfqa_quality_gate as gate
from release_integrity_signature import manifest, sign_manifest
from selfqa_catalog import CATALOG_SHA, catalog, fingerprint, reference_catalog

SHA = "a" * 40


@pytest.fixture
def report():
    return {
        "state": "QA_DIAGNOSTIC_ONLY", "stage": "complete", "candidate_sha": SHA, "generation": 4,
        "execution_authorized": False, "publication_authorized": False,
        "deployment_authorized": False, "production_write": False, "web_acceptance": "PENDING",
        "selfqa": {
            "evaluation": gate.evaluation_identity(), "formal_acceptance": "LOCKED",
            "execution": {"executed": 300, "total": 300, "catalog_sha": CATALOG_SHA, "errors": []},
            "ledger_states": {"QA_LEDGER_AVAILABLE": 288, "NOT_REQUESTED": 12},
            "content": {"passed": 210, "evaluated": 300, "gate_failures": []},
            "cases": [{"number": i, "question_sha256": fingerprint(q),
                       "diagnostic": None if i <= 210 else "RESEARCH_REQUIRED",
                       "ledger": None if i <= 210 else "LEDGER_VIEW_AVAILABLE",
                       "reason": None if i <= 210 else "REQUESTED_SCOPE_NOT_COVERED"}
                      for i, q in enumerate(catalog(), 1)],
            "references": [{"case_id": key, "question_sha256": fingerprint(q),
                            "context_sha256": fingerprint(context) if context else None,
                            "content_diagnostic": "PASS"}
                           for key, q, context in reference_catalog()],
        },
    }


def verify(report, *, change_key=False, generation=4, replay=False):
    key = Ed25519PrivateKey.generate()
    raw = json.dumps(report).encode()
    signed = manifest(SHA, {gate.ARTIFACT: raw})
    if replay:
        raw += b" "
    return gate.verify(
        raw, signed, sign_manifest(signed, key),
        trusted_key=Ed25519PrivateKey.generate().public_key() if change_key else key.public_key(),
        expected_sha=SHA, expected_generation=generation, expected_evaluation=gate.evaluation_identity(),
    )


def test_exact_threshold_never_authorizes_release(report):
    result = verify(report)
    assert (result["state"], result["passed"], result["references_passed"]) == ("QUALITY_PASS", 210, 15)
    assert result["release_authorized"] is result["deployment_authorized"] is False


@pytest.mark.parametrize("mutation", ["missing", "wrong_sha", "version", "catalog", "duplicate",
                                     "reference_context", "errors", "count", "unavailable", "fake_pass"])
def test_reject_signed_but_invalid_reports(report, mutation):
    score = report["selfqa"]
    if mutation == "missing":
        del report["selfqa"]
    elif mutation == "wrong_sha":
        report["candidate_sha"] = "b" * 40
    elif mutation == "version":
        score["evaluation"]["rubric_version"] = "other"
    elif mutation == "catalog":
        score["execution"]["catalog_sha"] = "0" * 64
    elif mutation == "duplicate":
        score["cases"][-1] = score["cases"][0]
    elif mutation == "reference_context":
        row = next(row for row in score["references"] if row["context_sha256"])
        row["context_sha256"] = None
    elif mutation == "errors":
        score["execution"]["errors"] = ["EMPTY_OBSERVATION"]
    elif mutation == "count":
        score["content"]["passed"] = True
    elif mutation == "unavailable":
        score["ledger_states"] = {"QA_LEDGER_UNAVAILABLE": 288, "NOT_REQUESTED": 12}
    elif mutation == "fake_pass":
        score["cases"][-1]["diagnostic"] = None
        score["content"]["passed"] += 1
    with pytest.raises(ValueError):
        verify(report)


@pytest.mark.parametrize("kwargs", [{"change_key": True}, {"generation": 3}, {"replay": True}])
def test_needs_trusted_identity_and_exact_bytes(report, kwargs):
    with pytest.raises(ValueError):
        verify(report, **kwargs)


def test_failures_are_quality_and_keep_the_execution_receipt(report):
    score = report["selfqa"]
    score["content"].update(passed=209, gate_failures=["QUESTION_GATE", "unesco-948:EVIDENCE_GAP"])
    score["cases"][209].update(diagnostic="RESEARCH_REQUIRED", ledger="LEDGER_VIEW_AVAILABLE",
                               reason="REQUESTED_SCOPE_NOT_COVERED")
    score["references"][0]["content_diagnostic"] = "EVIDENCE_GAP"
    result = verify(report)
    assert (result["state"], result["technical_execution"], result["references_passed"]) == (
        "BELOW_QUALITY_GATE", 300, 14)
    score["content"]["gate_failures"].clear()
    with pytest.raises(ValueError):
        verify(report)
