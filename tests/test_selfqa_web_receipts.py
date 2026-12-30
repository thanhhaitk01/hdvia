"""Synthetic independent reviewer signatures. No network, accounts or candidate data."""
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from qa.selfqa_web_receipts import ARTIFACT, summarize
from release_integrity_signature import manifest, sign_manifest
from selfqa_catalog import CATALOG_SHA, catalog, fingerprint, reference_catalog

SHA = "a" * 40


@pytest.fixture
def reviewed():
    key = Ed25519PrivateKey.generate()
    row = dict(case_id="1", question_sha256=fingerprint(catalog()[0]), context_sha256=None,
               variant_sha256=None, observed_at="2026-12-26T02:00:00Z", latency_ms=1501,
               state="ONLINE_VERIFIED", observation_sha256="a" * 64,
               source_urls=["https://example.invalid/collection/1"],
               claim=dict(claim_id="qa:claim", revision=4))

    def check(rows, *, verify_sha=SHA, catalog_sha=CATALOG_SHA, tamper=False, substitute_key=False):
        raw = json.dumps(dict(version=1, web_sha=SHA, catalog_sha=catalog_sha,
                              observations=rows)).encode()
        receipt = manifest(SHA, {ARTIFACT: raw})
        signature = sign_manifest(receipt, key)
        trusted = Ed25519PrivateKey.generate().public_key() if substitute_key else key.public_key()
        return summarize(raw + (b" " if tamper else b""), receipt, signature,
                         trusted_key=trusted, web_sha=verify_sha)

    return row, check


def test_signed_web_result_is_independent_and_keeps_variants_separate(reviewed):
    row, check = reviewed
    case_id, question, context = next(r for r in reference_catalog() if r[0] == "implicit-followup")
    reference = dict(row, case_id=case_id, question_sha256=fingerprint(question),
                     context_sha256=fingerprint(context), state="ONLINE_ANSWER_ONLY", source_urls=[], claim=None)
    result = check([row, reference, dict(row, variant_sha256=fingerprint("Biến thể"), state="RECHECK_FAILED")])
    assert result["originals"] == {"ONLINE_VERIFIED": 1, "PENDING": 299}
    assert result["references"] == {"ONLINE_ANSWER_ONLY": 1, "PENDING": 14}
    assert result["variants"] == {"RECHECK_FAILED": 1}
    assert result["formal_acceptance"] == "LOCKED"
    assert result["deployment_authorized"] is False
    with pytest.raises(ValueError):
        check([dict(reference, context_sha256=None)])


@pytest.mark.parametrize("changes", [
    {"question_sha256": "b" * 64}, {"case_id": "301"}, {"variant_sha256": ""},
    {"case_id": "01"}, {"context_sha256": "a" * 64}, {"observation_sha256": ""},
    {"latency_ms": True}, {"observed_at": "2026-02-30T00:00:00Z"}, {"source_urls": []},
    {"source_urls": ["https://example.invalid"]}, {"source_urls": ["https://user@example.invalid/fact"]},
    {"source_urls": ["https://example.invalid/fact\n"]}, {"job_id": 9}, {"state": "PENDING"},
    {"claim": {"claim_id": "qa:claim", "revision": True}}, {"claim": {"claim_id": "qa:claim"}},
])
def test_rejects_invalid_web_evidence_even_when_signed(reviewed, changes):
    row, check = reviewed
    with pytest.raises(ValueError):
        check([dict(row, **changes)])


def test_rejects_modified_or_ambiguous_evidence(reviewed):
    row, check = reviewed
    for kwargs in (dict(verify_sha="b" * 40), dict(catalog_sha="b" * 64), dict(tamper=True),
                   dict(substitute_key=True)):
        with pytest.raises(ValueError):
            check([row], **kwargs)
    with pytest.raises(ValueError):
        check([row, row])


@pytest.mark.parametrize("change", [
    {"candidate_sha": "b"*40}, {"candidate_tree": "b"*39}, {"generation": True},
    {"generation": -1}, {"content_sha256": "x"*64}, {"target_sha256": "c"*63},
    {"evaluation": {}}, {"unreviewed": 1},
])
def test_signed_scope_must_identify_one_current_assessment(reviewed, change):
    from qa.selfqa_assessment import evaluation_identity
    row, _ = reviewed
    pin = dict(candidate_sha=SHA, candidate_tree="b"*40, generation=1, content_sha256="c"*64,
               target_sha256="d"*64, evaluation=evaluation_identity())
    raw = json.dumps(dict(version=2, web_sha=SHA, catalog_sha=CATALOG_SHA,
                          observations=[row], assessment={**pin, **change})).encode()
    envelope = manifest(SHA, {ARTIFACT: raw})
    key = Ed25519PrivateKey.generate()
    with pytest.raises(ValueError):
        summarize(raw, envelope, sign_manifest(envelope, key), trusted_key=key.public_key(), web_sha=SHA)
