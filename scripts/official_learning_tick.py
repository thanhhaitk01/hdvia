"""Hourly official-source rotation inside the sole acquisition workflow.

No independent writer, no extra permission, and no additional hourly discovery
budget. A checkpoint is committed with the owner's acquisition state.
"""
import json
import os
import re
import tempfile
from datetime import datetime,timedelta,timezone
from pathlib import Path
import subprocess
import sys

STATE=Path("data/acquisition/official_learning_tick.json")

def due(previous,now):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Timezone required")
    if previous is None:
        return True
    if not isinstance(previous,str):
        raise ValueError("Invalid checkpoint")
    last=datetime.fromisoformat(previous)
    if last.tzinfo is None or last.utcoffset() is None or last>now:
        raise ValueError("Invalid checkpoint time")
    return now-last>=timedelta(hours=1)

def run(root,*,clock,runner):
    path=Path(root)/STATE
    if path.exists():
        if path.stat().st_size>4096:
            raise ValueError("Invalid tick checkpoint")
        state=json.loads(path.read_text(encoding="utf8"))
        if not isinstance(state,dict) or set(state)!={"last_completed_at"}:
            raise ValueError("Invalid tick checkpoint")
        last=state["last_completed_at"]
        if last is None:
            raise ValueError("Missing checkpoint time")
    else:
        last=None
    if not due(last,clock):
        return {"state":"NOT_DUE","executed":0}
    for module in ("official_source_discovery","official_heritage_catalogue"):
        runner(module)
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps({"last_completed_at":clock.isoformat()})+"\n",encoding="utf8")
    temp.replace(path)
    return {"state":"ROTATION_COMPLETE","executed":2}

REVIEW = STATE.with_name("official_learning_review.json")
TOPICS = ("topic:18/customs", "topic:20", "topic:25")
REGISTER = "official_heritage_catalogue"
DIRECTORY = "official_source_discovery"


def admitted(env):
    """Defense in depth. The protected workflow owns the actual database claim."""
    event = env.get("GITHUB_EVENT_NAME")
    mode = env.get("HDVIA_LEARNING_MODE")
    sha = env.get("GITHUB_SHA", "")
    return (
        env.get("GITHUB_ACTIONS") == "true"
        and env.get("GITHUB_WORKFLOW") == "HDVIA Continuous Knowledge & Media Learning 24/7"
        and env.get("GITHUB_JOB") == "continuous-learning"
        and env.get("GITHUB_REPOSITORY") == "thanhhaitk01/hdvia"
        and env.get("GITHUB_REF") == "refs/heads/main"
        and env.get("GITHUB_RUN_ATTEMPT") == "1"
        and env.get("HDVIA_AUTOMATION_STOP") == "0"
        and env.get("HDVIA_LEARNING_CANDIDATE_ONLY") == "1"
        and env.get("HDVIA_LEARNING_CLAIM_OUTCOME") == "success"
        and re.fullmatch("[0-9a-f]{40}", sha) is not None
        and env.get("HDVIA_LEARNING_BASE_SHA") == sha
        and not env.get("HDVIA_LEARNING_CANDIDATE_DATABASE_URL")
        and ((event == "schedule" and mode == "scheduled")
             or (event == "workflow_dispatch" and mode in ("manual", "scheduled")))
    )


def counters(module, output):
    """Allowlist worker counters only. Held or retained rows are never new reads."""
    if module not in (DIRECTORY, REGISTER) or len(output) > 8192:
        raise ValueError("Unexpected rotation report")
    prefix, sep, body = output.partition(b" ")
    if not sep or prefix != module.upper().encode():
        raise ValueError("Unexpected rotation worker")
    report = json.loads(body)
    idle = "NOT_DUE" if module == REGISTER else "NO_DUE_DIRECTORY"
    expected = {idle: (0,), "SOURCE_UNAVAILABLE_OR_HELD": (1, 2),
                "REFERENCE_REVIEW_REQUIRED": (2,)}
    status = report["state"]
    calls = report["external_calls"]
    if (type(calls) is not int or calls not in expected[status]
            or report.get("publication_authorized") is not False
            or any(type(report[k]) is not int or report[k] for k in ("verified", "published", "paid_calls"))):
        raise ValueError("Unsafe rotation result")
    result = {"state": status, "external_calls": calls}
    if status == "REFERENCE_REVIEW_REQUIRED":
        keys = (("row_count", "primary_metadata_checked", "skipped_rows",
                 "category_hold_rows", "duplicate_label_rows", "unmapped_rows")
                if module == REGISTER else ("new_reference_count",))
        for key in keys:
            if type(report[key]) is not int or not 0 <= report[key] <= 5500:
                raise ValueError("Invalid source counter")
            result[key] = report[key]
    return result


