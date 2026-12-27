"""Only show counts from a signed report with the current scoring identity."""
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from jinja2 import DictLoader, Environment, StrictUndefined

from qa import acceptance_board as board
from qa import selfqa_quality_gate as gate
from qa.selfqa_quality_gate import evaluation_identity
from release_integrity_signature import manifest, sign_manifest


def render(result):
    template = Path(__file__).resolve().parents[1] / "templates" / "admin_learning_center.html"
    env = Environment(loader=DictLoader({"base.html": "{% block content %}{% endblock %}"}),
                      undefined=StrictUndefined, autoescape=True)
    return env.from_string(template.read_text(encoding="utf-8")).render(
        learning={"ok": False, "acceptance": result},
        url_for=lambda endpoint, **params: endpoint + "?phase=" + params["phase"])


def signed(directory, **overrides):
    key = Ed25519PrivateKey.generate()
    public = directory / "reviewer.pem"
    public.write_bytes(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    receipt = dict(candidate_sha="a" * 40, candidate_tree="a" * 40, content_sha256="d" * 64,
                   technical=300, content=85, references=7,
                   latency_ms={"p50": 3, "p95": 16}, components=board.COMPONENTS, items={})
    receipt.update(overrides)
    raw = json.dumps(receipt).encode()
    envelope = manifest(receipt["candidate_sha"], {board.ARTIFACT: raw})
    (directory / board.ARTIFACT).write_bytes(raw)
    (directory / "manifest.json").write_text(json.dumps(envelope))
    (directory / "signature.hex").write_text(sign_manifest(envelope, key))
    return {"HDVIA_QA_BOARD_DIRECTORY": str(directory), "HDVIA_QA_BOARD_PUBLIC_KEY_FILE": str(public)}


def select(monkeypatch, *, passed=False):
    score = board.score_policy.summary(300, 210 if passed else 85, 15 if passed else 7)
    chosen = dict(state="QUALITY_PASS" if passed else "BELOW_QUALITY_GATE", scorecard=score,
                  candidate_sha="a"*40, candidate_tree="a"*40, content_sha256="d"*64,
                  generation=123, evaluation=evaluation_identity())
    monkeypatch.setattr(gate, "selected_result", lambda env: chosen)
    return chosen


def test_one_score_preserves_distinct_counts_and_web_boundary(tmp_path, monkeypatch):
    select(monkeypatch)
    result = board.readiness(signed(tmp_path, evaluation=evaluation_identity()), "b" * 40, phase="5")
    html = render(result)
    assert html.count('id="qa-scorecard"') == 1
    assert "85/300 (28,33%)" in html and "215 câu chưa đạt" in html
    assert "300/300" in html and "7/15" in html and "208 câu" not in html
    assert "<td>210</td><td>125</td>" in html and "<td>15</td><td>8</td>" in html
    assert "Khác SHA" in html and "Chờ nghiệm thu" in html and "NO-GO" in html
    assert result["gaps"] == dict(technical=0, content=125, references=8, unassessed=36)
    assert result["web"] is None and result["web_acceptance"] == "PENDING"


def test_perfect_unversioned_receipt_is_still_unversioned(tmp_path, monkeypatch):
    monkeypatch.setattr(board.score_policy, "summary", lambda *_: pytest.fail("No scoring identity"))
    result = board.readiness(signed(tmp_path, content=300, references=15), "a" * 40)
    assert result["candidate_evidence"] == "UNVERIFIED"
    assert result["scorecard"] is result["candidate"] is result["gaps"] is None
    assert result["formal_acceptance"] == "LOCKED" and not result["release_authorized"]
    html = render(result)
    assert "Chưa xác minh được" in html and "NO-GO" in html and "300/300" not in html


@pytest.mark.parametrize("kind", ["missing", "tampered", "injected_version"])
def test_unknown_or_invalid_evidence_never_computes_a_score(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(board.score_policy, "summary", lambda *_: pytest.fail("No verified counts"))
    env = {}
    if kind == "tampered":
        env = signed(tmp_path, evaluation=evaluation_identity())
        (tmp_path / board.ARTIFACT).write_bytes(b"{}")
    elif kind == "injected_version":
        env = signed(tmp_path, evaluation=evaluation_identity(), rubric_version="v2")
    result = board.readiness(env, None)
    assert result["scorecard"] is result["gaps"] is result["candidate"] is None
    html = render(result)
    assert 'id="qa-scorecard"' not in html and "0/300" not in html
    assert ("Chờ biên nhận" if kind == "missing" else "Chưa xác minh được") in html


def test_signed_current_identity_is_bound_to_every_scoring_input(tmp_path, monkeypatch):
    select(monkeypatch)
    identity = evaluation_identity()
    result = board.readiness(signed(tmp_path, evaluation=identity), "a"*40)
    assert result["scorecard"]["rubric_verified"] is True
    assert result["scorecard"]["rubric_version"] == identity["rubric_version"]
    assert "Bộ chấm đã đối chiếu" in render(result)
    assert identity["rubric_version"] in render(result)
    for field in identity:
        result = board.readiness(signed(tmp_path, evaluation=dict(identity, **{field: "wrong"})), None)
        assert result["scorecard"]["rubric_version"] == identity["rubric_version"]
        assert result["candidate_evidence"] == "UNVERIFIED"
        assert result["candidate"] is None


@pytest.mark.parametrize("reason", ["MISSING", "UNVERIFIED"])
def test_signed_legacy_totals_never_fill_a_missing_selected_score(tmp_path, monkeypatch, reason):
    monkeypatch.setattr(gate, "selected_result",
                        lambda env: dict(state="HOLD", scorecard=None, reason=reason))
    env = signed(tmp_path, content=298, references=15, evaluation=evaluation_identity())
    result = board.readiness(env, "a"*40)
    assert result["scorecard"] is result["quality_identity"] is result["gaps"] is None
    assert result["quality_state"] == "HOLD" and result["quality_reason"] == reason
    assert result["candidate_evidence"] == "OBSERVED"
    assert {"content", "technical", "references"}.isdisjoint(result["candidate"])
    html = render(result)
    assert 'id="qa-scorecard"' not in html and "298/300" not in html
    assert ("Chờ biên nhận" if reason == "MISSING" else "Chưa xác minh được") in html


@pytest.mark.parametrize("field,stale", [
    ("candidate_sha", "b"*40), ("candidate_tree", "b"*40), ("content_sha256", "c"*64),
    ("content", 299), ("references", 15), ("technical", 298),
])
def test_unrelated_board_metadata_cannot_replace_or_annotate_a_score(tmp_path, monkeypatch, field, stale):
    selected = select(monkeypatch)
    env = signed(tmp_path, evaluation=evaluation_identity(),
                 items={"01":"TECHNICAL_PASS"}, **{field: stale})
    result = board.readiness(env, "b"*40)
    assert result["quality_identity"]["candidate_sha"] == selected["candidate_sha"]
    assert result["quality_state"] == "BELOW_QUALITY_GATE"
    assert result["candidate"] is None and result["candidate_evidence"] == "DIFFERENT"
    assert result["gaps"]["unassessed"] == 36 and result["version_alignment"] == "DIFFERENT"
    assert result["phases"][0]["items"][0]["state"] == "NOT_ASSESSED"
    html = render(result)
    assert "85/300" in html and "299/300" not in html and "123" in html and "Khác SHA" in html
    assert "Độ trễ QA" not in html and html.count('id="qa-scorecard"') == 1


def test_old_low_score_cannot_veto_selected_quality_pass(tmp_path, monkeypatch):
    select(monkeypatch, passed=True)
    env = signed(tmp_path, evaluation=evaluation_identity(), content=0,
                 references=7, items={"25":"FAILED"})
    result = board.readiness(env, "a"*40, phase="5")
    assert result["quality_state"] == "QUALITY_PASS"
    assert result["candidate"] is None and result["phases"][0]["items"][0]["state"] == "NOT_ASSESSED"
    html = render(result)
    assert html.count('id="qa-scorecard"') == 1 and "210/300" in html and "7/15" not in html
    assert "Đạt ngưỡng chất lượng" in html and "NO-GO" in html


def test_selected_score_works_without_old_board_and_never_releases(monkeypatch):
    select(monkeypatch, passed=True)
    result = board.readiness({}, "a"*40)
    assert result["quality_state"] == "QUALITY_PASS"
    assert result["candidate"] is None and result["version_alignment"] == "MATCH"
    assert result["web_acceptance"] == "PENDING" and not result["release_authorized"]
    html = render(result)
    assert "210/300" in html and "15/15" in html and "NO-GO" in html
    assert "Trùng SHA" in html and "Độ trễ QA" not in html
