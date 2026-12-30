import base64
from hashlib import sha256
import json
import subprocess

import pytest

from qa.preview_governance import (
    OWNER_RECEIPT_SCHEMA,
    OWNER_STANDARD_REVISION,
    OWNER_TECHNICAL_STATUS,
    POLICY_ENV,
    RECEIPT_ENV,
    RECEIPT_SCHEMA,
    SCHEMA,
    SIGNATURE_ENV,
    policy_digest,
    require_authorization,
    require_runtime_authorization,
)

SHA = "a" * 40
NOW = 1000
FINGERPRINT = "b" * 64
SCOPE = {
    "GITHUB_SHA": SHA,
    "HDVIA_UNIFIED_PREVIEW_SHA": SHA,
    "GITHUB_ACTIONS": "true",
    "GITHUB_REPOSITORY": "thanhhaitk01/hdvia",
    "GITHUB_EVENT_NAME": "workflow_dispatch",
    "GITHUB_REF": "refs/heads/qa/issue-59-release-gate",
    "VERCEL_ENV": "qa",
    "HDVIA_AUTOMATION_STOP": "0",
    "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "postgres",
    "HDVIA_TASK_CHECKPOINT_BACKEND": "postgres",
}


@pytest.fixture(scope="module")
def signing(tmp_path_factory):
    root = tmp_path_factory.mktemp("governance-signing")
    identities = {}
    for name in ("owner", "reviewer", "monitor"):
        secret = root / name
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(secret)], check=True)
        public = subprocess.check_output(["openssl", "pkey", "-in", str(secret), "-pubout"], text=True)
        identities[name] = public

    def sign(row, key):
        message = row if isinstance(row, str) else json.dumps(row)
        path = root / "receipt"
        path.write_text(message)
        signature = subprocess.check_output(
            ["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(root / key), "-in", str(path)])
        return {RECEIPT_ENV: message, SIGNATURE_ENV: base64.b64encode(signature).decode()}

    return identities, sign


@pytest.fixture
def governed(signing):
    keys, sign = signing
    monitor_der = base64.b64decode(keys["monitor"].splitlines()[1])
    policy = {"schema": SCHEMA, "revision": 1, "mode": "MULTI_OPERATOR",
              "owner": {"actor_id": "11", "public_key": keys["owner"]},
              "monitor_key_digest": sha256(monitor_der).hexdigest(),
              "worker_role": "hdvia_test_worker",
              "grants": [
                  {"actor_id": "22", "role": "OPERATOR", "kind": "EXTERNAL",
                   "expires_at": NOW + 50, "public_key": None},
                  {"actor_id": "33", "role": "APPROVER", "kind": "INTERNAL",
                   "expires_at": NOW + 25, "public_key": keys["reviewer"]},
              ]}

    def envelope(*, actor="22", approver="33", key="reviewer", **changes):
        row = {"schema": RECEIPT_SCHEMA, "policy_digest": policy_digest(policy),
               "target_sha": SHA, "run_id": "987", "run_attempt": "1",
               "actor_id": actor, "approver_id": approver, "issued_at": NOW, "action": "RUN_QA",
               **changes}
        return {POLICY_ENV: json.dumps(policy), "HDVIA_QA_MONITOR_PUBLIC_KEY": keys["monitor"],
                "GITHUB_RUN_ID": "987", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_ACTOR_ID": actor,
                "GITHUB_ACTOR": f"actor-{actor}", "GITHUB_TRIGGERING_ACTOR": f"actor-{actor}",
                **sign(row, key)}

    return policy, envelope


@pytest.fixture
def owner_technical(governed):
    policy, envelope = governed
    policy.update(mode="SINGLE_OWNER", revision=2)

    def approved(**changes):
        return {
            **SCOPE,
            **envelope(**{
                "actor": "11", "approver": "11", "key": "owner",
                "schema": OWNER_RECEIPT_SCHEMA, "action": "RUN_OWNER_TECHNICAL_QA",
                "standard_revision": OWNER_STANDARD_REVISION,
                "checkpoint_fingerprint": FINGERPRINT, **changes,
            }),
        }

    return policy, approved


def test_owner_approval_and_mode_change_preserve_independent_runtime_gate(governed):
    policy, envelope = governed
    multi_approval = envelope()
    allowed = require_runtime_authorization(multi_approval, SHA, now=NOW)
    assert allowed.audit_record()["distinct_approval_actors"]
    assert not allowed.audit_record()["independent_human_acceptance_verified"]

    policy.update(mode="SINGLE_OWNER", revision=2)
    solo = envelope(actor="11", approver="11", key="owner")
    approval = require_authorization(solo, SHA, now=NOW)
    assert approval.actor_id == approval.approver_id == "11"
    assert approval.expires_at == NOW + 301
    assert not approval.audit_record()["distinct_approval_actors"]
    with pytest.raises(RuntimeError, match="owner technical approval required"):
        require_runtime_authorization(solo, SHA, now=NOW)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(envelope(), SHA, now=NOW)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization({**multi_approval, POLICY_ENV: solo[POLICY_ENV]}, SHA, now=NOW)

    policy.update(mode="MULTI_OPERATOR", revision=3)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(envelope(actor="11", approver="11", key="owner"), SHA, now=NOW)


def test_temporary_roles_expire_and_policy_removal_revokes_approval(governed):
    policy, envelope = governed
    env = envelope()
    assert require_authorization(env, SHA, now=NOW + 24).expires_at == NOW + 25
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(env, SHA, now=NOW + 25)
    owner_approved = envelope(approver="11", key="owner")
    assert require_authorization(owner_approved, SHA, now=NOW + 49).expires_at == NOW + 50
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(owner_approved, SHA, now=NOW + 50)
    policy["grants"].pop(0)
    policy["revision"] += 1
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization({**env, POLICY_ENV: json.dumps(policy)}, SHA, now=NOW)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(envelope(), SHA, now=NOW)


def test_wrong_run_actor_action_and_signature_fail_closed(governed):
    _, envelope = governed
    env = envelope()
    for change in (
        {"GITHUB_RUN_ID": "986"},
        {"GITHUB_RUN_ATTEMPT": "2"},
        {"GITHUB_ACTOR_ID": "11"},
        {"GITHUB_TRIGGERING_ACTOR": "someone-else"},
        {SIGNATURE_ENV: "x" * 88},
        {RECEIPT_ENV: env[RECEIPT_ENV].replace('"987"', '"988"')},
    ):
        with pytest.raises(RuntimeError, match="unavailable"):
            require_authorization({**env, **change}, SHA, now=NOW)
    for invalid in (envelope(action="PUBLISH"), envelope(key="monitor"), envelope(key="owner"),
                    envelope(actor="33", approver="11", key="owner")):
        with pytest.raises(RuntimeError, match="unavailable"):
            require_authorization(invalid, SHA, now=NOW)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(env, "b" * 40, now=NOW)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(env, SHA, now=NOW - 1)


def test_approval_and_monitor_keys_cannot_be_reused(governed, signing):
    policy, envelope = governed
    keys, _ = signing
    lines = keys["monitor"].splitlines()
    policy["owner"]["public_key"] = "\n".join([lines[0], lines[1][:20], lines[1][20:], lines[2], ""])
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(envelope(), SHA, now=NOW)
    policy["owner"]["public_key"] = keys["owner"]
    policy["grants"][1]["public_key"] = keys["owner"]
    with pytest.raises(RuntimeError, match="unavailable"):
        require_authorization(envelope(), SHA, now=NOW)


def test_monitor_stop_and_approval_deadline_each_stop_research(governed, signing, monkeypatch):
    from qa.preview_security_gate import monitored_research
    from research_task_admission import _STOP_CHECKS, research_stopped
    import os

    _, envelope = governed
    keys, sign = signing
    env = envelope()
    monitor = {"target_sha": SHA, "run_id": "987", "run_attempt": "1",
               "issued_at": NOW, "stopped": False, "signals": [],
               "security_state": {"revision": 0, "latched_components": []}}

    def monitor_values():
        signed = sign(monitor, "monitor")
        return {"HDVIA_QA_MONITOR_RECEIPT": signed[RECEIPT_ENV],
                "HDVIA_QA_MONITOR_SIGNATURE": signed[SIGNATURE_ENV],
                "HDVIA_QA_MONITOR_PUBLIC_KEY": keys["monitor"]}

    approval = require_runtime_authorization(env, SHA, now=NOW)
    clock = [NOW]
    monkeypatch.setattr("qa.preview_security_gate.time.time", lambda: clock[0])
    env.update(monitor_values())
    with monitored_research(env, SHA, deadline=approval.expires_at):
        # Exercise the independent monitor fixture while retaining the actual
        # process STOP signal on the public admission boundary.
        monitor_stop = _STOP_CHECKS.get()[-1]
        assert not monitor_stop()
        assert research_stopped() == (os.environ.get("HDVIA_AUTOMATION_STOP", "0") != "0")
        clock[0] = approval.expires_at
        assert monitor_stop() and research_stopped()
    clock[0] = NOW
    with monitored_research(env, SHA, deadline=approval.expires_at):
        # Exercise the independent monitor fixture while retaining the actual
        # process STOP signal on the public admission boundary.
        monitor_stop = _STOP_CHECKS.get()[-1]
        assert not monitor_stop()
        assert research_stopped() == (os.environ.get("HDVIA_AUTOMATION_STOP", "0") != "0")
        monitor["stopped"] = True
        env.update(monitor_values())
        assert monitor_stop() and research_stopped()
        monitor["stopped"] = False
        env.update(monitor_values())
        assert monitor_stop() and research_stopped()


@pytest.mark.parametrize(("original", "duplicate"), [
    ('"run_attempt": "1"', '"run_attempt": "1", "run_attempt": "1"'),
    ('"revision": 0', '"revision": 0, "revision": 0'),
])
def test_signed_monitor_receipt_requires_unique_fields(signing, original, duplicate):
    from qa.preview_security_gate import require_clearance

    keys, sign = signing
    monitor = {"target_sha": SHA, "run_id": "987", "run_attempt": "1", "issued_at": NOW,
               "stopped": False, "signals": [], "security_state": {"revision": 0, "latched_components": []}}
    raw = json.dumps(monitor)

    def clearance_env(receipt):
        signed = sign(receipt, "monitor")
        return {"HDVIA_QA_MONITOR_RECEIPT": signed[RECEIPT_ENV],
                "HDVIA_QA_MONITOR_SIGNATURE": signed[SIGNATURE_ENV],
                "HDVIA_QA_MONITOR_PUBLIC_KEY": keys["monitor"],
                "GITHUB_RUN_ID": "987", "GITHUB_RUN_ATTEMPT": "1"}

    require_clearance(clearance_env(raw), SHA, now=NOW)
    with pytest.raises(RuntimeError, match="receipt unavailable"):
        require_clearance(clearance_env(raw.replace(original, duplicate)), SHA, now=NOW)


@pytest.mark.parametrize("entrypoint", ["qa.preview_unified_cycle", "qa.unified_review_feedback"])
def test_protected_entrypoints_hold_single_owner_before_database(entrypoint, governed, monkeypatch):
    import importlib
    policy, envelope = governed
    # The clean regression loads source without .git. Exercise the runtime
    # validation with one exact SHA returned by the checkout lookup.
    sha = SHA
    policy.update(mode="SINGLE_OWNER")
    env = envelope(actor="11", approver="11", key="owner", target_sha=sha)
    env.update(SCOPE)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    def checkout(command, *, text):
        assert command == ["git", "rev-parse", "HEAD"] and text
        return sha + "\n"

    monkeypatch.setattr(subprocess, "check_output", checkout)
    monkeypatch.setattr("qa.preview_governance.time.time", lambda: NOW)
    with pytest.raises(RuntimeError, match="owner technical approval required"):
        importlib.import_module(entrypoint).main()


def test_signed_owner_amendment_only_grants_protected_technical_qa(owner_technical):
    policy, approved = owner_technical
    env = approved()
    proof = require_runtime_authorization(env, SHA, now=NOW).owner_technical_receipt()
    assert proof == {
        "governance_status": OWNER_TECHNICAL_STATUS,
        "governance_standard_revision": OWNER_STANDARD_REVISION,
        "governance_approval_digest": sha256(env[RECEIPT_ENV].encode()).hexdigest(),
        "checkpoint_fingerprint": FINGERPRINT,
        "independent_human_acceptance_verified": False,
        "release_authorized": False,
    }
    delegated = require_runtime_authorization(approved(actor="22"), SHA, now=NOW)
    assert delegated.audit_record()["distinct_approval_actors"]
    assert not delegated.audit_record()["independent_human_acceptance_verified"]
    for fields in (
        {"VERCEL_ENV": "production"}, {"GITHUB_REF": "refs/heads/main"},
        {"GITHUB_EVENT_NAME": "schedule"}, {"HDVIA_AUTOMATION_STOP": "1"},
    ):
        with pytest.raises(RuntimeError, match="Explicit exact-revision isolated"):
            require_runtime_authorization({**env, **fields}, SHA, now=NOW)

    policy.update(mode="MULTI_OPERATOR", revision=3)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_runtime_authorization({**env, POLICY_ENV: json.dumps(policy)}, SHA, now=NOW)
    with pytest.raises(RuntimeError, match="unavailable"):
        require_runtime_authorization(approved(actor="22"), SHA, now=NOW)


def test_owner_signature_binds_amendment_and_checkpoint(owner_technical):
    _, approved = owner_technical
    env = approved()
    for invalid in (
        approved(standard_revision="future-amendment"),
        approved(action="PUBLISH"),
        approved(key="monitor"), approved(approver="33", key="reviewer"),
        approved(checkpoint_fingerprint="garbage"),
        {**env, RECEIPT_ENV: env[RECEIPT_ENV].replace(FINGERPRINT, "c" * 64)},
    ):
        with pytest.raises(RuntimeError, match="unavailable"):
            require_runtime_authorization(invalid, SHA, now=NOW)


@pytest.mark.parametrize("entrypoint", ["qa.preview_unified_cycle", "qa.unified_review_feedback"])
def test_owner_approval_cannot_replace_monitor_clearance(entrypoint, owner_technical, monkeypatch):
    import importlib

    _, approved = owner_technical
    for key, value in approved().items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HDVIA_QA_MONITOR_RECEIPT", raising=False)
    monkeypatch.setattr(subprocess, "check_output", lambda command, *, text: SHA)
    monkeypatch.setattr("qa.preview_governance.time.time", lambda: NOW)
    with pytest.raises(RuntimeError, match="monitor receipt unavailable"):
        importlib.import_module(entrypoint).main()


def test_paired_owner_receipt_requires_the_same_approval_from_both_stages(owner_technical):
    from qa.unified_cycle_pair import REVISION_ENV, run_pair

    _, approved = owner_technical
    env = approved()
    authorization = require_runtime_authorization(env, SHA, now=NOW)
    proof = authorization.owner_technical_receipt()
    common = {"target_sha": SHA, "handoff_revision": 2, "quality_gaps_closed": 0,
              "publication_authorized": False, **proof}
    collection = {**common, "state": "CYCLE_REVIEW_REQUIRED", "published": 0, "executed_tasks": 0,
                  "external_ai_calls": 0, "production_writes": 0}
    review = {**common, "state": "INDEPENDENT_REVIEW_REQUIRED", "reviewed": 2,
              "actual_answer_retests": 0, "score_delta": 0, "all_processes_running": False}

    def invoke(stage, child_env):
        if stage == "qa.preview_unified_cycle":
            return collection
        assert child_env[REVISION_ENV] == "2"
        return review

    receipt = run_pair(env, SHA, runner=invoke, authorization=authorization)
    assert {key: receipt[key] for key in proof} == proof
    review["checkpoint_fingerprint"] = "c" * 64
    with pytest.raises(RuntimeError, match="Owner review receipt mismatch"):
        run_pair(env, SHA, runner=invoke, authorization=authorization)
    collection.pop("governance_status")
    with pytest.raises(RuntimeError, match="Owner collection receipt mismatch"):
        run_pair(env, SHA, runner=invoke, authorization=authorization)
