"""Offline synthetic checks for learning mechanics, never an acceptance suite."""

import importlib.util
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import hdvia_neural as nn


def examples(split, heads=None, repeats=3):
    rows = []
    for head in heads or nn.HEADS:
        for label, phrase, color in (
            ("ROUTE", "tuyến đường quãng đường di chuyển", [180, 50, 40]),
            ("WEATHER", "thời tiết dự báo mưa nắng", [40, 50, 180]),
        ):
            for i in range(repeats):
                key = f"{head}-{label}-{split}-{i}"
                row = {"head": head, "label": label, "id": key, "group": key}
                if head == "vision":
                    row["pixels"] = [channel + i + 8 * split for channel in color * 64]
                else:
                    row["text"] = f"{phrase} {head} mã {split} ví dụ {i}"
                rows.append(row)
    return rows


@unittest.skipUnless(importlib.util.find_spec("numpy"), "optional offline NumPy")
class Training(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.train = examples(0)
        self.dev = examples(1, repeats=1)
        self.test = examples(2, repeats=1)

    def test_train_and_independent_evaluation(self):
        self.assertEqual(len(nn.HEADS), 6)
        report = nn.train(self.train, self.dev, self.path, epochs=20)
        model = nn.load_checkpoint(self.path / "best.npz")
        scores = nn.evaluate(model, self.test)
        self.assertEqual(set(scores["by_head"]), set(nn.HEADS))
        self.assertEqual(scores["passed"], len(self.test))
        self.assertLess(scores["loss"], report["initial_validation"]["loss"])
        self.assertFalse(report["release_authorized"])
        self.assertGreater(report["parameters"], 0)
        self.assertEqual(report["epochs_completed"], 20)
        json.dumps(report, allow_nan=False)
        for row in self.test:
            result = nn.predict(model, row["head"], text=row.get("text"), pixels=row.get("pixels"))
            self.assertEqual(result["label"], row["label"])
            self.assertGreater(result["confidence"], 0.5)
            self.assertTrue(result["advisory_only"])
        for split in (self.train, self.dev):
            with self.assertRaises(ValueError):
                nn.evaluate(model, split)

    def test_split_integrity(self):
        for change in (
            {"id": self.train[0]["id"]},
            {"group": self.train[0]["group"]},
            {"text": self.train[0]["text"].upper() + " ?!"},
            {"label": "unknown"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                nn.train(self.train, [{**self.dev[0], **change}, *self.dev[1:]], self.path)
        self.assertFalse((self.path / "latest.npz").exists())

    def test_invalid_examples_fail_before_checkpoint(self):
        for change in (
            {"label": ""},
            {"head": "unknown"},
            {"group": " "},
            {"text": ""},
            {"text": "?"},
            {"text": "1" * 4097},
            {"pixels": [0] * 192},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                nn.train([{**self.train[0], **change}, *self.train[1:]], self.dev, self.path)
        for bad in ([2] * 191, [-1] * 192, [256] * 192, [True] * 192, [float("nan")] * 192):
            with self.assertRaises(ValueError):
                nn.train([*self.train[:-1], {**self.train[-1], "pixels": bad}], self.dev, self.path)
        with self.assertRaises(ValueError):
            nn.train([*self.train, self.train[0]], self.dev, self.path)
        with self.assertRaises(ValueError):
            nn.train([r for r in self.train if r["label"] == "ROUTE"], self.dev, self.path)

    def test_resume_and_no_overwrite(self):
        import numpy as np

        full = self.path / "full"
        nn.train(self.train, self.dev, self.path, epochs=2)
        digest = (self.path / "latest.npz").read_bytes()
        with self.assertRaises(FileExistsError):
            nn.train(self.train, self.dev, self.path, epochs=4)
        with self.assertRaises(ValueError):
            nn.train(
                [{**self.train[0], "text": "abc"}, *self.train[1:]],
                self.dev,
                self.path,
                epochs=4,
                resume=True,
            )
        self.assertEqual(digest, (self.path / "latest.npz").read_bytes())
        nn.train(self.train, self.dev, self.path, epochs=4, resume=True)
        nn.train(self.train, self.dev, full, epochs=4)
        for name in ("best.npz", "latest.npz"):
            with (
                np.load(self.path / name, allow_pickle=False) as resumed,
                np.load(full / name, allow_pickle=False) as fresh,
            ):
                self.assertEqual(set(resumed.files), set(fresh.files))
                for k in resumed.files:
                    np.testing.assert_array_equal(resumed[k], fresh[k])

    def test_reject_modified_weights(self):
        import numpy as np

        nn.train(self.train, self.dev, self.path, epochs=1)
        path = self.path / "latest.npz"
        with np.load(path, allow_pickle=False) as arrays:
            data = dict(arrays)
        weight = next(v for v in data.values() if v.dtype.kind == "f")
        for bad in (123.0, float("nan")):
            weight.flat[0] = bad
            np.savez(path, **data)
            with self.assertRaises(ValueError):
                nn.load_checkpoint(path)

    def test_deadline_resume_and_advice_only(self):
        report = nn.train(self.train, self.dev, self.path, epochs=3, max_seconds=1e-9)
        self.assertEqual(report["stop_reason"], "deadline")
        self.assertEqual(report["epochs_completed"], 0)
        self.assertFalse(report["release_authorized"])
        (self.path / "best.npz").unlink()
        resumed = nn.train(self.train, self.dev, self.path, epochs=3, resume=True)
        self.assertEqual(resumed["epochs_completed"], 3)
        self.assertTrue((self.path / "best.npz").exists())

    def test_warm_start_keeps_old_weights_and_blocks_old_data_in_evaluation(self):
        import numpy as np

        nn.train(self.train, self.dev, self.path, epochs=4)
        parent = self.path / "best.npz"
        original = parent.read_bytes()
        dest = self.path / "next"
        report = nn.train(
            examples(3), examples(4), dest, epochs=2, max_seconds=1e-9, initial_checkpoint=parent
        )
        self.assertEqual(report["epochs_completed"], 0)
        newer = nn.load_checkpoint(dest / "latest.npz")
        older = nn.load_checkpoint(parent)
        for key, value in older.arrays.items():
            np.testing.assert_array_equal(newer.arrays[key], value)
        nn.train(examples(3), examples(4), dest, epochs=2, resume=True)
        best = nn.load_checkpoint(dest / "best.npz")
        self.assertEqual(parent.read_bytes(), original)
        self.assertEqual(
            nn.evaluate(older, self.test)["suite_digest"],
            nn.evaluate(best, self.test)["suite_digest"],
        )
        for rows in (self.train, self.dev, examples(3), examples(4)):
            with self.assertRaises(ValueError):
                nn.evaluate(best, rows)
        for tr, dv in (
            (self.dev, examples(3)),
            (examples(3), self.train),
            (examples(0, ["routing"]), examples(1, ["routing"])),
        ):
            with self.assertRaises(ValueError):
                nn.train(tr, dv, self.path / "bad", initial_checkpoint=parent, epochs=1)

    def test_stale_best_is_recovered_only_from_matching_latest(self):
        nn.train(self.train, self.dev, self.path, epochs=1)
        stale = (self.path / "best.npz").read_bytes()
        nn.train(self.train, self.dev, self.path, epochs=4, resume=True)
        (self.path / "best.npz").write_bytes(stale)
        r = nn.train(self.train, self.dev, self.path, epochs=4, resume=True)
        self.assertEqual(r["best_epoch"], 4)
        second = self.path / "alternate"
        nn.train(self.train, self.dev, second, epochs=1, seed=100)
        (self.path / "best.npz").write_bytes((second / "best.npz").read_bytes())
        with self.assertRaises(ValueError):
            nn.train(self.train, self.dev, self.path, epochs=5, resume=True)

    def test_no_progress_stops_early_and_preserves_better_snapshot(self):
        import numpy as np

        train = examples(0, ["routing"])
        dev = [
            {**row, "label": "ROUTE" if row["label"] == "WEATHER" else "WEATHER"}
            for row in examples(1, ["routing"])
        ]
        report = nn.train(train, dev, self.path, epochs=30, patience=2)
        self.assertEqual(report["stop_reason"], "early_stopping")
        self.assertLess(report["best_epoch"], report["epochs_completed"])
        best = nn.load_checkpoint(self.path / "best.npz")
        latest = nn.load_checkpoint(self.path / "latest.npz")
        self.assertEqual(best.meta["epoch"], report["best_epoch"])
        self.assertFalse(np.array_equal(best.arrays["W"], latest.arrays["W"]))

    def test_declared_split_cannot_silently_change(self):
        with self.assertRaises(ValueError):
            nn.train([{**self.train[0], "split": "test"}, *self.train[1:]], self.dev, self.path)

    def test_demo_export_has_separate_splits(self):
        from hdvia_neural.example import examples as demo

        rows = list(demo())
        self.assertTrue(all(row["source"] == "synthetic" for row in rows))
        train, valid, test = (
            [r for r in rows if r["split"] == key] for key in ("train", "validation", "test")
        )
        nn.train(train, valid, self.path, epochs=1)
        result = nn.evaluate(nn.load_checkpoint(self.path / "best.npz"), test)
        self.assertEqual(set(result["by_head"]), set(nn.HEADS))
        self.assertEqual(result["cases"], len(test))

    def test_subset_and_invalid_backend(self):
        train = examples(0, ["routing"])
        dev = examples(1, ["routing"])
        with self.assertRaises(ValueError):
            nn.train(train, dev, self.path, backend="invented")
        with mock.patch.dict("sys.modules", {"cupy": None}), self.assertRaises(RuntimeError):
            nn.train(train, dev, self.path, backend="cuda")
        nn.train(train, dev, self.path, epochs=2)
        model = nn.load_checkpoint(self.path / "best.npz")
        with self.assertRaises(ValueError):
            nn.predict(model, "language", text="xin chào")
        with self.assertRaises(ValueError):
            nn.predict(model, "routing", text="")


if __name__ == "__main__":
    unittest.main()
