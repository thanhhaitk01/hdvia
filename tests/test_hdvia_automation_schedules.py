"""Admission tests use only static files, never production endpoints."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ScheduleTests(unittest.TestCase):
    def test_limited_activation(self):
        for slug, mode, cron, command in (
            ("weather-watch", "WEATHER", "37 * * * *", "/weather-watch/refresh \"${{ steps.capacity.outputs.weather }}\""),
            ("self-update", "SELF_UPDATE", "17 1 * * *", "/self-update/run 1"),
            ("continuous-knowledge-media", "LEARNING", "47 2 * * *", "learning.patch.cms"),
        ):
            raw=(ROOT/".github/workflows"/f"hdvia-{slug}.yml").read_text()
            self.assertIn(f"cron: '{cron}'", raw)
            self.assertIn(command, raw)
            if mode == "SELF_UPDATE":
                self.assertIn("cron: '*/5 * * * *'", raw)
                self.assertIn("run: python campaign_rollover_worker.py", raw)
                self.assertIn("name: hdvia-training-rollover-state", raw)
                self.assertIn("name: hdvia-training-rollover-receipts", raw)
                self.assertIn("actions: read",raw)
                self.assertIn("github.event.schedule == '17 1 * * *' && vars.HDVIA_SELF_UPDATE_MODE == 'scheduled'", raw)
                self.assertIn("github.event.schedule == '*/5 * * * *' && vars.HDVIA_SELF_UPDATE_MODE == 'scheduled'", raw)
                self.assertEqual(raw.count("python production_version_gate.py --learning"), 3)
            else:
                self.assertIn(f"github.event_name == 'schedule' && vars.HDVIA_{mode}_MODE == 'scheduled'", raw)
            self.assertIn(f"vars.HDVIA_{mode}_MODE == 'manual'", raw)
            if mode in ("SELF_UPDATE", "WEATHER"):
                targets = [line.strip() for line in raw.splitlines()
                           if line.strip().startswith("HDVIA_SELF_UPDATE_URL:")]
                self.assertEqual(targets, ["HDVIA_SELF_UPDATE_URL: https://hdvia.vn"] * (2 if mode == "SELF_UPDATE" else 1))
            if mode == "LEARNING":
                self.assertLess(raw.index("vars.HDVIA_REVIEW_CERT_PEM"), raw.index("learning_candidate_ledger claim"))
                self.assertLess(raw.index("learning_candidate_ledger claim"), raw.index("run: python coordinate_acquisition.py"))
                self.assertLess(raw.index("learning_candidate_ledger retain"), raw.index("uses: actions/upload-artifact@v4"))
                self.assertIn("HDVIA_LEARNING_CANDIDATE_ONLY: '1'", raw)
                self.assertNotIn("HDVIA_REQUIRE_LEARNED_STORE", raw)
                self.assertIn("learning_candidate_ledger hold", raw)
                self.assertIn("openssl cms -encrypt", raw)
                self.assertNotIn("path: qa-recovery/learning.patch", raw)

    def test_manual_and_schedule_admission_are_separate(self):
        for slug, mode in (("weather-watch", "WEATHER"), ("self-update", "SELF_UPDATE"),
                           ("continuous-knowledge-media", "LEARNING")):
            text = (ROOT/".github/workflows"/f"hdvia-{slug}.yml").read_text()
            gates = [line.strip() for line in text.splitlines() if line.startswith("    if: ")]
            key = f"vars.HDVIA_{mode}_MODE"
            if mode == "SELF_UPDATE":
                prefix = ("if: github.ref == 'refs/heads/main' && vars.HDVIA_AUTOMATION_STOP == '0' "
                          "&& github.repository == 'thanhhaitk01/hdvia' && github.run_attempt == '1' ")
                self.assertEqual(gates[:2], [
                    prefix + f"&& ((github.event_name == 'workflow_dispatch' && inputs.lane != 'campaign' && ({key} == 'manual' || {key} == 'scheduled')) || (github.event_name == 'schedule' && github.event.schedule == '17 1 * * *' && {key} == 'scheduled'))",
                    prefix + f"&& ((github.event_name == 'schedule' && github.event.schedule == '*/5 * * * *' && {key} == 'scheduled') || (github.event_name == 'workflow_dispatch' && inputs.lane == 'campaign' && ({key} == 'manual' || {key} == 'scheduled')))"
                ])
                self.assertEqual(len(gates),4)
                self.assertEqual(gates[2], "if: >-")
                evidence = text.split("  evidence:",1)[1].split("  event-relay:",1)[0]
                for required in ("needs: [campaign, self-update]", "vars.HDVIA_AUTOMATION_STOP == '0'",
                                 "github.ref == 'refs/heads/main'", "github.run_attempt == '1'",
                                 "github.repository == 'thanhhaitk01/hdvia'", "!inputs.parent_run",
                                 "needs.campaign.result == 'success'", "needs.self-update.result == 'success'",
                                 "python -m qa.shared_review_worker", "python -m qa.live_selfqa_worker",
                                 "steps.shared.outputs.catalog_ready == 'true'"):
                    self.assertIn(required,evidence)
                self.assertNotIn("actions: write", evidence)
                self.assertIn("needs.campaign.result == 'success'",gates[3])
                self.assertIn("vars.HDVIA_AUTOMATION_STOP == '0'",gates[3])
                self.assertIn("vars.HDVIA_SELF_UPDATE_MODE == 'scheduled'",gates[3])
                self.assertEqual(text.count("group: hdvia-self-update-${{ github.ref }}"),1)
                relay=text.split("  event-relay:",1)[1]
                self.assertEqual(text.count("actions: write"),1)
                self.assertIn("actions: write",relay)
                self.assertNotIn("id-token: write",relay)
                self.assertIn("name: hdvia-event-handoff",relay)
                self.assertIn("HDVIA_CONTINUATION_PARENT: ${{ inputs.parent_run }}",text)
                self.assertNotIn("self-update /api/v1/self-update/run 1",text.split("  campaign:",1)[1])
                continue
            gate, = gates
            self.assertEqual(gate, "if: github.ref == 'refs/heads/main' && vars.HDVIA_AUTOMATION_STOP == '0' "
                             "&& github.repository == 'thanhhaitk01/hdvia' && github.run_attempt == '1' "
                             f"&& ((github.event_name == 'workflow_dispatch' && ({key} == 'manual' || {key} == 'scheduled')) "
                             f"|| (github.event_name == 'schedule' && {key} == 'scheduled'))")

    def test_remote_lanes_have_distinct_admitted_concurrency(self):
        for slug in ("weather-watch", "self-update"):
            text = (ROOT/".github/workflows"/f"hdvia-{slug}.yml").read_text()
            indent="" if slug=="self-update" else "    "
            self.assertIn(f"{indent}concurrency:\n{indent}  group: hdvia-{slug}-${{{{ github.ref }}}}", text)
            self.assertNotIn("hdvia-remote-refresh", text)

    def test_all_scheduled_workflows_check_the_installed_version(self):
        workflows = ROOT / ".github/workflows"
        scheduled = {p.name: p.read_text() for p in workflows.glob("*.y*ml")
                     if "  schedule:" in p.read_text()}
        self.assertEqual(len(scheduled), 8)
        for name, raw in scheduled.items():
            self.assertIn("production_version_gate.py", raw, name)
        guard = "if: github.event_name == 'schedule'\n        run: python3 production_version_gate.py"
        for slug in ("routing-watch", "2-0-self-qa", "continuous-self-qa"):
            self.assertIn(guard, scheduled[f"hdvia-{slug}.yml"])
        learning = scheduled["hdvia-continuous-knowledge-media.yml"]
        between = learning.split("learning_candidate_ledger claim", 1)[1].split(
            "learning_candidate_ledger retain", 1)[0]
        self.assertIn("python production_version_gate.py --learning", between)

    def test_b09_shares_checkout_and_preserves_held_checkpoint(self):
        raw = (ROOT / ".github/workflows/hdvia-b09-online-shadow.yml").read_text()
        self.assertEqual(raw.count("uses: actions/checkout@"), 1)
        self.assertIn("ref: ${{ github.sha }}", raw)
        self.assertIn('"worker_sha":os.environ["GITHUB_SHA"]', raw)
        self.assertIn('assert initial.get("head_sha")=="0cfa2518cec073359b67362f9745b74d27d93f78"', raw)
        self.assertIn("cp restored-b09/b09-shadow-state.json qa-results/b09-shadow-state.json", raw)
        for step in ("Continue live research", "Rotate public leads after the original research batch"):
            self.assertIn(f"- name: {step}\n        if: steps.release.outputs.ready == 'true'", raw)
        self.assertIn("run: python -I qa/free_source_rotation.py", raw)


def check_preflight_does_not_create_forbidden_bytecode(tmp_path):
    for filename in ("production_version_gate.py", "workflow_resilience.py"):
        shutil.copyfile(ROOT / filename, tmp_path / filename)
    env = os.environ.copy()
    for key in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX", "PYTHONPATH", "PYTHONSAFEPATH"):
        env.pop(key, None)
    probe = """
import runpy
import sys
before = sys.dont_write_bytecode
gate = runpy.run_path("production_version_gate.py")
assert sys.dont_write_bytecode == before
release = "a" * 40
health = dict.fromkeys(("enabled", "model_ready", "national_ready", "language_ready", "probe"), True)
assert gate["verify"](release, remote_head=lambda: release,
                      read_url=lambda path: {"commit": release} if path == "/__version" else health,
                      require_learning=True) is True
try:
    gate["verify"](release, remote_head=lambda: "b" * 40,
                   read_url=lambda path: {"commit": release})
except ValueError:
    pass
else:
    raise AssertionError("The exact-version gate accepted a mismatched release")
"""
    result = subprocess.run([sys.executable, "-c", probe], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert not list(tmp_path.rglob("__pycache__")), "Preflight polluted the release checkout"
    assert not list(tmp_path.rglob("*.pyc"))


class ProductionVersionGateCacheTests(unittest.TestCase):
    def test_preflight_does_not_create_forbidden_bytecode(self):
        with tempfile.TemporaryDirectory() as directory:
            check_preflight_does_not_create_forbidden_bytecode(Path(directory))

