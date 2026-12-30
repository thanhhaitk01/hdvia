"""Current scoring receipts and independent, time-bound web observations."""
from datetime import datetime
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qa import selfqa_technical as technical
from qa import selfqa_web_receipts as web
from qa.reference_diagnostics_v2 import ARCHIPELAGO_SOURCE
from qa.score_policy import RUBRIC_VERSION
from release_integrity_signature import manifest, sign_manifest
from self_qa_loop import evaluate_case
from selfqa_catalog import catalog

SHA = "a" * 40


def test_drift_or_wrong_control_aborts_replay(monkeypatch):
    question = "Từ Huế đi Đà Nẵng bao xa và bao lâu?"
    result = dict(ok=True, answer="Tuyến Huế đến Đà Nẵng dài khoảng 100 km.",
                  data_status="ESTIMATE", intent="ROUTE")
    assert not evaluate_case(question, "ROUTE", result)["ok"]

    # Validate the current receipt directly. Reference contents have their own tests.
    monkeypatch.setattr(technical, "_reference_integrity_failures", lambda _: [])
    checks = [dict(query=q, ok=False) for q in catalog()]
    missed = [dict(row, answer=result["answer"], failures=["knowledge_gap_declared"])
              for row in checks]
    report = dict(target_sha=SHA, review_version=RUBRIC_VERSION, quality_checks=checks,
                  questions_evaluated=len(checks), failures=missed, failed=len(missed), passed=0)
    observations = dict(target_sha=SHA, count=len(checks),
                        answers=[technical.observe_execution(q, result) for q in catalog()])

    def errors():
        return technical.execution_receipt(report, observations, SHA)["errors"]

    assert not errors()
    observations["answers"][0]["answer"] = "modified"
    assert "ANSWER_REPORT_MISMATCH" in errors()
    observations["answers"][0]["answer"] = result["answer"]
    report["review_version"] = "obsolete"
    assert "SCORING_VERSION_INVALID" in errors()
    del report["review_version"]
    assert "SCORING_VERSION_INVALID" in errors()


def test_review_refuses_wrong_digest_or_authority():
    key = Ed25519PrivateKey.generate()
    raw = b"{}"
    doc = manifest(SHA, {web.ARTIFACT: raw})
    signature = sign_manifest(doc, key)
    for packet, signer in ((raw + b" ", key), (raw, Ed25519PrivateKey.generate())):
        with pytest.raises(ValueError, match="signature"):
            web.summarize(packet, doc, signature, trusted_key=signer.public_key(), web_sha=SHA)


@pytest.mark.parametrize("url,ts,reason", [
    (ARCHIPELAGO_SOURCE, "2026-12-26T16:59:59Z", None),
    (ARCHIPELAGO_SOURCE, "2026-12-26T17:00:00Z", None),
    (ARCHIPELAGO_SOURCE, "2026-12-26T17:00:01Z", "OBSERVATION_IN_FUTURE"),
    ("https://example.invalid/island", "2026-12-26T17:00:00Z", "ARCHIPELAGO_SOURCE_MISSING"),
])
def test_signed_web_review_remains_separate(url, ts, reason):
    instant = datetime.fromisoformat("2026-12-27T00:00:00+07:00")
    key = Ed25519PrivateKey.generate()
    name = "cat-ba-location"
    question = next(q for case_id, q, _ in web.reference_catalog() if case_id == name)
    row = dict(case_id=name, question_sha256=web.fingerprint(question), context_sha256=None,
               variant_sha256=None, observed_at=ts, latency_ms=5, state="ONLINE_VERIFIED",
               observation_sha256="b"*64, source_urls=[url], claim=None)
    raw = json.dumps(dict(version=1, web_sha=SHA, catalog_sha=web.CATALOG_SHA,
                          observations=[row])).encode()
    doc = manifest(SHA, {web.ARTIFACT: raw})
    signature = sign_manifest(doc, key)
    options = dict(trusted_key=key.public_key(), web_sha=SHA, instant=instant)
    if reason:
        expected = "in the future" if reason == "OBSERVATION_IN_FUTURE" else "required reference URL"
        with pytest.raises(ValueError, match=expected):
            web._summarize_at(raw, doc, signature, **options)
        return
    result = web._summarize_at(raw, doc, signature, **options)
    assert result["references"]["ONLINE_VERIFIED"] == 1
    assert not result["deployment_authorized"] and result["formal_acceptance"] == "LOCKED"
    with pytest.raises(ValueError):
        web._summarize_at(raw + b" ", doc, signature, **options)
