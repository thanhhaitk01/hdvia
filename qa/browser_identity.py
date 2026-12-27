"""Bind a browser run to one checkout and two independent /__version observations."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from qa.workflow_version_receipt import SHA


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Ambiguous identity")
    return dict(pairs)


def check(raw, proof, checkout, tree, version, event_sha, scope):
    """Only return public, verified fields. Never log an untrusted HTTP body."""
    if len(raw) > 4096:
        raise ValueError("Oversized version response")
    row = json.loads(raw, object_pairs_hook=_unique)
    if (not SHA.fullmatch(checkout) or not SHA.fullmatch(tree) or checkout != event_sha
            or not isinstance(proof, dict) or proof.get("checkout_sha") != checkout
            or proof.get("tree_sha") != tree or proof.get("event_sha") != event_sha
            or proof.get("release_authorized") is not False
            or proof.get("production_write") is not False
            or not version or not isinstance(row, dict) or row.get("service") != "HDVIA"
            or row.get("version") != "HDVIA " + version or row.get("commit") != checkout
            or scope not in ("isolated", "online")):
        raise ValueError("Browser runtime differs from the tested checkout")
    return dict(scope=scope, checkout_sha=checkout, tree_sha=tree, version=version,
                run_id=proof["run_id"], run_attempt=proof["run_attempt"], job=proof["job"],
                release_authorized=False, production_write=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("isolated", "online"))
    parser.add_argument("phase", choices=("before", "after"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        sha, tree = subprocess.check_output(["git", "rev-parse", "HEAD", "HEAD^{tree}"],
                                            text=True, timeout=10).splitlines()
        version = Path("VERSION").read_text(encoding="utf-8").strip()
        proof = json.loads((args.directory / "workflow-version.json").read_bytes(), object_pairs_hook=_unique)
        record = check(sys.stdin.buffer.read(4097), proof, sha, tree, version,
                       os.environ["GITHUB_SHA"], args.scope)
        if not all(record[field] and record[field] == os.environ[variable] for field, variable in (
                ("run_id", "GITHUB_RUN_ID"), ("run_attempt", "GITHUB_RUN_ATTEMPT"), ("job", "GITHUB_JOB"))):
            raise ValueError("Stale workflow evidence")
        if args.phase == "after":
            start = json.loads((args.directory / "before.json").read_bytes(), object_pairs_hook=_unique)
            if start != record:
                raise ValueError("Browser deployment changed")
        with (args.directory / (args.phase + ".json")).open("x", encoding="utf-8") as out:
            json.dump(record, out, sort_keys=True)
    except (OSError, TypeError, KeyError, ValueError, RecursionError, subprocess.SubprocessError):
        parser.exit(1, "Unable to verify browser run identity.\n")
    print("HDVIA_BROWSER_IDENTITY", args.phase, args.scope, sha, tree)


if __name__ == "__main__":
    main()
