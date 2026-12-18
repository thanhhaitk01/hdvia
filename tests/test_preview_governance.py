import base64
from hashlib import sha256
import json
import subprocess

import pytest

from qa.preview_governance import (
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
        message = json.dumps(row)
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
    with pytest.raises(RuntimeError, match="distinct approval actors"):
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
    from research_task_admission import research_stopped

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
        assert not research_stopped()
        clock[0] = approval.expires_at
        assert research_stopped()
    clock[0] = NOW
    with monitored_research(env, SHA, deadline=approval.expires_at):
        assert not research_stopped()
        monitor["stopped"] = True
        env.update(monitor_values())
        assert research_stopped()
        monitor["stopped"] = False
        env.update(monitor_values())
        assert research_stopped()


@pytest.mark.parametrize("entrypoint", ["qa.preview_unified_cycle", "qa.unified_review_feedback"])
def test_protected_entrypoints_hold_single_owner_before_database(entrypoint, governed, monkeypatch):
    import importlib
    policy, envelope = governed
    # The clean regression loads source without .git. Exercise the runtime
    # validation with one exact SHA returned by the checkout lookup.
    sha = SHA
    policy.update(mode="SINGLE_OWNER")
    env = envelope(actor="11", approver="11", key="owner", target_sha=sha)
    env.update(GITHUB_SHA=sha, HDVIA_UNIFIED_PREVIEW_SHA=sha, GITHUB_ACTIONS="true",
               GITHUB_REPOSITORY="thanhhaitk01/hdvia", GITHUB_EVENT_NAME="workflow_dispatch",
               GITHUB_REF="refs/heads/qa/issue-59-release-gate", VERCEL_ENV="qa",
               HDVIA_AUTOMATION_STOP="0", HDVIA_KNOWLEDGE_LEDGER_BACKEND="postgres",
               HDVIA_TASK_CHECKPOINT_BACKEND="postgres")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    def checkout(command, *, text):
        assert command == ["git", "rev-parse", "HEAD"] and text
        return sha + "\n"

    monkeypatch.setattr(subprocess, "check_output", checkout)
    monkeypatch.setattr("qa.preview_governance.time.time", lambda: NOW)
    with pytest.raises(RuntimeError, match="distinct approval actors"):
        importlib.import_module(entrypoint).main()
