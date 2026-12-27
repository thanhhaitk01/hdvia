"""Run selected CI cases with the same clean and historical boundary as phase 1."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from qa.phase1_regression import (ARCHIVE, B2_PATH, PG, ROOT, history, inventory, matches,
                                  stopped_cases, stopped_environment)


EXTRA_FIXTURES = {
    "evidence-content": ("data/warehouse/research_evidence_candidates.jsonl",),
    "transport": (
        "data/warehouse/poi_name_candidates_v1.json",
        "data/staging/beta3/transport_source_leads_2026-12-09.json",
        "data/staging/beta3/transport_air_evidence_2026-12-10.json",
        "data/staging/beta3/transport_bus_evidence_2026-12-10.json",
        "data/staging/beta3/transport_rail_evidence_2026-12-10.json",
        "data/staging/beta3/transport_water_evidence_2026-12-10.json",
    ),
}


def offline_environment():
    env = stopped_environment(os.environ, ("PATH", "HOME", "LANG", "LC_ALL", "GITHUB_SHA"))
    env.update(HDVIA_TASK_CHECKPOINT_BACKEND="file", HDVIA_KNOWLEDGE_LEDGER_BACKEND="file",
               HDVIA_FREE_ADVISORY_ENABLED="0", HDVIA_AI_AUTO_ENRICH="0",
               HDVIA_AUTO_ENTITY_RESOLVE="0", HDVIA_AUTO_KNOWLEDGE_ENRICH="0",
               HDVIA_LIVE_GEOCODING="false", HDVIA_LIVE_WEATHER="false",
               HDVIA_JOURNEY_LIVE_FUSION="false", HDVIA_ENABLE_LIVE_ROUTING="false",
               RAGAS_DO_NOT_TRACK="true", HF_HUB_DISABLE_TELEMETRY="1",
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return env


def export_source(target):
    subprocess.run(["git", "checkout-index", "--all", "--prefix", str(target) + "/"],
                   cwd=ROOT, check=True)
    if any(path.is_symlink() for path in target.rglob("*")):
        raise ValueError("CI fixture replay does not accept source symlinks")


def run_tests(args, temp):
    from importlib.metadata import version

    import pytest
    from _pytest.unittest import TestCaseFunction

    class Selection:
        nodes = ()

        def pytest_collection_finish(self, session):
            self.nodes = tuple(item.nodeid for item in session.items
                               if not args.unittest or isinstance(item, TestCaseFunction))

    env = offline_environment()
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    selection = Selection()
    options = ["-qqq", "--collect-only"]
    if args.keyword:
        options.extend(("-k", args.keyword))
    result = pytest.main([*options, *args.selectors], plugins=[selection])
    if result or not selection.nodes or len(set(selection.nodes)) != len(selection.nodes):
        raise ValueError("CI selection is empty, duplicated or failed to collect")

    if args.hold_live_reader:
        selection.nodes = tuple(stopped_cases(selection.nodes))
    historical = set(inventory("cases"))
    offline_nodes = [node for node in selection.nodes if node not in historical]
    replay_nodes = [node for node in selection.nodes if node in historical]
    # PG may also have ordinary file/SQLite tests selected by a workflow's -k
    # filter. The historical lane must never contain a PG or migration case.
    if any(node.split("::", 1)[0] in {*PG, B2_PATH} for node in replay_nodes):
        raise ValueError("Historical fixture selection includes a PostgreSQL case")
    clean = temp / "clean"
    export_source(clean)
    replay = temp / "history"
    if replay_nodes:
        shutil.copytree(clean, replay)
        history(replay)
    combined = ET.Element("testsuites")
    for root, nodes in ((clean, offline_nodes), (replay, replay_nodes)):
        if not nodes:
            continue
        run_env = env.copy()
        flags = ["--disable-socket"] if args.offline else ["--allow-hosts=127.0.0.1,localhost,::1"]
        if root == replay:
            run_env.update(HDVIA_SMART_KNOWLEDGE="0", HDVIA_JOURNEY_DEEP_RESEARCH="0")
            flags = ["--disable-socket", "-p", "qa_media_fixture"]
        junit = temp / (root.name + ".xml")
        node_file = temp / (root.name + ".txt")
        node_file.write_text("\n".join(nodes) + "\n", encoding="utf-8")
        rc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "pytest_socket", "-p", "pytest_timeout",
             "--timeout=45", "-o", "junit_family=xunit1", f"--junitxml={junit}", *flags,
             "@" + str(node_file)],
            cwd=root, env=run_env,
        ).returncode
        suites = ET.parse(junit).getroot()
        cases = list(suites.iter("testcase"))
        if rc or not matches(nodes, cases) or any(
            child.tag in {"failure", "error", "skipped"} for case in cases for child in case
        ):
            shutil.copyfile(junit, args.junit)
            raise SystemExit(rc or "CI JUnit has failures, skips or a mismatched test inventory")
        combined.extend(suites)
    ET.ElementTree(combined).write(args.junit, encoding="utf-8", xml_declaration=True)
    print(f"CI case inventory: {len(selection.nodes)} ({len(replay_nodes)} historical)")


def run_history(args, temp):
    export_source(temp)
    history(temp)
    for name in EXTRA_FIXTURES.get(args.extra, ()):
        (temp / name).write_bytes(subprocess.check_output(
            ["git", "show", f"{ARCHIVE}:{name}"], cwd=ROOT,
        ))
    env = offline_environment()
    env.update(HDVIA_SMART_KNOWLEDGE="0", HDVIA_JOURNEY_DEEP_RESEARCH="0")
    subprocess.run(args.command, cwd=temp, env=env, check=True)
    if args.evidence:
        source = temp / args.evidence.name
        shutil.copytree(source, args.evidence, dirs_exist_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="operation", required=True)
    tests = subcommands.add_parser("tests")
    tests.add_argument("--junit", required=True, type=Path)
    tests.add_argument("--unittest", action="store_true")
    tests.add_argument("--offline", action="store_true")
    tests.add_argument("--hold-live-reader", action="store_true",
                       help="Require the exact STOP=0 live-reader ID and report it as HOLD")
    tests.add_argument("-k", dest="keyword")
    tests.add_argument("selectors", nargs="+")
    replay = subcommands.add_parser("history")
    replay.add_argument("--evidence", type=Path)
    replay.add_argument("--extra", choices=EXTRA_FIXTURES)
    replay.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="hdvia-ci-") as folder:
        temp = Path(folder)
        if args.operation == "tests":
            args.junit = args.junit.resolve()
            args.junit.parent.mkdir(parents=True, exist_ok=True)
            run_tests(args, temp)
        else:
            if args.command[:1] == ["--"]:
                args.command = args.command[1:]
            if not args.command:
                parser.error("history requires a command")
            if args.evidence:
                args.evidence = args.evidence.resolve()
            run_history(args, temp)


if __name__ == "__main__":
    main()
