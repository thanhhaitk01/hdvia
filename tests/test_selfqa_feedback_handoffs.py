"""Offline checks for CI artifact recovery and candidate intake."""
import pytest
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from continuous_learning_worker import CAND
from memory_brain import MemoryBrain
from qa.learning_queue_replay import approved_followups, admit, exercise, followups_from_memory, typed_fixture, typed_records
from qa.selfqa_checkpoint_handoff import (
    CHECKPOINT, LEDGER, MANIFEST, WORKFLOW_PATH, pin_from_job_log, resume, seal, seed_fixture,
    trusted_producer_job,
)
from selfqa_feedback_loop import ATTEMPT_CAP, run_cycle
from selfqa_research_queue import digest, json_bytes
from test_selfqa_feedback_loop import SHAS, failure, inputs

IDENTITY = {**SHAS, "repository": "thanhhaitk01/hdvia", "run_id": "123",
            "run_attempt": "1", "producer_cycle_id": "123-1-1"}


class CheckpointHandoffTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.source, self.destination = root / "artifact", root / "runner"
        self.source.mkdir()
        report, handoff = inputs([failure()])
        (self.source / "report.json").write_bytes(report)
        (self.source / "handoff.json").write_bytes(handoff)
        self.first = run_cycle(self.source, report, handoff, handoff_sha=digest(handoff), **SHAS,
                               expected_checkpoint=None, cycle_id=IDENTITY["producer_cycle_id"])
        (self.source / "cycle-1.json").write_bytes(json_bytes(self.first))
        self.pin = seal(self.source, IDENTITY)

    def restore(self, **kwargs):
        return resume(self.source, self.destination,
                      **{"identity": IDENTITY, "manifest_sha": self.pin, **kwargs})

    @pytest.mark.usefixtures("model_research_stop")
    def test_restore_pinned_checkpoint_keeps_budget_and_task_ids(self):
        checkpoint = self.source / CHECKPOINT
        before = checkpoint.read_bytes()
        result = self.restore()
        self.assertTrue(result["checkpoint_restored"])
        self.assertEqual(result["restored_checkpoint_sha256"], self.first["checkpoint_sha256"])
        self.assertEqual(result["executed_this_cycle"], 0)
        self.assertEqual(result["attempts_remaining"], ATTEMPT_CAP - 1)
        self.assertEqual(result["outcomes"], self.first["outcomes"])
        self.assertEqual(result["published"], 0)
        self.assertEqual(checkpoint.read_bytes(), before)

    @pytest.mark.usefixtures("model_research_stop")
    def test_missing_corrupt_and_stale_artifacts_hold_without_reset(self):
        count = self.first["attempts_remaining"]
        ledger = (self.source / LEDGER).read_bytes()
        with patch("qa.selfqa_checkpoint_handoff.run_cycle") as runner:
            stale = {**IDENTITY, "target_sha": "c" * 40}
            self.assertEqual(self.restore(identity=stale)["reason"], "Stale producer or target")
            self.assertEqual(self.restore(identity={**IDENTITY, "run_attempt": "2"})["status"], "HOLD")
            self.assertEqual(self.restore(manifest_sha="0" * 64)["status"], "HOLD")
            (self.source / LEDGER).write_bytes(b"corrupt")
            self.assertEqual(self.restore()["reason"], "Artifact file SHA-256 mismatch")
            (self.source / LEDGER).write_bytes(ledger)
            (self.source / CHECKPOINT).unlink()
            self.assertEqual(self.restore()["status"], "HOLD")
            (self.source / MANIFEST).unlink()
            self.assertEqual(self.restore()["status"], "HOLD")
            runner.assert_not_called()
        self.assertFalse(self.destination.exists())
        self.assertEqual(self.first["attempts_remaining"], count)

    def test_stale_inner_checkpoint_holds_even_when_manifest_is_valid(self):
        state = json.loads((self.source / CHECKPOINT).read_bytes())
        state["revision"]["target_sha"] = "d" * 40
        raw = json_bytes(state)
        (self.source / CHECKPOINT).write_bytes(raw)
        (self.source / "cycle-1.json").write_bytes(json_bytes({
            **self.first, "checkpoint_sha256": digest(raw),
        }))
        self.pin = seal(self.source, IDENTITY)
        self.assertEqual(self.restore()["reason"], "Stale checkpoint revision")
        self.assertFalse(self.destination.exists())

    @pytest.mark.usefixtures("model_research_stop")
    def test_independent_run_requires_fixture_and_trusted_log_pin(self):
        with self.subTest("same run refused"):
            self.assertEqual(self.restore(consumer_run_id=IDENTITY["run_id"])["status"], "HOLD")
        self.assertEqual(self.restore(consumer_run_id="456")["reason"], "Cross-run restoration is fixture-only")
        source = self.source.parent / "fixture"
        seed_fixture(source, IDENTITY)
        pin = seal(source, IDENTITY)
        log = f"2026-12-10T10:00:00Z HDVIA_CROSS_RUN_MANIFEST_SHA256={pin}\n"
        options = {"identity": IDENTITY, "manifest_sha": pin_from_job_log(log), "consumer_run_id": "456"}
        self.assertEqual(resume(source, self.destination, **{**options, "manifest_sha": "0" * 64})["status"], "HOLD")
        self.assertFalse(self.destination.exists())
        result = resume(source, self.destination, **options)
        self.assertTrue(result["checkpoint_restored"])
        self.assertEqual(result["consumer_run_id"], "456")
        self.assertEqual(result["producer"], IDENTITY)
        self.assertEqual((result["executed_this_cycle"], result["attempts_remaining"]), (0, ATTEMPT_CAP - 1))
        with self.assertRaisesRegex(ValueError, "ambiguous manifest"):
            pin_from_job_log(log + log)

    def test_producer_metadata_rejects_stale_or_untrusted_runs(self):
        repo = {"full_name": IDENTITY["repository"]}
        run = {"id": 123, "path": WORKFLOW_PATH, "repository": repo, "head_repository": repo,
               "head_branch": "qa/issue-59-release-gate", "head_sha": SHAS["target_sha"],
               "event": "workflow_dispatch", "status": "completed", "conclusion": "success", "run_attempt": 1}
        job = {"name": "offline-checkpoint-source", "id": 789, "run_id": 123, "run_attempt": 1,
               "head_sha": SHAS["target_sha"], "conclusion": "success"}
        args = {"repository": repo["full_name"], "run_id": "123", "consumer_run_id": "456", "sha": SHAS["target_sha"]}
        self.assertEqual(trusted_producer_job(run, [job], **args), 789)
        for mismatch in ({"head_sha": "c" * 40}, {"head_repository": {"full_name": "fork/hdvia"}},
                         {"event": "pull_request"}, {"path": ".github/workflows/other.yml"}):
            with self.subTest(mismatch=mismatch), self.assertRaisesRegex(ValueError, "Untrusted producer"):
                trusted_producer_job({**run, **mismatch}, [job], **args)
        with self.assertRaisesRegex(ValueError, "different workflow run"):
            trusted_producer_job(run, [job], **{**args, "consumer_run_id": "123"})
        with self.assertRaisesRegex(ValueError, "Missing successful"):
            trusted_producer_job(run, [{**job, "run_attempt": 2}], **args)


