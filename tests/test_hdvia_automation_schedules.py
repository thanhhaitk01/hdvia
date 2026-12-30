"""Admission tests use only static files, never production endpoints."""
from pathlib import Path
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
                self.assertEqual(len(gates),3)
                self.assertIn("needs.campaign.result == 'success'",gates[2])
                self.assertIn("vars.HDVIA_AUTOMATION_STOP == '0'",gates[2])
                self.assertIn("vars.HDVIA_SELF_UPDATE_MODE == 'scheduled'",gates[2])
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
