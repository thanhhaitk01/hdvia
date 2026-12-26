"""Synthetic, offline regression fixtures for the review CLI and web comparison."""
from datetime import datetime
from hashlib import sha256
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qa.reference_diagnostics_v2 import ARCHIPELAGO_SOURCE, compare_web_receipt
from qa.review_scoring_v2 import _paired, review
from qa.selfqa_technical import observe_execution
from qa import selfqa_web_receipts as web
from release_integrity_signature import manifest, sign_manifest
from self_qa_loop import evaluate_case

SHA = "a" * 40


def test_drift_or_wrong_control_aborts_replay():
    question = "Từ Huế đi Đà Nẵng bao xa và bao lâu?"
    result = dict(ok=True, answer="Tuyến Huế đến Đà Nẵng dài khoảng 100 km.",
                  data_status="ESTIMATE", intent="ROUTE")
    row = dict(query=question, domain="ROUTE", ok=True)  # V1 receipt
    assert not evaluate_case(question, "ROUTE", result)["ok"]
    obs = observe_execution(question, result)
    assert _paired(1, row, obs, result) == (True, False, "DYNAMIC_OR_OPERATIONAL")
    with pytest.raises(ValueError, match="Observation drift"):
        _paired(1, row, dict(obs, answer="modified"), result)
    with pytest.raises(ValueError, match="Baseline drift"):
        _paired(1, dict(row, ok=False), obs, result)


def test_review_refuses_wrong_digest_or_authority(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    with pytest.raises(ValueError, match="digest"):
        review(b"", SHA, "b"*64)
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "1")
    with pytest.raises(ValueError, match="isolated"):
        review(b"", SHA, sha256(b"").hexdigest())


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
    if reason:
        expected = "in the future" if reason == "OBSERVATION_IN_FUTURE" else "required reference URL"
        with pytest.raises(ValueError, match=expected):
            compare_web_receipt(raw, doc, signature, trusted_key=key.public_key(),
                                web_sha=SHA, now=instant)
        return
    result = compare_web_receipt(raw, doc, signature, trusted_key=key.public_key(),
                                 web_sha=SHA, now=instant)
    assert result["additional_issues"] == ([{"number": 1, "reason": reason}] if reason else [])
    assert not result["release_authorized"] and result["formal_acceptance"] == "LOCKED"
    with pytest.raises(ValueError):
        compare_web_receipt(raw + b" ", doc, signature, trusted_key=key.public_key(),
                            web_sha=SHA, now=instant)
