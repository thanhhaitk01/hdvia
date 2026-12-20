import json
import unittest
from pathlib import Path
from qa.workflow_version_receipt import receipt

ROOT=Path(__file__).resolve().parents[1]

class WorkflowInventoryTests(unittest.TestCase):
    def test_every_workflow_has_one_reviewed_role(self):
        data=json.loads((ROOT/"qa/workflow_inventory_v1.json").read_text(encoding="utf8"))
        files=[r["file"] for r in data["workflows"]]
        actual={p.name for p in (ROOT/".github/workflows").iterdir() if p.suffix in {".yml",".yaml"}}
        self.assertEqual(len(files),len(set(files)))
        self.assertEqual(set(files),actual)
        self.assertTrue(all(r["group"] in data["roles"] for r in data["workflows"]))
        self.assertFalse(data["release_authorized"])
        for row in data["workflows"]:
            if row["file"] in {"hdvia-weather-watch.yml", "hdvia-self-update.yml", "hdvia-continuous-knowledge-media.yml"}:
                source=(ROOT/".github/workflows"/row["file"]).read_text(encoding="utf8")
                self.assertIn("github.ref == 'refs/heads/main' && vars.HDVIA_AUTOMATION_STOP == '0'", source)
                self.assertNotIn("vars.HDVIA_AUTOMATION_STOP == ''", source)
                self.assertIn("github.run_attempt == '1'", source)
                self.assertIn("contents: read", source)
                self.assertIn("persist-credentials: false", source)
                for forbidden in ("contents: write", "git push", "safe_commit_sync", "  push:"):
                    self.assertNotIn(forbidden, source)
            elif row["group"] in {"production_data","production_asset_write"}:
                source=(ROOT/".github/workflows"/row["file"]).read_text(encoding="utf8")
                self.assertIn("github.ref == 'refs/heads/main' && (vars.HDVIA_AUTOMATION_STOP == '' || vars.HDVIA_AUTOMATION_STOP == '0')",source)

    def test_explicit_pr_head_receipt(self):
        a,b,c="a"*40,"b"*40,"c"*40
        event={"pull_request":{"number":63,"head":{"sha":a},"base":{"sha":b}}}
        self.assertEqual(receipt("pull_request",c,a,event,mode="pr-head")["scope"],"PR_HEAD_EXACT")
        with self.assertRaises(ValueError):
            receipt("pull_request",c,c,event,mode="pr-head")
        with self.assertRaises(ValueError):
            receipt("push",c,c,{},mode="pr-head")

    def test_acquisition_has_one_scheduled_writer(self):
        workflows=ROOT/".github/workflows"
        owner=(workflows/"hdvia-continuous-knowledge-media.yml").read_text()
        self.assertIn("cron: '47 2 * * *'",owner)
        self.assertIn("python -m scripts.official_learning_tick",owner)
        self.assertEqual(owner.count("run: python open_data_agent.py"),1)
        self.assertEqual(owner.count("run: python continuous_learning_worker.py"),1)
        for name in ("hdvia-continuous-learning.yml","hdvia-open-data-agent.yml"):
            raw=(workflows/name).read_text()
            self.assertNotIn("schedule:",raw)
            self.assertNotIn("contents: write",raw)
            self.assertNotIn("git push",raw)
            self.assertIn("gh workflow run hdvia-continuous-knowledge-media.yml --ref main",raw)

    def test_limited_activation(self):
        for slug, mode, cron, command in (
            ("weather-watch", "WEATHER", "37 * * * *", "/weather-watch/refresh 3"),
            ("self-update", "SELF_UPDATE", "17 1 * * *", "/self-update/run 1"),
            ("continuous-knowledge-media", "LEARNING", "47 2 * * *", "learning.patch.cms"),
        ):
            raw=(ROOT/".github/workflows"/f"hdvia-{slug}.yml").read_text()
            self.assertIn(f"cron: '{cron}'", raw)
            self.assertIn(command, raw)
            self.assertIn(f"github.event_name == 'schedule' && vars.HDVIA_{mode}_MODE == 'scheduled'", raw)
            self.assertIn(f"vars.HDVIA_{mode}_MODE == 'manual'", raw)
            if mode == "LEARNING":
                self.assertLess(raw.index("vars.HDVIA_REVIEW_CERT_PEM"), raw.index("run: python coordinate_acquisition.py"))
                self.assertIn("openssl cms -encrypt", raw)
                self.assertNotIn("path: qa-recovery/learning.patch", raw)
