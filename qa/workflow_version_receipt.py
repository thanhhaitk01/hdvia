"""Bind CI evidence to an exact Git checkout without claiming release acceptance."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")

def receipt(event_name,event_sha,checkout_sha,event,*,mode="event",target_sha=None):
    if not all(isinstance(s,str) and SHA.fullmatch(s) for s in (event_sha,checkout_sha)):
        raise ValueError("Invalid event or checkout SHA")
    if mode not in {"event","selfqa","pr-head"}:
        raise ValueError("Unknown workflow checkout policy")
    pr=event.get("pull_request") if event_name=="pull_request" else None
    head=base=None
    if event_name=="pull_request":
        if not isinstance(pr,dict):
            raise ValueError("Missing pull request event")
        head=pr.get("head",{}).get("sha")
        base=pr.get("base",{}).get("sha")
        if not all(isinstance(s,str) and SHA.fullmatch(s) for s in (head,base)):
            raise ValueError("Missing exact pull request identity")
    if mode=="pr-head" and not pr:
        raise ValueError("PR-head receipt requires a pull request event")
    expected=head if mode=="pr-head" or (mode=="selfqa" and pr and pr.get("number")==62) else event_sha
    if mode=="selfqa" and target_sha!=expected:
        raise ValueError("Self-QA target mismatch")
    if checkout_sha!=expected:
        raise ValueError("Checkout differs from declared QA target")
    scope=("PR_HEAD_EXACT" if pr and checkout_sha==head else
           "PR_MERGE_INTEGRATION" if pr else
           "MERGE_QUEUE_INTEGRATION" if event_name=="merge_group" else "EVENT_COMMIT")
    return {"version":1,"event":event_name,"event_sha":event_sha,
            "pr_number":pr.get("number") if pr else None,
            "checkout_sha":checkout_sha,"pr_head_sha":head,"pr_base_sha":base,
            "scope":scope,"release_authorized":False,"production_write":False}

def checkout_proof(row, tree, parents):
    """Validate the raw checked-out commit even in a shallow CI checkout."""
    if not SHA.fullmatch(tree) or any(not SHA.fullmatch(parent) for parent in parents):
        raise ValueError("Invalid checkout tree or parents")
    if (row["scope"] == "PR_MERGE_INTEGRATION"
            and parents != [row["pr_base_sha"], row["pr_head_sha"]]):
        raise ValueError("Checkout is not the declared base/head merge")
    return {"tree_sha": tree, "parent_shas": parents}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=("event","selfqa","pr-head"),default="event")
    p.add_argument("--output",required=True)
    args=p.parse_args()
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf8"))
    result=receipt(os.environ["GITHUB_EVENT_NAME"],os.environ["GITHUB_SHA"],
                   subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                   event,mode=args.mode,target_sha=os.getenv("SELFQA_TARGET_SHA"))
    raw_commit = subprocess.check_output(["git", "cat-file", "commit", result["checkout_sha"]], text=True)
    headers = raw_commit.split("\n\n", 1)[0].splitlines()
    tree = next(line[5:] for line in headers if line.startswith("tree "))
    parents = [line[7:] for line in headers if line.startswith("parent ")]
    result.update(checkout_proof(result, tree, parents))
    result.update(workflow_ref=os.environ.get("GITHUB_WORKFLOW_REF"),
                  workflow_sha=os.environ.get("GITHUB_WORKFLOW_SHA"))
    result.update(workflow=os.environ.get("GITHUB_WORKFLOW"),job=os.environ.get("GITHUB_JOB"),
                  run_id=os.environ.get("GITHUB_RUN_ID"),run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"))
    output=Path(args.output)
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf8")
    print("HDVIA_WORKFLOW_VERSION "+json.dumps(result,sort_keys=True))

if __name__=="__main__":
    main()
