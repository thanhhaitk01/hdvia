"""Synthetic detached evidence, with no database or transport."""
from hashlib import sha256
import json

import pytest

from conversation_engine import ConversationIntelligenceEngine
from qa.media_review_scope import _digest, reviewed_media_answer
from qa.operational_evidence import scoped_provider_answer
from qa.reviewed_inputs import reviewed_inputs
from self_qa_loop import evaluate_case
from selfqa_catalog import fingerprint
from test_explicit_evidence_scope import SOURCE, WHEN, _asset, isolated, provider_receipt

SHA, TREE = "a" * 40, "b" * 40
WEATHER = "Thời tiết hiện tại và dự báo sắp tới ảnh hưởng thế nào đến Huế?"
MEDIA = "Ảnh/video đại diện nào xác thực đúng Huế và có nguồn rõ ràng?"


def bundle():
    records = [_asset("photo"), _asset("film", "video")]
    snapshot = dict(request_sha256=fingerprint(MEDIA), entity_id="dst:hue", assets=records,
                    inventory_sha256=_digest(records), scope="EXACT_REQUEST_SNAPSHOT", checked_at=WHEN.isoformat())
    return dict(schema="hdvia-reviewed-inputs-v1", target_sha=SHA, target_tree=TREE, review_time=WHEN.isoformat(),
                purpose="INTERNAL_QA_ONLY", publication_authorized=False, execution_authorized=False,
                provider_sources=[SOURCE], media_sources=[SOURCE], media_receipts=[snapshot],
                provider_receipts=[provider_receipt(WEATHER, "scope", "Dữ liệu giả lập thời tiết Huế.")])


def replay(data, **options):
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    params = dict(expected_sha256=sha256(raw).hexdigest(), target_sha=SHA, target_tree=TREE, review_time=WHEN)
    return reviewed_inputs(raw, **{**params, **options})


def assert_closed():
    assert scoped_provider_answer(WEATHER, "WEATHER") is None
    assert reviewed_media_answer(MEDIA) is None


def test_both_channels_bound_to_review_and_cleared(isolated):
    engine = ConversationIntelligenceEngine()
    data = bundle()
    raw = json.dumps(data).encode()
    with replay(raw) as summary:
        assert summary == dict(sha256=sha256(raw).hexdigest(), review_time=WHEN.isoformat(),
                               provider_receipts=1, media_receipts=1,
                               publication_authorized=False, execution_authorized=False)
        for q, intent in [(WEATHER, "WEATHER"), (MEDIA, "MEDIA")]:
            result = engine.answer(q, allow_inline_research=False)
            assert evaluate_case(q, intent, result, review_time=WHEN)["ok"]
    assert_closed()
    assert not evaluate_case(MEDIA, "MEDIA", result, review_time=WHEN)["ok"]


@pytest.mark.parametrize("missing", ["provider", "media"])
def test_one_channel_only_and_cleanup_on_exception(isolated, missing):
    data = bundle()
    data[missing + "_receipts"] = []
    data[missing + "_sources"] = []
    with pytest.raises(RuntimeError, match="caller"):
        with replay(data):
            assert (scoped_provider_answer(WEATHER, "WEATHER") is None) == (missing == "provider")
            assert (reviewed_media_answer(MEDIA) is None) == (missing == "media")
            raise RuntimeError("caller")
    assert_closed()


@pytest.mark.parametrize("changes", [
    dict(expected_sha256="0" * 64), dict(target_sha=TREE), dict(target_tree=SHA),
    dict(review_time=WHEN.replace(tzinfo=None)), dict(review_time=WHEN.replace(minute=10)),
])
def test_external_binding_is_required(isolated, changes):
    with pytest.raises(ValueError), replay(bundle(), **changes):
        pytest.fail("unbound review")
    assert_closed()


@pytest.mark.parametrize("change", [
    dict(publication_authorized=0), dict(execution_authorized=True), dict(extra=True),
    dict(provider_receipts=[], media_receipts=[]), dict(provider_sources=[]),
    dict(media_sources=["https://other.invalid"]), dict(provider_sources=[SOURCE, SOURCE]),
    dict(media_sources=["http://invalid"]), dict(provider_receipts=[{}]),
])
def test_fail_closed_before_serving(isolated, change):
    with pytest.raises(ValueError), replay({**bundle(), **change}):
        pytest.fail("unapproved scope")
    assert_closed()


@pytest.mark.parametrize("change", [
    dict(request_sha256="0" * 64), dict(status="REVOKED"), dict(transport_status=429),
    dict(valid_to=WHEN.isoformat()), dict(coordinates=[[0, 0]]), dict(subject_ids=["dst:other"]),
    dict(source_url=[]),
])
def test_bad_provider_holds_both_channels(isolated, change):
    data = bundle()
    data["provider_receipts"][0].update(change)
    with pytest.raises(ValueError), replay(data):
        pytest.fail("bad provider receipt")
    assert_closed()


def test_unsupported_rights_or_duplicate_keys(isolated):
    raw = json.dumps(bundle()).encode()
    data = bundle()
    row = data["media_receipts"][0]
    row["assets"][0]["rights"] = "WITHDRAWN"
    row["inventory_sha256"] = _digest(row["assets"])
    for invalid in (data, b'{"execution_authorized":true,' + raw[1:], b'\xff'):
        with pytest.raises(ValueError), replay(invalid):
            pytest.fail("invalid review")
        assert_closed()


def test_nonisolated_context_denied(isolated, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(ValueError), replay(bundle()):
        pytest.fail("nonisolated QA")


@pytest.mark.parametrize("channel", ["provider_receipts", "media_receipts"])
def test_duplicate_receipt_restores_enclosing_review(isolated, channel):
    data = bundle()
    with replay(data):
        data[channel] *= 2
        with pytest.raises(ValueError), replay(data):
            pytest.fail("duplicate receipt")
        assert scoped_provider_answer(WEATHER, "WEATHER")["data_status"] == "LIVE"
        assert reviewed_media_answer(MEDIA)["media_mode"] == "ILLUSTRATION"
    assert_closed()
