"""Smoke and invariants for CPU upgrading and existing HDVIA QA connection."""
import importlib.util
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import hdvia_neural as nn
from hdvia_neural import metacognition as m
from hdvia_neural._checkpoint import checksum
from hdvia_neural.example import examples
from self_evaluation_engine import SelfEvaluationEngine


def result():
    return {"data_status": "VERIFIED", "cognition": {
        "action": "LOOKUP", "coverage": [{"entity_id": "poi:fixture",
        "topic_id": "topic:09", "status": "AVAILABLE", "fact_count": 1}],
        "total": 1, "complete": True, "fulfilled": 1},
        "knowledge_evidence": [{"entity_id": "poi:fixture", "claim_key": "topic:09",
            "status": "VERIFIED", "fact": "Synthetic fixture.", "source":
            "HDVIA Verified Knowledge Warehouse", "claim_ids": ["fixture:1"],
            "claim_revisions": [{"knowledge_id": "fixture:1", "revision": 1}],
            "source_urls": ["https://example.org/fixture"]}]}


class CPUConnect(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("hdvia_neural.metacognition_cpu"))
        from hdvia_neural import metacognition_cpu as cpu
        self.cpu = cpu

    def test_warm_start_and_fresh_history(self):
        cpu = self.cpu
        with TemporaryDirectory() as tmp:
            rows = list(examples())
            train, dev, test = ([r for r in rows if r["split"] == s]
                                for s in ("train", "validation", "test"))
            nn.train(train, dev, Path(tmp), epochs=5)
            base = nn.load_checkpoint(Path(tmp) / "best.npz")
            digest = checksum(base.arrays, base.meta)
            prior = m.fit(base, m.synthetic_cases("train"), m.synthetic_cases("cal"))
            snapshot = [w.copy() for w in prior.weights]
            train, cal, test = [cpu.challenge_cases(s, 24) for s in ("train", "cal", "test")]
            members = cpu.upgrade(base, prior, train, cal, epochs=60)
            self.assertEqual(len(members), 3)
            self.assertEqual(checksum(base.arrays, base.meta), digest)
            self.assertTrue(all((a == b).all() for a,b in zip(prior.weights,snapshot)))
            self.assertTrue(all(prior.seen <= x.seen for x in members))
            scored = cpu.score(base, members, test)
            self.assertEqual(scored["unsafe_ready"], 0)
            self.assertFalse(scored["release_authorized"])
            with self.assertRaises(ValueError):
                cpu.upgrade(base, prior, m.synthetic_cases("train"), cal, epochs=1)
            with self.assertRaises(ValueError):
                cpu.score(base, members, train)

            # Existing HDVIA self-evaluation and typed evidence review are
            # called, not replaced. No mutation or release rights.
            payload = result()
            before = deepcopy(payload)
            engine = SelfEvaluationEngine()
            baseline = engine.evaluate(payload)
            shadow = engine.evaluate_metacognition(
                payload, question="Sample historic claim", base=base, candidates=members,
                review={"rights_ok": True, "retrieval_ok": True, "scope_ok": True,
                        "dynamic": False, "fresh": False, "passed": True,
                        "source_families": {"poi:fixture|topic:09": 1}})
            self.assertEqual(payload, before)
            self.assertEqual(engine.evaluate(payload), baseline)
            self.assertEqual(shadow["existing_evaluation"], baseline)
            self.assertEqual(shadow["typed_status"], "TRACEABLE_SCOPE")
            self.assertFalse(shadow["publication_authorized"])
            self.assertFalse(shadow["dispatch_authorized"])
            self.assertFalse(shadow["acceptance_credit"])
            # Missing upstream rights never produces ready.
            withheld = engine.evaluate_metacognition(
                payload, question="Sample historic claim", base=base, candidates=members,
                review={})
            self.assertEqual(withheld["decision"]["action"], "HOLD_RIGHTS")

    def test_parallel_holds(self):
        cpu = self.cpu
        o = m.Observation("Illustrative question", (
            m.Claim("CONFLICT", 2), m.Claim("MISSING", 0, True, False)),
            scope_ok=False, retrieval_ok=False, rights_ok=False)
        self.assertEqual(cpu.review_plan(o), ("HOLD_RIGHTS", "CLARIFY_SCOPE",
            "RETRY_RETRIEVAL", "CHECK_CONFLICT", "REFRESH_DYNAMIC", "RESEARCH_MISSING"))


if __name__ == "__main__":
    unittest.main()
