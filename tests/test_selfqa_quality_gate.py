import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qa import selfqa_quality_gate as gate
from qa.selfqa_technical import observation_digest
from release_integrity_signature import manifest, sign_manifest
from selfqa_catalog import CATALOG_SHA, catalog, fingerprint, reference_catalog

SHA = "a" * 40
TREE = "b" * 40
TARGET = "e" * 64


def bind(report):
    score = report["selfqa"]
    payload = {"target_sha": SHA, "target_tree": TREE, "evaluation": gate.evaluation_identity(),
               "assessed_at": "2026-12-26T16:08:09+00:00",
               "cases": [{"number": row["number"], "question_sha256": row["question_sha256"],
                          "observation_sha256": "a" * 64, "decision_sha256": "b" * 64,
                          "accepted": row["diagnostic"] is None} for row in score["cases"]],
               "references": [{"case_id": row["case_id"], "question_sha256": row["question_sha256"],
                               "context_sha256": row["context_sha256"], "observation_sha256": "c" * 64,
                               "status": row["content_diagnostic"]} for row in score["references"]]}
    score["content_receipt"] = dict(payload, content_sha256=observation_digest(payload))


@pytest.fixture
def report():
    report = {
        "state": "QA_DIAGNOSTIC_ONLY", "stage": "complete", "candidate_sha": SHA, "generation": 4,
        "target_sha256": TARGET,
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
    bind(report)
    return report


def verify(report, *, change_key=False, generation=4, replay=False, expected_evaluation=None):
    if expected_evaluation is None:
        expected_evaluation = gate.evaluation_identity()
    key = Ed25519PrivateKey.generate()
    raw = json.dumps(report).encode()
    signed = manifest(SHA, {gate.ARTIFACT: raw})
    if replay:
        raw += b" "
    return gate.verify(
        raw, signed, sign_manifest(signed, key),
        trusted_key=Ed25519PrivateKey.generate().public_key() if change_key else key.public_key(),
        expected_sha=SHA, expected_tree=TREE, expected_generation=generation,
        expected_evaluation=expected_evaluation, expected_target_sha256=TARGET,
        expected_content_sha256=report.get("selfqa", {}).get("content_receipt", {}).get("content_sha256", "a"*64),
    )


def test_exact_threshold_never_authorizes_release(report):
    result = verify(report)
    assert (result["state"], result["passed"], result["references_passed"]) == ("QUALITY_PASS", 210, 15)
    assert result["release_authorized"] is result["deployment_authorized"] is False
    assert result["formal_acceptance"] == "LOCKED" and result["web_acceptance"] == "PENDING"
    assert result["evaluation"]["rubric_version"] == "hdvia-evidence-4"


@pytest.mark.parametrize("stale_field", [
    "rubric_version", "catalog_sha", "reference_catalog_sha", "source_policy", "source_policy_sha",
])
def test_reject_matching_stale_report_and_review_identity(report, stale_field):
    # Even when the two supplied identities agree, the code must pin its own rubric and catalogs.
    identity = report["selfqa"]["evaluation"]
    identity[stale_field] = "obsolete"
    with pytest.raises(ValueError, match="Unexpected evaluator identity"):
        verify(report, expected_evaluation=dict(identity))


def test_reject_signed_report_without_version(report):
    identity = report["selfqa"]["evaluation"]
    del identity["rubric_version"]
    with pytest.raises(ValueError, match="Unexpected evaluator identity"):
        verify(report, expected_evaluation=dict(identity))


@pytest.mark.parametrize("field", ["rubric_version", "source_policy_sha"])
def test_current_report_requires_independent_current_identity(report, field):
    expected = dict(report["selfqa"]["evaluation"])
    expected[field] = "obsolete"
    with pytest.raises(ValueError, match="Unexpected evaluator identity"):
        verify(report, expected_evaluation=expected)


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
    bind(report)
    result = verify(report)
    assert (result["state"], result["technical_execution"], result["references_passed"]) == (
        "BELOW_QUALITY_GATE", 300, 14)
    score["content"]["gate_failures"].clear()
    with pytest.raises(ValueError):
        verify(report)


def selected_files(directory, report, *, key=None):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    key = key or Ed25519PrivateKey.generate()
    folder = directory / "board" / "quality"
    folder.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(report).encode()
    bundle = manifest(SHA, {gate.ARTIFACT: raw})
    (folder / gate.ARTIFACT).write_bytes(raw)
    (folder / "manifest.json").write_text(json.dumps(bundle))
    (folder / "signature.hex").write_text(sign_manifest(bundle, key))
    public = directory / "reviewer.pem"
    public.write_bytes(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    approved = directory / "approved.json"
    pin = dict(candidate_sha=SHA, candidate_tree=TREE, generation=4, target_sha256=TARGET,
               content_sha256=report["selfqa"]["content_receipt"]["content_sha256"],
               evaluation=gate.evaluation_identity())
    approved.write_text(json.dumps(pin))
    return {"HDVIA_QA_APPROVED_RESULT_FILE": str(approved), "HDVIA_QA_BOARD_DIRECTORY": str(folder.parent),
            "HDVIA_QA_BOARD_PUBLIC_KEY_FILE": str(public)}, approved, folder


def test_one_selected_result_for_cli_and_admin(tmp_path, report, monkeypatch, capsys):
    from qa.acceptance_board import readiness
    env, approved, folder = selected_files(tmp_path, report)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    for old in ("latest_report.json", "full_report.json", "hdvia-qa-readiness.json"):
        (folder.parent / old).write_text('{"content":0,"references":0}')
    result = gate.selected_result(env)
    assert result["state"] == "QUALITY_PASS" and result["passed"] == 210
    assert result["release_authorized"] is result["deployment_authorized"] is False
    monkeypatch.setattr("sys.argv", ["selfqa_quality_gate"])
    assert gate.main() == 0
    assert json.loads(capsys.readouterr().out) == result
    view = readiness(env, "c"*40)
    assert view["scorecard"]["content"] == 210 and view["scorecard"]["references"] == 15
    assert view["version_alignment"] == "DIFFERENT" and not view["release_authorized"]
    assert view["candidate"] is None
    assert gate.selected_result(dict(env, HDVIA_UNIFIED_PREVIEW_SHA="f"*40))["state"] == "HOLD"
    approved.unlink()
    assert gate.main() == 2
    assert json.loads(capsys.readouterr().out)["scorecard"] is None
    assert readiness(env, SHA)["scorecard"] is None


@pytest.mark.parametrize("key,value", [
    ("candidate_sha", "f"*40), ("candidate_tree", "f"*40), ("generation", 3), ("generation", True),
    ("target_sha256", "1"*64), ("content_sha256", "2"*64), ("evaluation", {}), ("extra", "legacy"),
])
def test_wrong_approval_never_falls_back_to_other_scores(tmp_path, report, key, value):
    env, approved, folder = selected_files(tmp_path, report)
    pin = json.loads(approved.read_text())
    pin[key] = value
    approved.write_text(json.dumps(pin))
    result = gate.selected_result(env)
    assert result["state"] == "HOLD" and result["scorecard"] is None
    assert not result["release_authorized"]


def test_a_second_signature_cannot_substitute_a_better_result(tmp_path, report):
    key = Ed25519PrivateKey.generate()
    env, approved, folder = selected_files(tmp_path, report, key=key)
    score = report["selfqa"]
    score["cases"][210].update(diagnostic=None, ledger=None, reason=None)
    score["content"]["passed"] = 211
    bind(report)
    raw = json.dumps(report).encode()
    bundle = manifest(SHA, {gate.ARTIFACT: raw})
    (folder / gate.ARTIFACT).write_bytes(raw)
    (folder / "manifest.json").write_text(json.dumps(bundle))
    (folder / "signature.hex").write_text(sign_manifest(bundle, key))
    assert gate.selected_result(env)["state"] == "HOLD"


def test_selected_below_threshold_stays_below_even_if_legacy_passed(report, tmp_path):
    score = report["selfqa"]
    score["references"][0]["content_diagnostic"] = "EVIDENCE_GAP"
    score["content"]["gate_failures"] = ["unesco-948:EVIDENCE_GAP"]
    bind(report)
    env, approved, folder = selected_files(tmp_path, report)
    (folder.parent / "latest_report.json").write_text('{"passed":300,"references":15}')
    result = gate.selected_result(env)
    assert result["state"] == "BELOW_QUALITY_GATE" and result["references_passed"] == 14
    assert result["scorecard"]["content"] == 210


@pytest.mark.parametrize("mutation", ["signature", "large", "duplicate", "future", "missing_target", "pin_in_bundle"])
def test_unverifiable_selection_hides_all_counts(report, tmp_path, mutation):
    if mutation == "missing_target":
        report.pop("target_sha256")
    if mutation == "future":
        binding = report["selfqa"]["content_receipt"]
        binding["assessed_at"] = "2099-01-01T00:00:00+00:00"
        binding.pop("content_sha256")
        binding["content_sha256"] = observation_digest(binding)
    env, pin, folder = selected_files(tmp_path, report)
    if mutation == "signature":
        (folder / "signature.hex").write_text("0"*128)
    if mutation == "large":
        (folder / gate.ARTIFACT).write_bytes(b" " * 2_000_001)
    if mutation == "duplicate":
        pin.write_text('{"generation":4,' + pin.read_text()[1:])
    if mutation == "pin_in_bundle":
        env["HDVIA_QA_APPROVED_RESULT_FILE"] = str(pin.rename(folder / "pin.json"))
    result = gate.selected_result(env)
    assert result["state"] == "HOLD" and result["scorecard"] is None


@pytest.mark.parametrize("drift", ["web", "technical", "selected", None])
def test_one_real_signature_chain_for_cli_admin_and_browser(tmp_path, report, drift):
    """Use independent, ephemeral synthetic signers. Never write a production approval."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from qa import acceptance_board as board
    from qa import selfqa_web_receipts as web
    reviewer = Ed25519PrivateKey.generate()
    browser = Ed25519PrivateKey.generate()
    env, approved, quality = selected_files(tmp_path, report, key=reviewer)
    pin = json.loads(approved.read_text())
    env["HDVIA_UNIFIED_PREVIEW_SHA"] = SHA
    key = tmp_path / "web.pem"
    key.write_bytes(browser.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    env["HDVIA_WEB_REVIEW_PUBLIC_KEY_FILE"] = str(key)

    def write(folder, name, payload, signer):
        folder.mkdir(exist_ok=True)
        raw = json.dumps(payload).encode()
        envelope = manifest(SHA, {name: raw})
        (folder / name).write_bytes(raw)
        (folder / "manifest.json").write_text(json.dumps(envelope))
        (folder / "signature.hex").write_text(sign_manifest(envelope, signer))

    technical = dict(pin, technical=300, content=210, references=15, latency_ms={"p50": 5, "p95": 8},
                     components=board.COMPONENTS, items={"01": "TECHNICAL_PASS"})
    packet = dict(version=2, web_sha=SHA, catalog_sha=CATALOG_SHA, assessment=dict(pin), observations=[
        dict(case_id="1", question_sha256=fingerprint(catalog()[0]), context_sha256=None,
             variant_sha256=None, latency_ms=5, claim=None, source_urls=[],
             observed_at="2026-12-26T17:00:00Z", state="ONLINE_ANSWER_ONLY", observation_sha256="2"*64)])
    if drift == "web":
        packet["assessment"]["generation"] += 1
    if drift == "technical":
        technical["target_sha256"] = "0"*64
    if drift == "selected":
        approved.write_text(json.dumps(dict(pin, generation=pin["generation"] + 1)))
    write(quality.parent, board.ARTIFACT, technical, reviewer)
    write(quality.parent / "web", web.ARTIFACT, packet, browser)
    view = board.readiness(env, SHA)
    selected = gate.selected_result(env)
    assert view["quality_state"] == selected["state"]
    assert not view["release_authorized"] and view["web_acceptance"] == "PENDING"
    if drift == "selected":
        assert selected["state"] == "HOLD" and view["scorecard"] is view["candidate"] is view["web"] is None
    else:
        assert view["scorecard"]["content"] == selected["passed"] == 210
        assert view["quality_identity"] == pin
        assert (view["candidate"] is None) == (drift == "technical")
        assert (view["web"] is None) == (drift == "web")


def test_selection_changed_during_verification_returns_no_score(tmp_path, report, monkeypatch):
    env, approved, _ = selected_files(tmp_path, report)
    verify = gate.verify
    def rotate(*args, **kwargs):
        result = verify(*args, **kwargs)
        approved.write_text("{}")
        return result
    monkeypatch.setattr(gate, "verify", rotate)
    result = gate.selected_result(env)
    assert result["state"] == "HOLD" and result["scorecard"] is None
