"""Synthetic, offline tests of the protected official review handoff."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import official_heritage_catalogue as register
from scripts import official_learning_tick as tick

OWNER = dict(GITHUB_ACTIONS="true", GITHUB_REPOSITORY="thanhhaitk01/hdvia",
             GITHUB_REF="refs/heads/main", GITHUB_JOB="continuous-learning", GITHUB_RUN_ATTEMPT="1",
             GITHUB_WORKFLOW="HDVIA Continuous Knowledge & Media Learning 24/7",
             GITHUB_EVENT_NAME="schedule", HDVIA_LEARNING_MODE="scheduled",
             HDVIA_AUTOMATION_STOP="0", HDVIA_LEARNING_CANDIDATE_ONLY="1",
             HDVIA_LEARNING_CLAIM_OUTCOME="success", GITHUB_SHA="a"*40, HDVIA_LEARNING_BASE_SHA="a"*40)

HTML = """<table><tr><th>STT</th><th>Tên di sản</th><th>Quyết định</th>
<th>Loại hình</th><th>Tỉnh/Thành phố</th></tr>""" + "".join(
    f"<tr><td>{i}</td><td>Nghề SECRET_{i}</td><td>501/QĐ-BVHTTDL Ngày 2/3/2023</td>"
    "<td>Nghề thủ công truyền thống</td><td>Tỉnh Quảng Nam</td></tr>"
    for i in range(1, 7)) + "</table>"


def worker_line(module, **report):
    raw = dict(verified=0, published=0, paid_calls=0, publication_authorized=False,
               ignored="SECRET_provider", **report)
    return (module.upper() + " " + json.dumps(raw)).encode()


class OfficialIntake(unittest.TestCase):
    def test_protected_sequence(self):
        raw = (Path(__file__).parents[1] / ".github/workflows/hdvia-continuous-knowledge-media.yml").read_text()
        self.assertEqual(raw.count("python -m scripts.official_learning_tick"), 1)
        before, after = raw.split("python -m scripts.official_learning_tick")
        for guard in ("environment: hdvia-learning-candidate", "python production_version_gate.py --learning",
                      "python capacity_gate.py", "learning_candidate_ledger claim",
                      "HDVIA_LEARNING_CLAIM_OUTCOME: ${{ steps.learning_claim.outcome }}",
                      "HDVIA_LEARNING_BASE_SHA: ${{ steps.learning_base.outputs.sha }}"):
            self.assertIn(guard, before)
        self.assertIn("for path in data/acquisition", after)
        self.assertLess(after.index("openssl cms -encrypt"), after.index("learning_candidate_ledger retain"))

    def test_owner(self):
        self.assertTrue(tick.admitted(OWNER))
        for key in OWNER:
            self.assertFalse(tick.admitted({k: v for k, v in OWNER.items() if k != key}), key)
        for key, value in (("HDVIA_LEARNING_MODE", "manual"), ("GITHUB_RUN_ATTEMPT", "2"),
                           ("HDVIA_AUTOMATION_STOP", "1"), ("HDVIA_LEARNING_CLAIM_OUTCOME", "skipped"),
                           ("HDVIA_LEARNING_BASE_SHA", "b"*40),
                           ("HDVIA_LEARNING_CANDIDATE_DATABASE_URL", "SECRET_db")):
            self.assertFalse(tick.admitted({**OWNER, key: value}), key)
        self.assertTrue(tick.admitted(dict(OWNER, GITHUB_EVENT_NAME="workflow_dispatch",
                                          HDVIA_LEARNING_MODE="manual")))

    def cycle(self, root, robots="User-agent: *\nAllow: /"):
        def worker(cmd, **options):
            self.assertEqual(options["stdout"], subprocess.PIPE)
            self.assertEqual(options["stderr"], subprocess.DEVNULL)
            module = cmd[-1]
            if module == tick.DIRECTORY:
                line = worker_line(module, state="NO_DUE_DIRECTORY", external_calls=0)
            else:
                current = register.load(root)
                state, counts = register.cycle(current, clock=datetime.now(timezone.utc),
                    reader=lambda url, _: {register.ROBOTS: robots, register.SOURCE: HTML}[url])
                if current != state:
                    register.save(state, root)
                line = worker_line(module, **counts)
            return subprocess.CompletedProcess(cmd, 0, stdout=line)
        with patch.dict(os.environ, OWNER, clear=True), patch.object(tick.subprocess, "run", worker):
            return tick.rotate(root)

    def test_candidates_private_bounded_and_deduplicated(self):
        with TemporaryDirectory() as root:
            public = self.cycle(root)
            counts = public["workers"][tick.REGISTER]
            self.assertEqual(counts["external_calls"], 2)
            self.assertEqual(counts["distinct_candidates"], 6)
            self.assertEqual(counts["review_targets"], 1)
            private = json.loads((Path(root) / tick.REVIEW).read_text())
            self.assertEqual(len(private["targets"][0]["metadata_sha256"]), 3)
            self.assertEqual(private["source_snapshot_sha256"], register.load(root)["source_sha256"])
            self.assertFalse(private["publication_authorized"])
            self.assertFalse(private["claim_verified"])
            self.assertNotIn("SECRET", json.dumps([public, private]))
            self.assertNotIn("sha256", json.dumps(public))
            self.assertEqual(self.cycle(root)["state"], "NOT_DUE")

    def test_policy_hold_no_candidate_refresh(self):
        with TemporaryDirectory() as root:
            report = self.cycle(root, "User-agent: *\nDisallow: /")
            self.assertEqual(report["workers"][tick.REGISTER],
                             {"state": "SOURCE_UNAVAILABLE_OR_HELD", "external_calls": 1})
            self.assertFalse((Path(root) / tick.REVIEW).exists())
            self.assertTrue((Path(root) / tick.STATE).exists())

    def test_stale_register_never_promoted(self):
        with TemporaryDirectory() as root:
            counts = self.cycle(root)["workers"][tick.REGISTER]
            path = Path(root) / tick.REVIEW
            before = path.read_bytes()
            with self.assertRaises(ValueError):
                tick.review_index(root, counts, started=datetime.now(timezone.utc))
            self.assertEqual(path.read_bytes(), before)
            held = worker_line(tick.REGISTER, state="SOURCE_UNAVAILABLE_OR_HELD",
                               external_calls=2, row_count=6, records_retained=6)
            self.assertEqual(tick.counters(tick.REGISTER, held),
                             {"state": "SOURCE_UNAVAILABLE_OR_HELD", "external_calls": 2})

    def test_worker_error_does_not_commit_tick(self):
        with TemporaryDirectory() as root, patch.dict(os.environ, OWNER, clear=True):
            with patch.object(tick.subprocess, "run", side_effect=subprocess.TimeoutExpired("SECRET", 90)):
                with self.assertRaises(subprocess.TimeoutExpired):
                    tick.rotate(root)
            self.assertFalse((Path(root) / tick.STATE).exists())
            self.assertFalse((Path(root) / tick.REVIEW).exists())

    def test_unsafe_counts_or_workers_rejected(self):
        for args in (dict(state="SECRET", external_calls=1), dict(state="NOT_DUE", external_calls=1),
                     dict(state="REFERENCE_REVIEW_REQUIRED", external_calls=3),
                     dict(state="SOURCE_UNAVAILABLE_OR_HELD", external_calls=True)):
            with self.assertRaises((KeyError, ValueError)):
                tick.counters(tick.REGISTER, worker_line(tick.REGISTER, **args))
        with self.assertRaises(ValueError):
            tick.counters(tick.REGISTER, worker_line(tick.DIRECTORY, state="NO_DUE_DIRECTORY", external_calls=0))

    def test_failure_closed_no_raw_error(self):
        log = StringIO()
        with patch.object(tick, "rotate", side_effect=RuntimeError("SECRET_exception")), redirect_stdout(log):
            self.assertEqual(tick.main(), 1)
        self.assertNotIn("SECRET", log.getvalue())
        self.assertIn("::error::", log.getvalue())


if __name__ == "__main__":
    unittest.main()
