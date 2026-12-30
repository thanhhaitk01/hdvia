"""Exact-revision, no-provider STOP/QA boundary regression.

Local or future CI lane only. This neither runs the protected preview worker
nor accepts the phase. It needs installed pytest, pytest-socket, pytest-timeout.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import site
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from qa.phase1_regression import STOPPED_FLAGS, matches, stopped_environment

ROOT = Path(__file__).resolve().parents[1]
TESTS = (
    "tests/test_qa_live_stop_boundary.py",
    "tests/test_workflow_inventory.py",
    "tests/test_workflow_resilience.py",
    "tests/test_preview_governance.py",
    "tests/test_preview_unified_scope.py",
    "qa_candidate_tests/test_checkpoint_transition.py",
    "qa_candidate_tests/test_unified_cycle_pair.py",
    "tests/test_hdvia_process_registry.py",
    "tests/test_brain_connection_contracts.py",
    "tests/test_hdvia_checkpoint_recovery.py",
    "tests/test_hdvia_evolution_control.py",
    "tests/test_foundation_ci_scope.py",
    "tests/test_foundation_runtime_hardening.py",
    "tests/test_foundation_handoff.py",
    "tests/test_hdvia_automation_control.py",
    "tests/test_research_task_admission.py",
    "tests/test_vercel_automation_tick.py",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def run(expected_sha, output):
    env = stopped_environment(os.environ, ("PATH",))
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
        raise ValueError("Full expected SHA required")
    head, tree = git("rev-parse", "HEAD", "HEAD^{tree}").decode().splitlines()
    if head != expected_sha or git("status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError("Exact clean checkout required")
    out = output.resolve()
    if out.is_relative_to(ROOT):
        raise ValueError("Report must remain outside checkout")
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="hdvia-stop-ci-") as temporary:
        base = Path(temporary)
        source = base / "source"
        source.mkdir()
        archive = base / "source.tar"
        with archive.open("wb") as f:
            subprocess.run(["git", "archive", "--format=tar", head], cwd=ROOT,
                           stdout=f, check=True)
        with tarfile.open(archive) as tar:
            if any(not (member.isfile() or member.isdir()) for member in tar.getmembers()):
                raise RuntimeError("Unexpected non-file archive entry")
            tar.extractall(source, filter="data")
        env.update({"LANG": "C.UTF-8",
               "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
               "HDVIA_TASK_CHECKPOINT_BACKEND": "file",
               "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "file",
               "HDVIA_AI_AUTO_ENRICH": "0", "HDVIA_AUTO_ENTITY_RESOLVE": "0",
               "HDVIA_AUTO_KNOWLEDGE_ENRICH": "0", "HDVIA_LIVE_GEOCODING": "false",
               "HDVIA_LIVE_WEATHER": "false", "HDVIA_JOURNEY_LIVE_FUSION": "false"})
        for key, name in (("HOME", "home"), ("TMPDIR", "tmp"), ("HDVIA_RUNTIME_ROOT", "runtime")):
            path = base / name
            path.mkdir()
            env[key] = str(path)
        # The executor can have preinstalled user-site packages. Do not inherit
        # PYTHONPATH or credentials from the calling environment.
        user_site = Path(site.getusersitepackages())
        if user_site.is_dir():
            env["PYTHONPATH"] = str(user_site)
        xml = out / "regression.xml"
        command = [sys.executable, "-m", "pytest", "-q", "-p", "pytest_socket",
                   "-p", "pytest_timeout", "--disable-socket", "--timeout=30"]
        # Collect exact node inventory separately; an incomplete collection is a failure.
        listing = subprocess.check_output(command + ["--collect-only", *TESTS],
                                          cwd=source, env=env, text=True)
        nodes = [line for line in listing.splitlines() if ".py::" in line]
        if not nodes or len(set(nodes)) != len(nodes):
            raise RuntimeError("Invalid test collection")
        (out / "collected.txt").write_text("\n".join(nodes)+"\n")
        with (out / "regression.log").open("w") as log:
            result = subprocess.run(command + ["--junitxml="+str(xml), *TESTS], cwd=source,
                                    env=env, stdout=log, stderr=subprocess.STDOUT)
        cases = list(ET.parse(xml).iter("testcase")) if xml.exists() else []
        failures = {k: sum(case.find(k) is not None for case in cases)
                    for k in ("failure", "error", "skipped")}
        passed = result.returncode == 0 and matches(nodes, cases) and not any(failures.values())
        report = {"target_sha": head, "tree": tree, "collected": len(nodes),
                  "reported": len(cases), **failures, "targeted_regression_passed": passed,
                  "junit_sha256": hashlib.sha256(xml.read_bytes()).hexdigest() if xml.exists() else None,
                  "socket_policy": "PYTEST_SOCKET_DISABLED", "real_worker_verified": False,
                  "child_environment_policy": STOPPED_FLAGS,
                  "formal_acceptance": "NOT_VERIFIED", "release_authorized": False}
        (out / "receipt.json").write_text(json.dumps(report, indent=2)+"\n")
        print(json.dumps(report))
        return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.exit(run(args.expected_sha, args.output))
