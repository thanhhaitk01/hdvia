"""Admin diagnostics for the weather coordinator. No DB, network or activation."""
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
TICK_PATH = "/api/internal/automation/tick"
TICK_READS = {"SELECT (slot)", "SELECT (status)", "SELECT (weather_count)", "SELECT (weather_failed)"}
RECEIPT_STATES = (
    "RECEIPT_PRESENT", "NO_TICK_RECEIPT", "HOLD_PERSISTENT_POSTGRES",
    "HOLD_TICK_MIGRATION", "HOLD_RECEIPT_UNAVAILABLE", "HOLD_INVALID_TICK_RECEIPT",
    "HOLD_STALE_TICK_RECEIPT", "HOLD_TICK_RECONCILIATION",
)


def _manifest(name):
    try:
        data = json.loads((ROOT / name).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _schedule_state():
    manifest = _manifest("vercel.json")
    if manifest is None:
        return "HOLD_SCHEDULE_MANIFEST_UNAVAILABLE"
    jobs = manifest.get("crons", [])
    if not isinstance(jobs, list) or any(
        not isinstance(job, dict) or not isinstance(job.get("path"), str)
        or not isinstance(job.get("schedule"), str) for job in jobs
    ):
        return "HOLD_SCHEDULE_MANIFEST_INVALID"
    schedules = [job["schedule"] for job in jobs if job["path"] == TICK_PATH]
    if not schedules:
        return "NO_SCHEDULE_IN_MANIFEST"
    # A declaration does not attest registration on the serving deployment.
    return "SCHEDULE_DECLARED_ONLY" if schedules == ["*/5 * * * *"] else "HOLD_SCHEDULE_MISMATCH"


def _writer_state():
    acl = _manifest("migrations/007_web_runtime_acl.json")
    if acl is None:
        return "HOLD_WEB_RUNTIME_ACL_UNAVAILABLE"
    tables = acl.get("tables")
    rights = tables.get("hdvia_native_automation_tick") if isinstance(tables, dict) else None
    # The web role must stay a reader. Broader grants are contract drift,
    # never evidence that a separate coordinator can write tick receipts.
    if (acl.get("role") != "hdvia_runtime" or not isinstance(rights, list)
            or len(rights) != len(TICK_READS) or not all(isinstance(r, str) for r in rights)
            or set(rights) != TICK_READS):
        return "HOLD_WEB_RUNTIME_ACL_DRIFT"
    return "HOLD_COORDINATOR_WRITER_REQUIRED"


def native_preflight(*, owner, enabled, receipt_state):
    """Describe packaged configuration separately from the validated observation."""
    schedule, writer = _schedule_state(), _writer_state()
    if receipt_state not in RECEIPT_STATES:
        receipt_state = "HOLD_INVALID_TICK_RECEIPT"
    # The legacy scheduler delegates on ownership alone, including while paused.
    # A recent receipt closes only this observation gap, never the writer hold.
    delegated = owner is True
    gap = delegated and (enabled is not True or receipt_state != "RECEIPT_PRESENT")
    holds = ["HOLD_LEGACY_DELEGATION_GAP"] if gap else []
    holds.append(writer)
    if schedule != "SCHEDULE_DECLARED_ONLY":
        holds.append(schedule)
    if enabled is not True:
        holds.append("HOLD_NATIVE_DISABLED")
    if receipt_state != "RECEIPT_PRESENT":
        holds.append(receipt_state)
    return {
        "state": holds[0], "holds": holds, "schedule_state": schedule,
        "writer_state": writer, "receipt_state": receipt_state,
        "legacy_delegated": delegated, "handoff_gap": gap,
        "independent_monitor_verified": False, "execution_authorized": False,
        "release_authorized": False,
    }
