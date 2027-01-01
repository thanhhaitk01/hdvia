"""Offline metacognition invariants; synthetic tests are not evidence accuracy."""
import importlib.util
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import hdvia_neural as nn
from hdvia_neural._checkpoint import checksum
from hdvia_neural.example import examples


class Metacognition(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("hdvia_neural.metacognition"),
                             "missing additive metacognition head")
        from hdvia_neural import metacognition as m
        self.m = m

    def test_hard_guard(self):
        m = self.m
        good = m.Observation("Giới thiệu di sản", (m.Claim("SUPPORTED", 2),), rights_ok=True, scope_ok=True, retrieval_ok=True)
        self.assertIsNone(m.guard(good))
        for obs, expected in [
            (replace(good, rights_ok=False), "HOLD_RIGHTS"),
            (replace(good, retrieval_ok=False), "RETRY_RETRIEVAL"),
            (replace(good, scope_ok=False), "CLARIFY_SCOPE"),
            (replace(good, claims=(m.Claim("CONFLICT", 2),)), "CHECK_CONFLICT"),
            (replace(good, claims=(m.Claim("SUPPORTED", 2, True, False),)), "REFRESH_DYNAMIC"),
            (replace(good, claims=(m.Claim("MISSING", 0),)), "RESEARCH_MISSING"),
            (replace(good, claims=(m.Claim("SUPPORTED", 0),)), "RESEARCH_MISSING"),
        ]:
            self.assertEqual(m.guard(obs), expected)
            decision = m.decide(obs, {a: float(a == "READY_REVIEW") for a in m.ACTIONS}, .8)
            self.assertEqual(decision["action"], expected)
            self.assertFalse(decision["release_authorized"])
        self.assertEqual(m.decide(good, {a: 1/len(m.ACTIONS) for a in m.ACTIONS}, .8)["action"],
                         "ABSTAIN")
        self.assertEqual(m.decide(good, {a: float(a == "READY_REVIEW") for a in m.ACTIONS},
                                  None)["action"], "ABSTAIN")

    def test_invalid_inputs(self):
        m = self.m
        for obs in [
            m.Observation("valid question", ()),
            m.Observation("valid question", (m.Claim("UNVERIFIED_INPUT", 1),)),
            m.Observation("valid question", (m.Claim("SUPPORTED", True),)),
            m.Observation("valid question", (m.Claim("SUPPORTED", 1),), rights_ok="yes"),
        ]:
            with self.assertRaises(ValueError):
                m.guard(obs)
        with self.assertRaises(ValueError):
            m.decide(m.Observation("valid question", (m.Claim("SUPPORTED", 1),)),
                     {a: float("nan") for a in m.ACTIONS}, .8)

    def test_review_file_requires_explicit_flags(self):
        from hdvia_neural.metacognition_cli import read_cases
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.training.jsonl"
            row = {"id": "1", "group": "1", "target": "READY_REVIEW",
                   "observation": {"question": "Sample question", "scope_ok": True,
                                   "retrieval_ok": True, "rights_ok": True,
                                   "claims": [{"status": "SUPPORTED", "independent_sources": 1,
                                               "dynamic": False, "fresh": False}]}}
            path.write_text(json.dumps(row) + "\n")
            self.assertIsNone(self.m.guard(read_cases(path)[0].observation))
            del row["observation"]["rights_ok"]
            path.write_text(json.dumps(row) + "\n")
            with self.assertRaises(ValueError):
                read_cases(path)

    def test_calibration_hold(self):
        m = self.m
        scores = np.zeros((8, len(m.ACTIONS)))
        scores[:, m.ACTIONS.index("READY_REVIEW")] = 8
        labels = np.array([m.ACTIONS.index("RESEARCH_MISSING")] * 8)
        _, threshold = m.calibrate(scores, labels)
        self.assertIsNone(threshold)

    def test_training_frozen_base_and_split_integrity(self):
        m = self.m
        with TemporaryDirectory() as tmp:
            rows = list(examples())
            train, dev, test = ([r for r in rows if r["split"] == s] for s in ("train", "validation", "test"))
            nn.train(train, dev, Path(tmp), epochs=5)
            base = nn.load_checkpoint(Path(tmp) / "best.npz")
            before = checksum(base.arrays, base.meta)
            before_scores = nn.evaluate(base, test)
            splits = [m.synthetic_cases(s, 16) for s in ("train", "cal", "test")]
            self.assertGreater(len(splits[0]), 100)
            candidate = m.fit(base, splits[0], splits[1], epochs=100)
            report = m.evaluate(base, candidate, splits[2])
            self.assertEqual(report["cases"], len(splits[2]))
            self.assertEqual(report["unsafe_ready"], 0)
            self.assertGreater(report["raw_accuracy"], .75)
            self.assertGreater(report["guarded_accuracy"], .85)
            self.assertEqual(before, checksum(base.arrays, base.meta))
            self.assertEqual(before_scores, nn.evaluate(base, test))
            self.assertFalse(report["release_authorized"])
            self.assertFalse(report["acceptance_credit"])
            for bad in [
                replace(splits[1][0], id=splits[0][0].id),
                replace(splits[1][0], group=splits[0][0].group),
                replace(splits[1][0], observation=splits[0][0].observation),
            ]:
                with self.assertRaises(ValueError):
                    m.fit(base, splits[0], [bad, *splits[1][1:]], epochs=1)
            with self.assertRaises(ValueError):
                m.evaluate(base, candidate, splits[0])
            path = Path(tmp) / "meta.training.json"
            m.save_candidate(candidate, path)
            restored = m.load_candidate(path, base)
            self.assertEqual(report, m.evaluate(base, restored, splits[2]))
            with self.assertRaises(FileExistsError):
                m.save_candidate(candidate, path)
            base.arrays["W"][0, 0] += 1
            with self.assertRaises(ValueError):
                m.evaluate(base, candidate, splits[2])
            with self.assertRaises(ValueError):
                m.load_candidate(path, base)


if __name__ == "__main__":
    unittest.main()
