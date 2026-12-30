import pytest
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from selfqa_feedback_loop import ATTEMPT_CAP, run_cycle
from selfqa_research_queue import SUBJECTS, build_handoff, digest, json_bytes
from self_qa_loop import evaluate_case, release_gate_failures

SHAS = {"event_sha": "a" * 40, "checkout_sha": "b" * 40, "target_sha": "b" * 40}
QUESTION = "Lịch sử của Huế có những giai đoạn nào?"


def failure(question=QUESTION, domain="HISTORY"):
    answer = {"answer": "Huế chưa có đủ bằng chứng cho câu hỏi này.",
              "data_status": "UNKNOWN", "intent": domain}
    return {**evaluate_case(question, domain, answer), "entity_name": "Huế"}


def inputs(rows, shas=SHAS):
    from qa.score_policy import RUBRIC_VERSION
    report = json_bytes({"target_sha": shas["target_sha"], "review_version": RUBRIC_VERSION,
                         "questions_evaluated": 300,
                         "entities": sorted(SUBJECTS), "failures": rows, "failed": len(rows),
                         "passed": 300 - len(rows), "failure_types": {}, "evidence_layers": {}})
    return report, json_bytes(build_handoff(report, **shas))


class FeedbackLoopTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.checkpoint = self.root / "selfqa-feedback/checkpoint.json"

    def run_feedback(self, pair, cycle_id, *, prior=None, tasks=None, shas=SHAS, **kwargs):
        report, handoff = pair
        options = {**shas, "handoff_sha": digest(handoff), **kwargs}
        if tasks is not None:
            replay = json_bytes({"target_sha": shas["target_sha"], "report_sha256": digest(report), "tasks": tasks})
            options.setdefault("replay_raw", replay)
            options.setdefault("replay_sha", digest(replay))
        return run_cycle(self.root, report, handoff, expected_checkpoint=prior, cycle_id=cycle_id, **options)

    def task(self, pair):
        plan, = json.loads(pair[1])["research_plans"]
        return plan

    def entry(self, task_id):
        return json.loads(self.checkpoint.read_bytes())["tasks"][task_id]

    @pytest.mark.usefixtures("model_research_stop", "reviewed_answer")
    def test_two_cycles_restore_identity_retest_and_replay(self):
        pair = inputs([failure(), failure("Thời tiết Huế hôm nay?", "WEATHER"),
                       failure("Cho tôi xem hình ảnh Huế", "MEDIA")])
        plan = self.task(pair)
        task_id = plan["task_id"]
        ledger = Path("data/warehouse/research_completion_ledger.jsonl")
        # The clean foundation has no completion ledger. Absence and
        # an existing empty file are distinct states for the isolation check.
        main_ledger = ledger.read_bytes() if ledger.exists() else None
        collection = {
            "sources": [{"source": name, "result": {"ok": True}} for name in ("unesco", "wikidata")],
            "observations": [{"source": name, "question": QUESTION, "value": "Synthetic claim",
                              "confidence": 0.9} for name in ("unesco", "wikidata")],
        }
        # An apparently improved sandbox answer still earns no Self-QA credit.
        answer = self.reviewed_answer("Huế", "topic:09", "HISTORY",
                                      "Huế có các giai đoạn triều Nguyễn, thời thuộc địa và thời hiện đại.")
        tasks = {task_id: {"collection": collection, "answer": answer}}
        first = self.run_feedback(pair, "first", tasks=tasks)
        before = self.entry(task_id)
        self.assertEqual((before["task"]["question_id"], before["task"]["task_id"]),
                         (plan["question_id"], task_id))
        self.assertEqual(before["task"]["provenance"]["handoff_sha256"], digest(pair[1]))
        self.assertEqual(before["task"]["provenance"]["report_sha256"], digest(pair[0]))
        self.assertEqual(before["task"]["provenance"]["event_sha"], SHAS["event_sha"])
        self.assertEqual(before["evidence"]["status"], "CANDIDATE_REVIEW")
        self.assertEqual(before["completion"]["status"], "COMPLETED")
        self.assertEqual(before["decision"]["reason"], "RESEARCH_COMPLETE_HELD_FOR_CURATOR")
        self.assertEqual(before["status"], "REVIEW_REQUIRED")
        self.assertTrue(before["review_pending"])
        self.assertEqual(first["hold_lanes"], {"HOLD_LIVE_PROVIDER_ACCEPTANCE": 1,
                                               "HOLD_IMAGE_IDENTITY_VERIFICATION": 1})
        self.assertEqual([first[k] for k in ("candidate", "executed", "verified", "published", "re_tested")],
                         [1, 1, 0, 0, 0])

        restored = self.root / "restored"
        shutil.copytree(self.checkpoint.parent, restored / "selfqa-feedback")
        self.root, self.checkpoint = restored, restored / "selfqa-feedback/checkpoint.json"
        prior = first["checkpoint_sha256"]
        second = self.run_feedback(pair, "second", prior=prior, tasks=tasks)
        after = self.entry(task_id)
        self.assertEqual(after["task"], before["task"])
        self.assertTrue(after["task"]["task_key"].startswith("gap:"))
        self.assertEqual(after["attempts"], 1)
        self.assertEqual(after["completion"], before["completion"])
        self.assertEqual(after["quality_gap"], "OPEN")
        self.assertTrue(after["review_pending"])
        self.assertEqual(after["retest"]["before"]["ok"], False)
        self.assertEqual(after["retest"]["after"]["ok"], True)
        self.assertFalse(after["retest"]["counts_toward_selfqa"])
        self.assertEqual([second[k] for k in ("candidate", "executed", "verified", "published", "re_tested")],
                         [1, 1, 0, 0, 1])
        self.assertEqual(second["selfqa_evaluated"], 300)
        self.assertEqual((first["executed_this_cycle"], second["executed_this_cycle"]), (1, 0))
        self.assertEqual(second["selfqa_passed"], first["selfqa_passed"])
        self.assertEqual(second["selfqa_score_delta"], 0)
        self.assertEqual(second["quality_gaps_closed"], 0)
        self.assertEqual(second["outcomes"][0]["retest"], after["retest"])
        self.assertEqual(second["formal_acceptance"], "LOCKED")
        self.assertIn("REFERENCE_SET_INVALID", release_gate_failures(json.loads(pair[0]), SHAS["target_sha"]))

        raw_state = self.checkpoint.read_bytes()
        replayed = self.run_feedback(pair, "second", prior=second["checkpoint_sha256"], tasks=tasks)
        self.assertTrue(replayed["replayed"])
        self.assertEqual(self.checkpoint.read_bytes(), raw_state)
        sandbox_ledger = self.checkpoint.parent / "sandbox" / ledger
        self.assertEqual(len(sandbox_ledger.read_text().splitlines()), 1)
        self.assertEqual(ledger.read_bytes() if ledger.exists() else None, main_ledger)
        sandbox_ledger.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "Sandbox ledger SHA-256"):
            self.run_feedback(pair, "third", prior=second["checkpoint_sha256"], tasks=tasks)

    def test_bad_hash_duplicate_report_lanes_and_stale_checkpoint(self):
        pair = inputs([failure()])
        with self.assertRaisesRegex(ValueError, "Handoff SHA-256"):
            self.run_feedback(pair, "first", handoff_sha="0" * 64)
        forged = {**json.loads(pair[1]), "passed": 300}
        with self.assertRaisesRegex(ValueError, "provenance or scope"):
            self.run_feedback((pair[0], json_bytes(forged)), "first")
        with self.assertRaisesRegex(ValueError, "Duplicate Self-QA"):
            inputs([failure(), failure()])
        with self.assertRaisesRegex(ValueError, "Invalid Self-QA failure"):
            inputs([{**failure(domain="WEATHER"), "evidence_layer": "STABLE_KNOWLEDGE"}])
        plan = self.task(pair)
        with self.assertRaisesRegex(ValueError, "Replay approval SHA-256"):
            self.run_feedback(pair, "first", tasks={plan["task_id"]: {"answer": {}}}, replay_sha="0" * 64)
        with self.assertRaisesRegex(ValueError, "outside the approved stable scope"):
            self.run_feedback(pair, "first", tasks={"unknown": {"answer": {}}})
        with self.assertRaisesRegex(ValueError, "approved provider scope"):
            self.run_feedback(pair, "first", tasks={plan["task_id"]: {"collection": {
                "sources": [{"source": "open_meteo", "result": {"ok": True}}],
            }}})
        self.assertFalse(self.checkpoint.exists())
        first = self.run_feedback(pair, "first", paused=True)
        with self.assertRaisesRegex(ValueError, "Checkpoint SHA-256"):
            self.run_feedback(pair, "second")
        changed_shas = {**SHAS, "checkout_sha": "c" * 40, "target_sha": "c" * 40}
        with self.assertRaisesRegex(ValueError, "Stale checkpoint"):
            self.run_feedback(inputs([failure()], changed_shas), "second",
                              prior=first["checkpoint_sha256"], shas=changed_shas)
        self.assertEqual(digest(self.checkpoint.read_bytes()), first["checkpoint_sha256"])

    @pytest.mark.usefixtures("model_research_stop")
    def test_provider_error_retry_pause_and_unapproved_retest(self):
        pair = inputs([failure()])
        task_id = self.task(pair)["task_id"]
        replay = {task_id: {"collection": {"sources": [
            {"source": "unesco", "result": {"ok": False, "error_type": "timeout"}}]}}}
        first = self.run_feedback(pair, "first", tasks=replay)
        self.assertEqual(self.entry(task_id)["status"], "RETRY_PENDING")
        self.assertEqual(self.entry(task_id)["evidence"]["status"], "LIVE_UNAVAILABLE")
        with patch.dict(self.model_stop_settings, {"HDVIA_AUTOMATION_STOP": "1"}):
            paused = self.run_feedback(pair, "paused", prior=first["checkpoint_sha256"], tasks=replay)
        self.assertEqual(paused["status"], "PAUSED")
        self.assertEqual(self.entry(task_id)["attempts"], 1)
        second = self.run_feedback(pair, "second", prior=paused["checkpoint_sha256"], tasks=replay)
        self.assertEqual(self.entry(task_id)["status"], "HOLD")
        third = self.run_feedback(pair, "third", prior=second["checkpoint_sha256"])
        self.assertEqual(self.entry(task_id)["attempts"], 2)
        self.assertEqual(third["re_tested"], 0)
        self.assertEqual(third["verified"], 0)

    @pytest.mark.usefixtures("model_research_stop")
    def test_budget_cannot_be_exceeded_across_cycles(self):
        pair = inputs([failure(f"Lịch sử của Huế ở giai đoạn {i}?") for i in range(ATTEMPT_CAP + 1)])
        first = self.run_feedback(pair, "first")
        second = self.run_feedback(pair, "second", prior=first["checkpoint_sha256"])
        for result in (first, second):
            self.assertEqual(result["status"], "BUDGET_EXHAUSTED")
            self.assertEqual(result["eligible"], ATTEMPT_CAP + 1)
            self.assertEqual(result["candidate"], ATTEMPT_CAP)
            self.assertEqual(result["executed"], ATTEMPT_CAP)
            self.assertEqual(result["attempts_remaining"], 0)
            self.assertEqual(result["re_tested"], 0)

    @pytest.mark.usefixtures("model_research_stop")
    def test_new_report_reuses_existing_task_and_admits_new_task(self):
        first_pair = inputs([failure()])
        old_id = self.task(first_pair)["task_id"]
        first = self.run_feedback(first_pair, "first")
        old_entry = self.entry(old_id)

        next_shas = {**SHAS, "event_sha": "d" * 40}
        next_pair = inputs([failure(), failure("Huế có những di tích lịch sử nào?")], next_shas)
        second = self.run_feedback(next_pair, "second", prior=first["checkpoint_sha256"], shas=next_shas)
        self.assertEqual(second["candidate"], 2)
        self.assertEqual(second["executed"], 2)
        self.assertEqual(self.entry(old_id), old_entry)
        new_id, = [row["task_id"] for row in second["outcomes"] if row["task_id"] != old_id]
        self.assertEqual(self.entry(new_id)["task"]["provenance"]["event_sha"], next_shas["event_sha"])

    @pytest.mark.usefixtures("model_research_stop")
    def test_scope_change_does_not_reuse_prior_completion_or_spend_budget(self):
        from selfqa_feedback_loop import validate_retained_plan
        from knowledge_recognition import recognize
        eid = recognize(QUESTION)["entities"][0]["entity_id"]
        def scoped_failure(topic):
            row = failure()
            row["quality_feedback"]["missing_scopes"] = [
                {"entity_id": eid, "topic_id": topic, "state": "MISSING"}]
            return row
        pair = inputs([scoped_failure("topic:09")])
        original = self.task(pair)
        self.assertEqual(original["required_claim_scopes"],
                         [{"entity_id": eid, "topic_id": "topic:09"}])
        changed = inputs([scoped_failure("topic:12")])
        self.assertEqual(original["task_id"], self.task(changed)["task_id"])
        first = self.run_feedback(pair, "first")
        raw = self.checkpoint.read_bytes()
        with self.assertRaisesRegex(ValueError, "Retained research scope changed"):
            self.run_feedback(changed, "changed", prior=first["checkpoint_sha256"])
        self.assertEqual(self.checkpoint.read_bytes(), raw)
        validate_retained_plan(original, original)

    @pytest.mark.usefixtures("model_research_stop")
    def test_interrupted_attempt_does_not_reset_budget(self):
        pair = inputs([failure()])
        task_id = self.task(pair)["task_id"]
        with patch("selfqa_feedback_loop.collect", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.run_feedback(pair, "first")
        checkpoint = digest(self.checkpoint.read_bytes())
        first = self.run_feedback(pair, "first", prior=checkpoint)
        self.assertEqual(first["attempts_remaining"], ATTEMPT_CAP - 1)
        self.assertEqual(first["executed"], 0)
        second = self.run_feedback(pair, "second", prior=first["checkpoint_sha256"])
        self.assertEqual(second["executed"], 1)
        self.assertEqual(self.entry(task_id)["attempts"], 2)


def test_overlapping_offline_cycles_restore_network_only_after_last_exit():
    import socket
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from selfqa_feedback_loop import offline

    # A sentinel ensures this test cannot resolve a real hostname even on failure.
    entered, resume = Event(), Event()

    def second_cycle():
        with offline():
            entered.set()
            assert resume.wait(5)
            with unittest.TestCase().assertRaisesRegex(OSError, "Self-QA"):
                socket.getaddrinfo("example.invalid", 80)

    with patch.object(socket, "getaddrinfo", return_value=[]) as resolver:
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                with offline():
                    future = pool.submit(second_cycle)
                    assert entered.wait(5)
            finally:
                resume.set()
            future.result(timeout=5)
        resolver.assert_not_called()
        assert socket.getaddrinfo is resolver
