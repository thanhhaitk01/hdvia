"""Run the full suite using separate clean, historical and disposable PG contexts."""
import argparse
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "fbb48feb77a8b6c884c0411d51c797c4d8f61030"
PG = {"tests/test_shared_evidence_postgres.py", "tests/test_knowledge_ledger_postgres.py", "tests/test_quick_incident_repository.py"}
OPERATIONAL_PG = {
    "tests/test_ai_spend_controls.py::test_postgres_reserves_a_shared_limit_and_keeps_uncertain_charges",
    "tests/test_learning_candidate_ledger.py::test_postgres_roles_restart_overlap_and_retention",
}
RESOURCE_INTENSIVE = {
    "tests/test_100k_tourism_questions.py::test_100m_tourism_questions_route_without_empty_intent",
    "tests/test_stress_1m.py::test_one_million_core_logic_iterations",
    "tests/test_stress_1m.py::test_one_thousand_full_deterministic_analyses",
}
B2_PATH = "tests/test_b2_runtime_postgres.py"
B2_LANE = "postgres-b2"
B2_TIMEOUT_SECONDS = 8 * 60  # Same budget as the PostgreSQL runtime B2 CI job.
QA_VERSIONS = {"pytest": "9.0.2", "pytest-socket": "0.7.0", "pytest-timeout": "2.4.0", "shapely": "2.1.2"}
STOPPED_FLAGS = {"HDVIA_AUTOMATION_STOP": "1", "HDVIA_PRODUCTION_LEDGER_READ": "0"}
LIVE_READER_CASE = ("tests/test_issue59_release_gates.py::"
                    "test_live_reader_can_cite_exact_coastal_community_without_borrowing_scope")


def require_stopped(env):
    if env.get("HDVIA_AUTOMATION_STOP") != "1" or env.get("HDVIA_PRODUCTION_LEDGER_READ", "0") != "0":
        raise ValueError("Offline QA requires STOP=1 and production ledger read=0")


def stopped_environment(parent, allowed_keys):
    require_stopped(parent)
    return {**{key: parent[key] for key in allowed_keys if key in parent}, **STOPPED_FLAGS}


def stopped_cases(nodes):
    """Separate one externally enabled test before execution. Never absorb skips."""
    require_stopped(os.environ)
    if len(nodes) < 2 or len(set(nodes)) != len(nodes) or nodes.count(LIVE_READER_CASE) != 1:
        raise ValueError("Expected exactly one live reader and a nonempty stopped inventory")
    print("CI_LIVE_READER_HOLD", LIVE_READER_CASE, "requires external STOP=0", flush=True)
    return [node for node in nodes if node != LIVE_READER_CASE]


def regression_outcome(ok, held):
    if not ok:
        return "FAIL", False
    if held:
        return "HOLD", False
    return "PASS", True


def inventory(name):
    return (ROOT / "qa" / ("phase1_historical_" + name + ".txt")).read_text().splitlines()


def partition(nodes, historical, workers):
    if not nodes or len(set(nodes)) != len(nodes):
        raise ValueError("Empty or duplicate pytest inventory")
    old = set(historical)
    if not old or len(old) != len(historical) or old.difference(nodes):
        raise ValueError("Stale or duplicate historical contract")
    groups = {"postgres": [], "history": []}
    files = {}
    for node in nodes:
        path = node.split("::")[0]
        if path in PG or path == B2_PATH or node in OPERATIONAL_PG:
            if node in old:
                raise ValueError("PG must never run with historical inputs")
            key = B2_LANE if path == B2_PATH else "postgres"
        elif node in old:
            key = "history"
        elif node in RESOURCE_INTENSIVE:
            key = "resource-intensive"
        else:
            key = files.setdefault(path, f"clean-{len(files) % workers}")
        groups.setdefault(key, []).append(node)
    return groups


def matches(selected, cases):
    def junit_id(node):
        path, name = node.split(".py::", 1)
        test, bracket, params = name.partition("[")
        return path.replace("/", ".") + "." + test.replace("::", ".") + bracket + params
    return Counter(map(junit_id, selected)) == Counter(
        c.get("classname", "") + "." + c.get("name", "") for c in cases)


