"""Human authorization for one protected QA worker run.

The separately signed monitor clearance and existing source, publication and
release gates still apply. A role assignment does not certify who controls a key.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import subprocess
import time

from qa.preview_security_gate import verify_receipt

SCHEMA = "hdvia-qa-governance-v1"
RECEIPT_SCHEMA = "hdvia-qa-approval-v1"
OWNER_RECEIPT_SCHEMA = "hdvia-qa-owner-technical-approval-v2"
OWNER_STANDARD_REVISION = "hdvia-qa-governance-amendment-1"
OWNER_TECHNICAL_STATUS = "OWNER_APPROVED_TECHNICAL_QA"
APPROVAL_SECONDS = 300
ED25519_SPKI = bytes.fromhex("302a300506032b6570032100")
POLICY_ENV = "HDVIA_QA_GOVERNANCE_POLICY"
RECEIPT_ENV = "HDVIA_QA_GOVERNANCE_RECEIPT"
SIGNATURE_ENV = "HDVIA_QA_GOVERNANCE_SIGNATURE"


def _fields(row, names):
    if not isinstance(row, dict) or set(row) != set(names.split()):
        raise ValueError


def _unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError
    return row


def _matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _id(value):
    return _matches(value, r"[1-9][0-9]{0,19}")


def _public_key(pem):
    if not isinstance(pem, str) or len(pem) > 256:
        raise ValueError
    lines = pem.strip().splitlines()
    if lines[:1] != ["-----BEGIN PUBLIC KEY-----"] or lines[-1:] != ["-----END PUBLIC KEY-----"]:
        raise ValueError
    der = base64.b64decode("".join(lines[1:-1]), validate=True)
    if len(der) != 44 or not der.startswith(ED25519_SPKI):
        raise ValueError
    return der


def policy_digest(policy):
    raw = json.dumps(policy, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class Authorization:
    mode: str
    policy_digest: str
    approval_digest: str
    actor_id: str
    approver_id: str
    worker_role: str
    monitor_key_digest: str
    target_sha: str
    run_id: str
    run_attempt: str
    issued_at: int
    expires_at: int
    checkpoint_fingerprint: str | None = None

    def checkpoint_key(self, stage):
        return f"qa:governance:run:{self.run_id}:{self.run_attempt}:{stage}"

    def owner_technical_receipt(self):
        if self.checkpoint_fingerprint is None:
            return {}
        return {
            "governance_status": OWNER_TECHNICAL_STATUS,
            "governance_standard_revision": OWNER_STANDARD_REVISION,
            "governance_approval_digest": self.approval_digest,
            "checkpoint_fingerprint": self.checkpoint_fingerprint,
            "independent_human_acceptance_verified": False,
            "release_authorized": False,
        }

    def audit_record(self):
        return {
            "schema": SCHEMA,
            "mode": self.mode,
            "policy_digest": self.policy_digest,
            "approval_digest": self.approval_digest,
            "actor_id": self.actor_id,
            "approver_id": self.approver_id,
            "worker_role": self.worker_role,
            "monitor_key_digest": self.monitor_key_digest,
            "target_sha": self.target_sha,
            "run_id": self.run_id,
            "run_attempt": self.run_attempt,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "distinct_approval_actors": self.actor_id != self.approver_id,
            "independent_human_acceptance_verified": False,
            **self.owner_technical_receipt(),
        }


def _grants(policy, monitor_key):
    owner = policy["owner"]
    _fields(owner, "actor_id public_key")
    if not _id(owner["actor_id"]):
        raise ValueError
    owner_key = _public_key(owner["public_key"])
    if owner_key == monitor_key:
        raise ValueError
    seen_ids = {owner["actor_id"]}
    seen_keys = {monitor_key, owner_key}
    grants = policy["grants"]
    if not isinstance(grants, list) or len(grants) > 32:
        raise ValueError
    for grant in grants:
        _fields(grant, "actor_id kind role expires_at public_key")
        identity = grant["actor_id"]
        if (not _id(identity) or identity in seen_ids
                or grant["kind"] not in ("INTERNAL", "EXTERNAL")
                or grant["role"] not in ("OPERATOR", "APPROVER")
                or type(grant["expires_at"]) is not int or grant["expires_at"] <= 0):
            raise ValueError
        seen_ids.add(identity)
        if grant["role"] == "APPROVER":
            key = _public_key(grant["public_key"])
            if key in seen_keys:
                raise ValueError
            seen_keys.add(key)
        elif grant["public_key"] is not None:
            raise ValueError
    return {grant["actor_id"]: grant for grant in grants}


def _permitted(grants, actor_id, role, now):
    grant = grants.get(actor_id)
    return grant if grant and grant["role"] == role and now < grant["expires_at"] else None


def require_authorization(env, sha, *, now=None):
    """Bind the protected policy and approval to the actual GitHub runner identity."""
    now = int(time.time()) if now is None else now
    try:
        raw_policy = env.get(POLICY_ENV, "")
        raw = env.get(RECEIPT_ENV, "")
        if not (0 < len(raw_policy) <= 16000 and 0 < len(raw) <= 2048):
            raise ValueError
        policy = json.loads(raw_policy, object_pairs_hook=_unique_fields)
        row = json.loads(raw, object_pairs_hook=_unique_fields)
        _fields(policy, "schema revision mode owner grants worker_role monitor_key_digest")
        receipt_fields = "schema policy_digest target_sha run_id run_attempt actor_id approver_id issued_at action"
        owner_technical = isinstance(row, dict) and row.get("schema") == OWNER_RECEIPT_SCHEMA
        _fields(row, receipt_fields + (" standard_revision checkpoint_fingerprint" if owner_technical else ""))
        if owner_technical:
            if (policy["mode"] != "SINGLE_OWNER" or row["action"] != "RUN_OWNER_TECHNICAL_QA"
                    or row["standard_revision"] != OWNER_STANDARD_REVISION
                    or not _matches(row["checkpoint_fingerprint"], r"[0-9a-f]{64}")):
                raise ValueError
        elif row["schema"] != RECEIPT_SCHEMA or row["action"] != "RUN_QA":
            raise ValueError
        monitor_key = _public_key(env.get("HDVIA_QA_MONITOR_PUBLIC_KEY"))
        digest = policy_digest(policy)
        if (policy["schema"] != SCHEMA or type(policy["revision"]) is not int or policy["revision"] < 1
                or policy["mode"] not in ("SINGLE_OWNER", "MULTI_OPERATOR")
                or not _matches(policy["worker_role"], r"[A-Za-z_][A-Za-z0-9_.@-]{0,62}")
                or policy["monitor_key_digest"] != sha256(monitor_key).hexdigest()
                or row["policy_digest"] != digest or not _matches(sha, r"[0-9a-f]{40}")
                or row["target_sha"] != sha or not _id(row["approver_id"])
                or type(row["issued_at"]) is not int or not 0 <= now - row["issued_at"] <= APPROVAL_SECONDS
                or not env.get("GITHUB_ACTOR") or env.get("GITHUB_TRIGGERING_ACTOR") != env.get("GITHUB_ACTOR")
                or any(not _id(row[field]) or row[field] != env.get(variable)
                       for field, variable in (("run_id", "GITHUB_RUN_ID"), ("run_attempt", "GITHUB_RUN_ATTEMPT"),
                                               ("actor_id", "GITHUB_ACTOR_ID")))):
            raise ValueError
        grants = _grants(policy, monitor_key)
        owner = policy["owner"]
        actor, approver = row["actor_id"], row["approver_id"]
        operator = _permitted(grants, actor, "OPERATOR", now)
        if actor != owner["actor_id"] and not operator:
            raise ValueError
        if policy["mode"] == "SINGLE_OWNER" and approver != owner["actor_id"]:
            raise ValueError
        if policy["mode"] == "MULTI_OPERATOR" and approver == actor:
            raise ValueError
        signer = owner if approver == owner["actor_id"] else _permitted(grants, approver, "APPROVER", now)
        if not signer or not verify_receipt(raw, env.get(SIGNATURE_ENV, ""), signer["public_key"]):
            raise ValueError
        deadline = min([
            row["issued_at"] + APPROVAL_SECONDS + 1,
            *(grant["expires_at"] for grant in (operator, signer) if "expires_at" in (grant or {})),
        ])
        return Authorization(policy["mode"], digest, sha256(raw.encode()).hexdigest(), actor, approver,
                             policy["worker_role"], policy["monitor_key_digest"], sha, row["run_id"],
                             row["run_attempt"], row["issued_at"], deadline, row.get("checkpoint_fingerprint"))
    except (TypeError, ValueError, OSError, binascii.Error, subprocess.TimeoutExpired, RecursionError):
        raise RuntimeError("Protected QA governance approval unavailable") from None


def require_runtime_authorization(env, sha, *, now=None):
    approval = require_authorization(env, sha, now=now)
    if approval.mode == "SINGLE_OWNER":
        if approval.checkpoint_fingerprint is None:
            raise RuntimeError("Protected QA owner technical approval required")
        from qa.preview_unified_cycle import require_scope
        require_scope(env, sha)
    return approval


def require_checkpoint_scope(store, authorization):
    """Match the signed fingerprint to the canonical, immutable Issue #64 carryover."""
    if authorization.checkpoint_fingerprint is None:
        return
    from qa.checkpoint_transition import HANDOFF_KEY, matches_carryover

    handoff = store.current(HANDOFF_KEY, at_revision=2)
    if not matches_carryover(store, handoff, authorization.target_sha,
                             expected_inventory=authorization.checkpoint_fingerprint):
        raise RuntimeError("Protected QA owner checkpoint fingerprint mismatch")


def claim_execution(store, authorization, *, stage):
    """Consume a signed scope before work, including on lost acknowledgement."""
    if stage not in ("collector", "reviewer"):
        raise ValueError("Unknown governed QA stage")
    status = store.append(authorization.checkpoint_key(stage),
                          {**authorization.audit_record(), "stage": stage}, expected_revision=0)
    if status != "COMMITTED":
        raise RuntimeError("Protected QA governance approval already consumed")
