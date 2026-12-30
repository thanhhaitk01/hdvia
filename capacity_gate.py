"""Consume only a recent exact-main capacity artifact using existing Actions token."""
import json
import os
import subprocess
from capacity_control import BASE, valid_capacity_plan
from campaign_rollover_worker import CAPACITY_NAME, CAPACITY_PATH, artifacts, trusted_artifact, read_archive

def load(sha, run_id):
    previous = artifacts(CAPACITY_NAME)
    if not previous:
        return None
    a = previous[0]
    r = trusted_artifact(a, run_id, name=CAPACITY_NAME)
    if r["head_sha"] != sha or not a.get("digest"):
        return None
    plan = json.loads(read_archive(a, CAPACITY_PATH.name))
    return plan if valid_capacity_plan(plan, sha, r["id"]) else None

def main():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    try:
        plan = load(sha, int(os.environ["GITHUB_RUN_ID"]))
    except Exception:
        plan = None
    # Preserve established safe caps when no proof exists, never accelerate.
    caps = plan["caps"] if plan else BASE
    status = plan["pressure"] if plan else "BASELINE_UNCONFIRMED"
    print(json.dumps({"status": status, "sha": sha, "caps": caps}))
    if status == "HOLD":
        raise SystemExit("Capacity pressure: defer background work without retry")
    with open(os.environ["GITHUB_OUTPUT"],"a") as out:
        for key,value in caps.items():
            out.write(f"{key}={value}\n")

if __name__ == "__main__":
    main()