def history(root):
    if root.resolve().is_relative_to(ROOT) or (root / ".git").exists():
        raise ValueError("Cannot replay in a checkout")
    # Only read the pinned blobs. Never run Python from the retired revision.
    def blob(name):
        return subprocess.check_output(["git", "show", ARCHIVE + ":" + name], cwd=ROOT)

    for name in inventory("inputs"):
        path = root / name
        if (not name.startswith("data/") or not path.resolve().is_relative_to(root / "data")
                or not name.endswith((".json", ".jsonl", ".jsonl.sha256"))):
            raise ValueError("Unexpected replay input")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob(name))
    tree = ast.parse(blob("media_defaults.py"))
    value, = [n.value for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == "REPRESENTATIVE_MEDIA" for t in n.targets)]
    media = ast.literal_eval(value)
    if not isinstance(media, dict) or not media:
        raise ValueError("Missing historical media metadata")
    (root / "qa_media.json").write_text(json.dumps(media))
    # The current resolver, quoting and pixel verification status remain intact.
    (root / "qa_media_fixture.py").write_text(
        'import json, pytest, media_defaults\n'
        '@pytest.fixture(autouse=True)\n'
        'def metadata(monkeypatch):\n'
        '    with open("qa_media.json") as f:\n'
        '        monkeypatch.setattr(media_defaults, "REPRESENTATIVE_MEDIA", json.load(f))\n'
    )


def postgres_environment(env):
    from psycopg import connect

    with connect(host=env["HDVIA_QA_POSTGRES_HOST"], port=env["HDVIA_QA_POSTGRES_PORT"],
                 user=env["HDVIA_QA_POSTGRES_USER"], password=env["HDVIA_QA_POSTGRES_PASSWORD"],
                 dbname="postgres", connect_timeout=3) as connection:
        server = connection.info.server_version // 10000
        encoding, = connection.execute("SHOW server_encoding").fetchone()
    if encoding != "UTF8":
        raise ValueError("Disposable PostgreSQL must use UTF8")
    clients = {}
    for client in ("pg_dump", "pg_restore"):
        binary = shutil.which(client, path=env.get("PATH"))
        if not binary:
            raise ValueError(f"B2 requires the PostgreSQL {server} {client} client on PATH")
        banner = subprocess.check_output([binary, "--version"], env=env, text=True).strip()
        if int(banner.split()[2].split(".")[0]) != server:
            raise ValueError(f"{client} must match PostgreSQL major version {server}")
        clients[client] = binary
    return server, clients


