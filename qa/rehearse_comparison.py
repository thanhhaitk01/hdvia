"""Rebuild the existing intent weights on CPU in a fresh private directory.

This command checks byte reproducibility first. It only runs the existing
synthetic recognition suites when the rebuilt and committed files match.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]


def _regression():
    from knowledge_recognition import recognize
    from province_data import PROVINCES_CURRENT
    from qa.evaluate_comparison import extra, samples

    names = [p["aliases"][0] for p in PROVINCES_CURRENT]
    results = []
    for label, group in (("samples", samples), ("extra", extra)):
        if len(group) != 20:
            raise ValueError("Unexpected synthetic regression layout")
        counts = [
            sum(
                recognize(frame.format(name, names[(index + 7) % len(names)]))[
                    "purpose"
                ]
                == "COMPARE"
                for index, name in enumerate(names)
            )
            for frame in group
        ]
        positive = len(names) * 10
        tp, fp = sum(counts[:10]), sum(counts[10:])
        results.append(
            {
                "name": label,
                "templates": len(group),
                "cases": positive * 2,
                "true_positives": tp,
                "false_positives": fp,
                "true_negatives": positive - fp,
                "false_negatives": positive - tp,
                "passed": tp + positive - fp,
            }
        )
    return results


def reproduce(output):
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV") in ("production", "preview"):
        raise ValueError("Run only in an offline training environment")
    dest = Path(output).resolve()
    if dest.is_relative_to(ROOT) or dest.exists() or not dest.parent.is_dir():
        raise ValueError("Choose a fresh output directory outside this project")
    if shutil.disk_usage(dest.parent).free < 64 * 1024**2:
        raise ValueError("Insufficient free space")
    from qa.train_comparison_100m import export, matrix, neg, pos

    cpp = ROOT / "qa" / "comparison_sgd.cpp"
    frozen = (ROOT / "comparison_weights.py").read_bytes()
    compiler = shutil.which("g++")
    if not compiler:
        raise RuntimeError("GNU C++ required to reproduce the native classifier")
    version = subprocess.check_output(
        [compiler, "--version"], timeout=10, text=True
    ).splitlines()[0]
    with TemporaryDirectory(dir=dest.parent, prefix=".hdvia-native-") as tmp:
        stage = Path(tmp)
        binary = stage / "train"
        started = monotonic()
        keys, matrix_text = matrix()
        subprocess.run(
            [compiler, "-O3", "-std=c++17", cpp, "-o", binary], check=True, timeout=60
        )
        value = subprocess.check_output(
            [binary], input=matrix_text, text=True, timeout=300
        )
        trained = export(keys, value).encode("utf-8")
        elapsed = monotonic() - started
        binary.unlink()
        if trained != frozen:
            raise ValueError(
                "Rebuilt coefficients differ. Review the source and compiler."
            )
        suites = _regression()
        inputs = [
            "qa/comparison_sgd.cpp",
            "qa/train_comparison_intent.py",
            "qa/train_comparison_100m.py",
            "qa/evaluate_comparison.py",
            "comparison_intent.py",
            "knowledge_recognition.py",
            "province_data.py",
        ]
        receipt = {
            "experiment": "comparison_intent_reproduction_v1",
            "source_sha256": {
                p: sha256((ROOT / p).read_bytes()).hexdigest() for p in inputs
            },
            "compiler": version,
            "python": sys.version.split()[0],
            "training_templates": len(pos) + len(neg),
            "synthetic_training_rows": int(matrix_text.splitlines()[0].split()[1]),
            "features": len(keys),
            "matrix_sha256": sha256(matrix_text.encode()).hexdigest(),
            "training_wall_seconds_including_compile": elapsed,
            "trained_sha256": sha256(trained).hexdigest(),
            "original_sha256": sha256(frozen).hexdigest(),
            "matches_original": True,
            "model_bytes": len(trained),
            "suites": suites,
            "external_compute_units": 0,
            "release_authorized": False,
            "publication_authorized": False,
            "separate_from_multitask_network": True,
        }
        (stage / "comparison_weights.py").write_bytes(trained)
        (stage / "comparison.training.json").write_text(
            json.dumps(receipt, allow_nan=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        stage.rename(dest)
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(reproduce(args.output), allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