class CandidateIntakeTests(unittest.TestCase):
    @pytest.mark.usefixtures("model_research_stop")
    def test_restart_reloads_followup_ids_and_shares_one_cap_with_typed_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = exercise(root)
            queue = json.loads((root / "data/acquisition" / CAND.name).read_bytes())["items"]
            self.assertEqual(result["memory_reloaded"], 69)
            self.assertEqual(result["followups_admitted"], 20)
            self.assertEqual(result["followups_waiting"], 49)
            self.assertEqual(result["legacy_held"], 1)
            self.assertEqual(len({t["task_key"] for t in queue}), 24)
            self.assertEqual(len({t["task_id"] for t in queue}), 24)
            self.assertEqual(result["admitted_again"], 0)
            self.assertEqual((result["executed"], result["external_calls"], result["score_delta"]), (0, 0, 0))
            self.assertTrue(all(t["publication_policy"] == "REVIEW_REQUIRED" for t in queue))
            typed = {row["topic_id"]: row for row in queue if "topic_id" in row}
            self.assertEqual(typed["topic:09"]["depth_level"], 2)
            self.assertEqual(typed["topic:18"]["candidate_status"], "HOLD_CONFLICT")
            self.assertEqual((typed["relation"]["depth_level"], typed["relation"]["related_entity_id"]),
                             (3, "selfqa-hoian"))
            self.assertEqual(typed["relation"]["candidate_status"], "HOLD_CONFLICT")
            legacy, = [t for t in queue if t["candidate_status"] == "HOLD_MISSING_PROVENANCE"]
            self.assertIsNone(legacy["question_id"])
            self.assertNotIn("parent_task_id", legacy)
            self.assertNotIn("followup_reason", legacy)
            fixture = {p["task_id"]: p for p in approved_followups()}
            for linked in (t for t in queue if t["task_id"] in fixture):
                for key in ("parent_task_id", "parent_question_id", "question_id"):
                    self.assertEqual(linked[key], fixture[linked["task_id"]][key])
                self.assertEqual(linked["followup_reason"], fixture[linked["task_id"]]["reason"])

    @pytest.mark.usefixtures("model_research_stop")
    def test_same_template_for_distinct_parents_keeps_distinct_worker_keys(self):
        from adaptive_research_engine import AdaptiveResearchEngine
        from research_brain import ResearchBrain

        brain = ResearchBrain()
        parent = {"entity": "Huế", "entity_id": "selfqa-hue", "domain": "HISTORY"}
        parents = brain.plan([{**parent, "question": q} for q in ("Mốc lịch sử nào?", "Tài liệu nào xác nhận?")])
        engine = AdaptiveResearchEngine()
        questions = [engine.followups(row, {"status": "UNVERIFIED"}, max_questions=1)[0] for row in parents]
        plans = brain.plan(questions)
        with tempfile.TemporaryDirectory() as tmp:
            records = [{**plan, "candidate_status": "REVIEW_REQUIRED"} for plan in plans]
            queued = admit(Path(tmp), [*records, records[0]], cap=2)
            self.assertEqual(len({row["task_key"] for row in queued}), 2)
            self.assertEqual(len({row["question_id"] for row in queued}), 2)
            self.assertEqual({row["parent_task_id"] for row in queued}, {row["task_id"] for row in parents})
            self.assertEqual(admit(Path(tmp), records, cap=2), [])

    def test_unapproved_scopes_and_raw_text_never_enter_queue(self):
        sensitive = "private-customer@example.invalid"
        fixture = typed_fixture()
        fixture["answer"] = fixture["query"] = sensitive
        fixture["cognition"]["coverage"].append({"entity_id": "private-user", "topic_id": "topic:09",
                                                  "status": "MISSING"})
        fixture["cognition"]["coverage"][2]["related_entity_id"] = "private-user"
        rows = typed_records(fixture)
        self.assertEqual({row["topic_id"] for row in rows}, {"topic:09", "topic:18"})
        self.assertNotIn(sensitive, str(rows))
        self.assertNotIn("private-user", str(rows))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = approved_followups()[0]
            MemoryBrain(root).remember_tasks([{**plan, "question": sensitive}])
            self.assertEqual(followups_from_memory(root, MemoryBrain(root)), [])
