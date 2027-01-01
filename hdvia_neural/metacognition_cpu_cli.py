"""Upgrade a private compatible adapter, then compare on one new held-out set.

No external provider, data source, production operation or scheduler is used.
"""
import argparse
import json
from pathlib import Path
from time import perf_counter

from . import metacognition as m, metacognition_cpu as cpu
from ._checkpoint import checksum, load_checkpoint
from .metacognition_cli import read_cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--synthetic", action="store_true")
    for name in ("train", "calibration", "test"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--epochs", type=int, default=100)
    args = parser.parse_args()
    paths = (args.train, args.calibration, args.test)
    if args.synthetic and any(paths) or not args.synthetic and not all(paths):
        parser.error("Use either --synthetic or three reviewed split files")
    base = load_checkpoint(args.base)
    prior = m.load_candidate(args.prior, base)
    frozen = checksum(base.arrays, base.meta)
    old = args.prior.read_bytes()
    if args.synthetic:
        train, cal, test = [cpu.challenge_cases(s, 128 if s == "train" else 64)
                            for s in ("train", "cal", "test")]
    else:
        train, cal, test = (read_cases(p) for p in paths)
    if args.out.exists():
        raise FileExistsError("Fresh private run directory required")
    start = perf_counter()
    candidates = cpu.upgrade(base, prior, train, cal, epochs=args.epochs)
    elapsed = perf_counter() - start
    before = m.evaluate(base, prior, test)
    after = cpu.score(base, candidates, test)
    if checksum(base.arrays, base.meta) != frozen or args.prior.read_bytes() != old:
        raise ValueError("Inherited snapshot changed")
    args.out.mkdir(mode=0o700, parents=False, exist_ok=False)
    for n, candidate in enumerate(candidates, 1):
        m.save_candidate(candidate, args.out / f"member-{n}.training.json")
    report = {
        "scope": "OFFLINE_SHADOW_ONLY", "synthetic": args.synthetic,
        "seconds": elapsed, "epochs_per_member": args.epochs,
        "train_cases": len(train), "calibration_cases": len(cal), "test_cases": len(test),
        "base_unchanged": True, "prior_unchanged": True, "before": before, "after": after,
        "acceptance_credit": False, "release_authorized": False,
    }
    output = json.dumps(report, indent=2, allow_nan=False)
    with (args.out / "report.training.json").open("x") as f:
        f.write(output + "\n")
    print(output)


if __name__ == "__main__":
    main()