def review_index(root, report, *, started):
    """Build a bounded private routing index from the actual saved register.

    Preserve metadata digests only in the encrypted candidate patch. Never
    carry forward stale rows as new candidates on a failed or deferred read.
    """
    import official_heritage_catalogue as catalogue
    from official_authority_review import catalogue_depth_candidates

    if report["state"] != "REFERENCE_REVIEW_REQUIRED":
        return {}
    state = catalogue.load(root)
    checked = datetime.fromisoformat(state["checked_at"])
    if (state["status"] != report["state"] or not started <= checked <= datetime.now(timezone.utc)
            or state["checked_at"] != state["last_attempt_at"]
            or not re.fullmatch("[0-9a-f]{64}", state["source_sha256"])
            or not 0 < len(state["records"]) == report["row_count"] == report["primary_metadata_checked"]
            or any(state[k] != v for k, v in report.items() if k not in ("external_calls", "state"))):
        raise ValueError("Unbound register receipt")
    targets = []
    distinct = set()
    for entity in sorted(set(catalogue.CURRENT.values())):
        for topic in TOPICS:
            rows = catalogue_depth_candidates(state, entity, topic)
            if not rows:
                continue
            digests = set()
            for row in rows:
                if (row["claim_verified"] is not False or row["publication_authorized"] is not False
                        or row["source_snapshot_sha256"] != state["source_sha256"]
                        or not re.fullmatch("[0-9a-f]{64}", row["metadata_sha256"])):
                    raise ValueError("Invalid review candidate")
                digests.add(row["metadata_sha256"])
            distinct.update(digests)
            targets.append({"entity_id": entity, "topic_id": topic, "count": len(digests),
                            "metadata_sha256": sorted(digests)[:3]})
    summary = {"distinct_candidates": len(distinct), "review_targets": len(targets),
               "candidate_routes": sum(r["count"] for r in targets)}
    packet = dict(schema=1, source_snapshot_sha256=state["source_sha256"],
                  checked_at=checked.isoformat(), claim_verified=False,
                  publication_authorized=False, targets=targets, **summary)
    path = Path(root) / REVIEW
    data = json.dumps(packet, sort_keys=True, separators=(",", ":")) + "\n"
    if len(data) > 65536:
        raise ValueError("Oversize review index")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(data.encode())
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return summary


def rotate(root):
    if not admitted(os.environ):
        raise ValueError("Single claimed learning owner required")
    started = datetime.now(timezone.utc)
    receipts = {}

    def worker(module):
        if not admitted(os.environ) or module not in (DIRECTORY, REGISTER):
            raise ValueError("Invalid rotation owner")
        completed = subprocess.run([sys.executable, "-m", module], cwd=root, check=True,
                                   timeout=90, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        receipt = counters(module, completed.stdout)
        if module == REGISTER:
            receipt.update(review_index(root, receipt, started=started))
        receipts[module] = receipt

    tick = run(root, clock=started, runner=worker)
    return dict(tick, workers=receipts, verified=0, published=0, paid_calls=0,
                publication_authorized=False)


def main():
    try:
        summary = rotate(Path(__file__).resolve().parents[1])
    except Exception:
        # Neither subprocess tracebacks nor provider-controlled text belong in logs.
        print("::error::Official rotation admission, worker or receipt validation failed")
        return 1
    print(json.dumps(summary, sort_keys=True))
    if any(r["state"] == "SOURCE_UNAVAILABLE_OR_HELD" for r in summary["workers"].values()):
        print("::warning::Official source unavailable or held by policy. Review remains required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
