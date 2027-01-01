"""Local, synthetic smoke run. No API, network, GPU, or production jobs.

python -m hdvia_neural.metacognition_demo /tmp/new-empty-run
"""
import argparse
import json
from pathlib import Path

from . import evaluate, load_checkpoint, train
from ._checkpoint import checksum
from .example import examples
from . import metacognition as m


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=False)
    rows = list(examples())
    train_rows, dev, test = ([r for r in rows if r["split"] == s]
                             for s in ("train", "validation", "test"))
    train(train_rows, dev, directory, epochs=20)
    base = load_checkpoint(directory / "best.npz")
    before = checksum(base.arrays, base.meta)
    baseline = evaluate(base, test)
    splits = [m.synthetic_cases(s, 32) for s in ("train", "cal", "test")]
    candidate = m.fit(base, splits[0], splits[1])
    m.save_candidate(candidate, directory / "metacognition.training.json")
    restored = m.load_candidate(directory / "metacognition.training.json", base)
    report = m.evaluate(base, restored, splits[2])
    report.update({
        "train_cases": len(splits[0]), "calibration_cases": len(splits[1]),
        "base_parameters": sum(a.size for a in base.arrays.values()),
        "base_checksum_unchanged": before == checksum(base.arrays, base.meta),
        "base_heldout_unchanged": baseline == evaluate(base, test),
        "base_heldout_cases": baseline["cases"],
        "base_heldout_passed": baseline["passed"],
        "synthetic_only": True,
    })
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
