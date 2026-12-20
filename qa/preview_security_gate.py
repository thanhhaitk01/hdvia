"""Fail-closed adapter for the independent QA monitor's protected receipt."""
import base64
import binascii
import json
import re
import time
from contextlib import contextmanager
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from qa.incident_recovery_policy import security_latch


def unique_json_fields(pairs):
    """Signed QA policy and receipts must have one interpretation."""
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate signed JSON field")
    return row


def verify_receipt(raw, signature, public_key):
    """Verify an Ed25519 signature with the public key pinned in protected QA."""
    if not 0 < len(public_key) <= 256 or len(signature) != 88:
        return False
    signed = base64.b64decode(signature, validate=True)
    if len(signed) != 64:
        return False
    with TemporaryDirectory(prefix="hdvia-monitor-") as directory:
        root = Path(directory)
        for name, value in (("receipt", raw.encode()), ("signature", signed),
                            ("public.pem", public_key.encode())):
            (root / name).write_bytes(value)
        result = subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", "public.pem",
             "-rawin", "-in", "receipt", "-sigfile", "signature"],
            cwd=root, capture_output=True, timeout=2, check=False,
        )
    return result.returncode == 0


def require_clearance(env, sha, *, now=None):
    """Evaluate a short-lived, exact-run receipt pinned outside the worker."""
    now = int(time.time()) if now is None else now
    raw = env.get("HDVIA_QA_MONITOR_RECEIPT", "")
    signature = env.get("HDVIA_QA_MONITOR_SIGNATURE", "")
    public_key = env.get("HDVIA_QA_MONITOR_PUBLIC_KEY", "")
    try:
        if not (0 < len(raw) <= 16000 and verify_receipt(raw, signature, public_key)):
            raise ValueError
        row = json.loads(raw, object_pairs_hook=unique_json_fields)
        if (not isinstance(row, dict)
                or set(row) != {"target_sha", "run_id", "run_attempt", "issued_at",
                                "stopped", "signals", "security_state"}
                or row["target_sha"] != sha
                or any(not isinstance(row[k], str) or not re.fullmatch(r"[1-9][0-9]*", row[k])
                       or env.get(v) != row[k] for k, v in
                       (("run_id", "GITHUB_RUN_ID"), ("run_attempt", "GITHUB_RUN_ATTEMPT")))
                or type(row["issued_at"]) is not int or not 0 <= now - row["issued_at"] <= 300
                or row["stopped"] is not False):
            raise ValueError
        report = security_latch(row["signals"], row["security_state"], now=now, stopped=False)
        if report["hold_automation"] or report["incident_report"]["incidents"]:
            raise RuntimeError("Independent QA monitor reports an active hold")
    except (TypeError, ValueError, OSError, binascii.Error, subprocess.TimeoutExpired, RecursionError):
        raise RuntimeError("Independent QA monitor receipt unavailable") from None


@contextmanager
def monitored_research(env, sha, *, deadline=None):
    """Recheck and latch monitor holds at existing research boundaries."""
    from research_task_admission import research_stop_guard
    held = False

    def stopped():
        nonlocal held
        if not held:
            try:
                if deadline is not None and time.time() >= deadline:
                    raise RuntimeError("QA approval expired")
                require_clearance(env, sha)
            except RuntimeError:
                held = True
        return held

    with research_stop_guard(stopped):
        yield
