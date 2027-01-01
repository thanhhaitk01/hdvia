"""Train/evaluate only on separately reviewed local JSONL files.

The CLI does not acquire evidence or assign labels. Each row must already
come from an independent review, with explicit claim status and flags.
"""
import argparse
import json
from pathlib import Path

from . import metacognition as m
from ._checkpoint import load_checkpoint

MAX_LINE = 64 * 1024


def read_cases(path):
    rows = []
    with Path(path).open("rb") as f:
        while raw := f.readline(MAX_LINE + 1):
            if len(raw) > MAX_LINE or len(rows) >= m.MAX_ROWS:
                raise ValueError("Oversized evidence dataset")
            row = json.loads(raw)
            if not isinstance(row, dict) or set(row) != {"id", "group", "target", "observation"}:
                raise ValueError("Invalid case schema")
            obs = row["observation"]
            if not isinstance(obs, dict) or set(obs) != {
                "question", "claims", "scope_ok", "retrieval_ok", "rights_ok"
            }:
                raise ValueError("All upstream review flags are required")
            claims = obs["claims"]
            if not isinstance(claims, list) or not 1 <= len(claims) <= 128:
                raise ValueError("Invalid claims")
            if any(not isinstance(c, dict) or set(c) != {
                "status", "independent_sources", "dynamic", "fresh"
            } for c in claims):
                raise ValueError("Incomplete claim review")
            obs = dict(obs, claims=tuple(m.Claim(**c) for c in claims))
            case = m.Case(row["id"], row["group"], m.Observation(**obs), row["target"])
            m.guard(case.observation)
            rows.append(case)
    if not rows:
        raise ValueError("Empty evidence dataset")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--train", required=True, type=Path)
    parser.add_argument("--calibration", required=True, type=Path)
    parser.add_argument("--test", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--epochs", type=int, default=100)
    args = parser.parse_args()
    base = load_checkpoint(args.base)
    training, calibration, test = (read_cases(p) for p in (args.train, args.calibration, args.test))
    candidate = m.fit(base, training, calibration, epochs=args.epochs)
    report = m.evaluate(base, candidate, test)
    m.save_candidate(candidate, args.out)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