def run(output, workers):
    from qa.foundation_version_contract import inspect
    from qa.selfqa_review_batch_import import SEALED_FILES, read_sealed_inputs
    env = stopped_environment(os.environ, ("PATH", "HOME", "LANG", "LC_ALL"))
    versions = {name: version(name) for name in QA_VERSIONS}
    if versions != QA_VERSIONS:
        raise ValueError(f"Install the pinned QA dependencies before running regression: {QA_VERSIONS}")
    sealed = Path(os.environ["HDVIA_REVIEW_FIXTURES"]).resolve(strict=True)
    if sealed.is_relative_to(ROOT):
        raise ValueError("Keep sealed fixture files outside the checkout")
    artifacts = read_sealed_inputs(*(sealed / name for name, _, _ in SEALED_FILES))
    before = inspect(installed=True)
    output = output.resolve()
    if output.is_relative_to(ROOT):
        raise ValueError("Keep QA output outside the checkout")
    output.mkdir(mode=0o700, exist_ok=False, parents=True)
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", HDVIA_TASK_CHECKPOINT_BACKEND="file",
               HDVIA_KNOWLEDGE_LEDGER_BACKEND="file", HDVIA_AI_AUTO_ENRICH="0",
               HDVIA_AUTO_ENTITY_RESOLVE="0", HDVIA_AUTO_KNOWLEDGE_ENRICH="0",
               HDVIA_LIVE_GEOCODING="false", HDVIA_LIVE_WEATHER="false",
               HDVIA_JOURNEY_LIVE_FUSION="false")
    pg = {k: os.environ[k] for k in ("HDVIA_QA_POSTGRES_PORT", "HDVIA_QA_POSTGRES_PASSWORD")}
    pg.update(HDVIA_QA_REQUIRE_POSTGRES="1", HDVIA_QA_POSTGRES_HOST="127.0.0.1",
              HDVIA_QA_POSTGRES_USER="hdvia_test")
    pytest_socket = [sys.executable, "-m", "pytest", "-q", "-p", "pytest_socket"]
    command = pytest_socket + ["-p", "pytest_timeout"]
    with TemporaryDirectory(prefix="hdvia-qa-") as temp:
        src = Path(temp) / "source"
        fixture_snapshot = Path(temp) / "sealed"
        fixture_snapshot.mkdir(mode=0o700)
        for (name, _, _), raw in zip(SEALED_FILES, artifacts):
            artifact = fixture_snapshot / name
            artifact.write_bytes(raw)
            artifact.chmod(0o400)
        # Export only tracked files. No .env, ignored journals or Git credentials.
        tree = subprocess.check_output(["git", "write-tree"], cwd=ROOT, text=True).strip()
        head, head_tree = subprocess.check_output(
            ["git", "rev-parse", "HEAD", "HEAD^{tree}"], cwd=ROOT, text=True).splitlines()
        if tree != head_tree:
            raise ValueError("Commit the exact candidate before running regression")
        subprocess.run(["git","diff","--exit-code","--quiet"], cwd=ROOT, check=True)
        subprocess.run(["git","checkout-index","--all","--prefix="+str(src)+"/"],cwd=ROOT,check=True)
        if any(p.is_symlink() for p in src.rglob("*")):
            raise ValueError("QA snapshot cannot contain symlinks")
        listing = subprocess.check_output(command + ["--collect-only","--disable-socket"], cwd=src, env=env, text=True)
        nodes = [n for n in listing.splitlines() if ".py::" in n]
        if not any(line.startswith(f"{len(nodes)} tests collected") for line in listing.splitlines()):
            raise ValueError("Incomplete pytest collection")
        runnable = stopped_cases(nodes)
        held = [LIVE_READER_CASE]
        groups = partition(runnable, inventory("cases"), workers)
        (output / "groups.json").write_text(json.dumps(groups, indent=1))
        b2_cases = groups.get(B2_LANE, [])
        if not b2_cases:
            raise ValueError("Missing PostgreSQL B2 tests in the collection")
        server, clients = postgres_environment({**env, **pg})
        b2 = {**pg, "HDVIA_B2_REQUIRE_RESTORE": "1", "HDVIA_B2_PG_DUMP": clients["pg_dump"],
              "HDVIA_B2_PG_RESTORE": clients["pg_restore"]}
        (output / "environment.json").write_text(json.dumps({
            "sha": head, "tree": tree, "workers": workers, "python": platform.python_version(),
            "platform": platform.platform(), "visible_cpus": os.cpu_count(), "locale": env.get("LC_ALL"),
            "dependencies": versions, "node": subprocess.check_output(["node", "--version"], env=env, text=True).strip(),
            "postgres_major": server, "postgres_encoding": "UTF8", "outer_stop": True,
            "child_environment_policy": STOPPED_FLAGS,
            "regression_test_timeout_seconds": 45, "b2_lane_timeout_seconds": B2_TIMEOUT_SECONDS,
        }, indent=2))

        def execute(item):
            key, selected = item
            if not selected:
                raise ValueError("Empty lane " + key)
            directory = Path(temp) / key
            options = ["--tb=short","-rs","-o","junit_family=xunit1"]
            lane_command, lane_timeout = command, None
            variables = env.copy()
            if key == B2_LANE:
                lane_command, lane_timeout = pytest_socket, B2_TIMEOUT_SECONDS
            else:
                options.append("--timeout=45")
            if key in {"postgres", B2_LANE}:
                # These tests inspect the Git HEAD and create disposable database names.
                directory = ROOT
                variables.update(b2 if key == B2_LANE else pg)
                options += ["--allow-hosts=127.0.0.1,localhost,::1"]
            else:
                shutil.copytree(src, directory, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
                if key == "history":
                    history(directory)
                    # Archived assertions read only the pinned evidence. The
                    # live adapter otherwise retries socket-denied requests.
                    variables.update(HDVIA_SMART_KNOWLEDGE="0", HDVIA_JOURNEY_DEEP_RESEARCH="0")
                    options += ["--disable-socket", "-p", "qa_media_fixture"]
                else:
                    if any(node.startswith("tests/test_selfqa_review_batch_import.py::") for node in selected):
                        variables["HDVIA_REVIEW_FIXTURES"] = str(fixture_snapshot)
                    options += ["--allow-hosts=127.0.0.1,localhost,::1"]
            ids = output / (key + ".txt")
            ids.write_text("\n".join(selected) + "\n")
            xml = output / (key + ".xml")
            with (output / (key + ".log")).open("w") as log:
                try:
                    rc = subprocess.call(lane_command + options + ["--junitxml="+str(xml), "@"+str(ids)],
                                         cwd=directory, env=variables, stdout=log, stderr=subprocess.STDOUT,
                                         timeout=lane_timeout)
                except subprocess.TimeoutExpired:
                    log.write(f"\n{key} exceeded the {lane_timeout}s lane budget.\n")
                    rc = 124
            cases = list(ET.parse(xml).iter("testcase")) if xml.exists() else []
            counts = {tag:sum(c.find(tag) is not None for c in cases) for tag in ("failure","error","skipped")}
            ok = rc == 0 and matches(selected, cases) and not any(counts.values())
            return key, dict(counts, selected=len(selected), reported=len(cases), ok=ok, exit_code=rc)

        sequential = ("resource-intensive", "postgres")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = dict(pool.map(execute, ((key, ids) for key, ids in groups.items()
                                              if key not in (*sequential, B2_LANE))))
        # Exercise resource-intensive and transaction-sensitive cases without
        # concurrent QA load, using the same case identities and watchdog.
        for key in sequential:
            if key in groups:
                _, results[key] = execute((key, groups[key]))
        # The two PostgreSQL lanes provision roles in the same disposable cluster.
        _, results[B2_LANE] = execute((B2_LANE, b2_cases))
    unchanged = (before == inspect(installed=True) and
                 subprocess.call(["git","diff","--quiet",tree],cwd=ROOT) == 0)
    from qa.clean_foundation_ci import component_observations, execution_observations
    components = component_observations(output.glob("*.xml"))
    (output / "components.json").write_text(json.dumps(components, indent=2))
    if unchanged and tree == head_tree:
        execution = execution_observations(sorted(output.glob("*.xml")), head)
        (output / "execution-observations.json").write_text(json.dumps(execution, indent=2))
    covered = all(row["state"] == "COMPONENT_CHECK_PASSED"
                  for k in ("processes", "technology_groups", "handoffs") for row in components[k])
    offline_ok = unchanged and covered and all(r["ok"] for r in results.values())
    state, passed = regression_outcome(offline_ok, held)
    sealed_inputs = {name: {"size_bytes": size, "sha256": sha} for name, size, sha in SEALED_FILES}
    report = dict(sha=head, tree=tree, historical_input=ARCHIVE, sealed_inputs=sealed_inputs,
                  groups=results, collected=len(nodes), regression_collected=len(nodes) - len(b2_cases),
                  held=held, selected=len(runnable), stopped_checks_passed=offline_ok, state=state,
                  b2_collected=len(b2_cases),
                  representative_checks_passed=covered, foundation_unchanged=unchanged, regression_passed=passed, release_authorized=False)
    (output / "summary.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    sys.exit(run(args.output, args.workers))
