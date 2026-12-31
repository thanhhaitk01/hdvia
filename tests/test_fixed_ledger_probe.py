"""No DB credentials, provider calls, or real records are needed for these checks."""
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

from campaign_rollover import MAX_CASES, plan, step, valid_step
from fixed_ledger_probe import probe, stable_cases, summary, valid_summary
from knowledge_layer import knowledge_read_scope, load_typed_claims, request_knowledge_diagnostic
from qa.frozen_answer_scope import live_probe_scope, matches_review_evidence, review_claims
from test_adaptive_training_engine import claim


@contextmanager
def scoped(rows):
    env = {"VERCEL_ENV": "production", "HDVIA_PRODUCTION_LEDGER_READ": "1"}
    values = tuple(json.dumps(row) for row in rows)
    with patch.dict(os.environ, env), patch("production_knowledge_reader.production_snapshot",
                                           return_value=values) as reader, knowledge_read_scope():
        load_typed_claims()
        yield reader


class FixedProbeTests(TestCase):
    def test_no_ambient_reader_or_duplicate_claims(self):
        with self.assertRaises(RuntimeError), live_probe_scope():
            pass
        row = claim(1, "fixture")
        with scoped([row, row]), self.assertRaises(RuntimeError), live_probe_scope():
            pass

    def test_same_view_only_and_no_self_certification(self):
        row = claim(1, "fixture")
        evidence = dict(entity_id="fixture", subject="fixture", claim_key="topic:18",
                        fact=row["value"], source_urls=row["sources"],
                        claim_revisions=[{"knowledge_id": "fixture:1", "revision": 1}])
        now = datetime.now(timezone.utc)
        with scoped([row, claim(2, "draft", approved=False)]) as reader:
            self.assertEqual(review_claims(), {})
            with live_probe_scope():
                self.assertEqual(list(review_claims()), ["fixture:1"])
                self.assertTrue(matches_review_evidence(evidence, instant=now))
                for change in (dict(fact="Unreviewed"), dict(source_urls=[]),
                               dict(claim_revisions=[dict(knowledge_id="fixture:1", revision=2)])):
                    self.assertFalse(matches_review_evidence({**evidence, **change}, instant=now))
                with self.assertRaises(RuntimeError), live_probe_scope():
                    pass
            self.assertEqual(review_claims(), {})
            reader.assert_called_once()

    def test_catalog_and_payload_are_closed(self):
        self.assertEqual(len(stable_cases()), 136)
        answer = Mock()
        r = probe(answer=answer, seed="0", admitted=lambda: False)
        self.assertEqual(r, summary("BUDGET_SKIPPED"))
        answer.assert_not_called()
        answer.return_value = {"ok": True, "answer": "private"}
        self.assertEqual(probe(answer=answer, seed="0", admitted=lambda: True),
                         summary("READER_UNCONFIRMED"))
        answer.assert_called_once_with(stable_cases()[0][1])
        self.assertFalse(valid_summary({**r, "answer": "private"}))
        self.assertFalse(valid_summary({**r, "release_authorized": True}))
        self.assertFalse(valid_summary({**r, "outcome": "private"}))

    def test_step_budget_and_non_voting_side_result(self):
        rows = [claim(i, f"fixture:{i}") for i in range(16)]
        sha = "a" * 40
        args = dict(sha=sha, expected_sha=sha, approved_rows=rows, enabled=lambda: True)
        page = plan(**args, cursor=0)
        ids = [c["case_id"] for c in page["cases"][:MAX_CASES]]
        snap = page["snapshot_sha256"]
        with scoped(rows) as reader:
            answer = Mock(return_value={"ok": True, "data_status": "UNKNOWN",
                                        "knowledge_input_diagnostics": request_knowledge_diagnostic()})
            args.update(answer=answer, snapshot=snap)
            self.assertFalse(step(**args, case_ids=ids, fixed_probe=True)["ok"])
            self.assertFalse(step(**args, case_ids=ids[:1], fixed_probe=1)["ok"])
            answer.assert_not_called()
            ids = ids[:7]
            result = step(**args, case_ids=ids, fixed_probe=True)
            self.assertEqual(answer.call_count, 8)
            self.assertTrue(valid_step(result, sha, snap, ids))
            self.assertEqual(result["evaluated"], 7)
            self.assertFalse(valid_step({**result, "fixed_qa":{"raw":"private"}}, sha, snap, ids))
            self.assertEqual(result.pop("fixed_qa"), summary("MISSING"))
            self.assertEqual(result, step(**args, case_ids=ids))
            reader.assert_called_once()
