"""Run the complete CI inventory in separate environments. Skips block acceptance."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

from qa.ci_fixture_replay import export_source
from qa.phase1_regression import B2_LANE, B2_TIMEOUT_SECONDS, ROOT, history, inventory, matches, partition


def run(temp, *, junit=None):
    if os.environ.get("HDVIA_AUTOMATION_STOP") != "1" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Requires isolated CI")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    subprocess.run(["git", "diff", "--quiet", head, "--"], cwd=ROOT, check=True)
    index = subprocess.check_output(["git", "write-tree"], cwd=ROOT, text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", f"{head}^{{tree}}"], cwd=ROOT, text=True).strip()
    if index != tree:
        raise ValueError("CI inventory must use the committed tree")
    print("CI_CHECKOUT", head, flush=True)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL") if k in os.environ}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", HDVIA_TASK_CHECKPOINT_BACKEND="file",
               HDVIA_KNOWLEDGE_LEDGER_BACKEND="file", HDVIA_AI_AUTO_ENRICH="0",
               HDVIA_AUTO_ENTITY_RESOLVE="0", HDVIA_AUTO_KNOWLEDGE_ENRICH="0",
               HDVIA_LIVE_GEOCODING="false", HDVIA_LIVE_WEATHER="false",
               HDVIA_JOURNEY_LIVE_FUSION="false", RAGAS_DO_NOT_TRACK="true")
    src = temp / "source"
    src.mkdir()
    export_source(src)
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "pytest_socket"]
    listing = subprocess.check_output(cmd + ["-p", "pytest_timeout", "--collect-only", "--disable-socket"],
                                      env=env, cwd=src, text=True)
    nodes = [line for line in listing.splitlines() if ".py::" in line]
    if not any(line.startswith(f"{len(nodes)} tests collected") for line in listing.splitlines()):
        raise ValueError("Incomplete inventory")
    groups = partition(nodes, inventory("cases"), 1)
    combined = ET.Element("testsuites")
    passed = True
    for key, selected in groups.items():
        if not selected:
            raise ValueError("Empty group " + key)
        variables = env.copy()
        options = ["--tb=short", "-rs", "-o", "junit_family=xunit1"]
        if key != B2_LANE:
            options += ["-p", "pytest_timeout", "--timeout=45"]
        if key in ("postgres", B2_LANE):
            work = ROOT
            variables.update(HDVIA_QA_REQUIRE_POSTGRES="1", HDVIA_QA_POSTGRES_HOST="127.0.0.1",
                             HDVIA_QA_POSTGRES_PORT=os.environ["HDVIA_QA_POSTGRES_PORT"],
                             HDVIA_QA_POSTGRES_USER="hdvia_test",
                             HDVIA_QA_POSTGRES_PASSWORD=os.environ["HDVIA_QA_POSTGRES_PASSWORD"])
            if key == B2_LANE:
                variables.update(HDVIA_AUTOMATION_STOP="1", HDVIA_PRODUCTION_LEDGER_READ="0",
                                 HDVIA_B2_REQUIRE_RESTORE="1", PG_CONTAINER=os.environ["PG_CONTAINER"],
                                 HDVIA_B2_PG_DUMP=os.environ["HDVIA_B2_PG_DUMP"],
                                 HDVIA_B2_PG_RESTORE=os.environ["HDVIA_B2_PG_RESTORE"])
        else:
            work = temp / key
            shutil.copytree(src, work, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        if key == "history":
            history(work)
            variables.update(HDVIA_SMART_KNOWLEDGE="0", HDVIA_JOURNEY_DEEP_RESEARCH="0")
            options += ["--disable-socket", "-p", "qa_media_fixture"]
        else:
            options += ["--allow-hosts=127.0.0.1,localhost,::1"]
        ids = temp / (key + ".txt")
        ids.write_text("\n".join(selected) + "\n")
        xml = temp / (key + ".xml")
        rc = subprocess.call(cmd + options + ["--junitxml=" + str(xml), "@" + str(ids)],
                             cwd=work, env=variables, timeout=B2_TIMEOUT_SECONDS if key == B2_LANE else None)
        suites = ET.parse(xml).getroot()
        cases = list(suites.iter("testcase"))
        ok = not rc and matches(selected, cases) and not any(
            tag.tag in {"skipped", "failure", "error"} for case in cases for tag in case)
        print("CI_GROUP", key, len(selected), len(cases), ok, flush=True)
        passed = passed and ok
        combined.extend(suites)
    ET.ElementTree(combined).write(junit or ROOT / "full-regression.xml", encoding="utf-8")
    unchanged = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() == head
                 and subprocess.call(["git", "diff", "--quiet", head, "--"], cwd=ROOT) == 0
                 and subprocess.check_output(["git", "write-tree"], cwd=ROOT, text=True).strip() == tree)
    return unchanged and passed and matches(nodes, list(combined.iter("testcase")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hdvia-full-regression-") as folder:
        sys.exit(0 if run(Path(folder), junit=args.junit) else 1)
