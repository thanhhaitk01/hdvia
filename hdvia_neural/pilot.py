"""Offline training admission, local resources and a separate test receipt.

No database connection, rental, deployment, automatic retraining or web import.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import unicodedata

from . import HEADS, evaluate, load_checkpoint, train
from ._data import normalized, MAX_SAMPLES

_MAX_BYTES = 64 * 1024**2
# Two checkpoints plus the largest in-flight atomic replacement and a receipt.
_RESERVE = 100 * 1024**2
_FIELDS = {"id", "group", "head", "label", "split", "source"}
_PRIVATE = re.compile(r"@|https?://|(?:\d[ .-]?){9}|(?:password|token|secret|api[-_ ]?key)\s*[:=]", re.I)


def authorize(backend, seconds, budget):
    """Use integer billing units. Supply up-to-date remaining costs on every invocation."""
    if type(seconds) is not int or not 1 <= seconds <= 31 * 86400:
        raise ValueError("Invalid time allowance")
    if backend == "cpu" and budget is None:
        return 0
    numbers = {"month_limit", "reserved", "spent", "fixed_fees", "hourly",
               "billing_seconds", "shutdown_seconds"}
    if (backend != "cuda" or not isinstance(budget, dict)
            or set(budget) != numbers | {"benchmarked", "provider_stop"}
            or budget["benchmarked"] is not True or budget["provider_stop"] is not True
            or any(type(budget[k]) is not int or budget[k] < 0 for k in numbers)
            or not budget["hourly"] or not budget["billing_seconds"]
            or not budget["shutdown_seconds"]):
        raise ValueError("A benchmark, external shutdown and complete billing terms are required")
    step = budget["billing_seconds"]
    billable = ((seconds + budget["shutdown_seconds"] + step - 1) // step) * step
    charge = (billable * budget["hourly"] + 3599) // 3600
    if charge + budget["reserved"] + budget["spent"] + budget["fixed_fees"] > budget["month_limit"]:
        raise ValueError("Insufficient monthly budget")
    return charge


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate field")
    return obj


def ingest(path, approved_digest=None):
    """Only synthetic or operator-reviewed, rights-cleared, deidentified examples."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size > _MAX_BYTES:
        raise ValueError("Expected a local file within the input budget")
    partitions = {"train": [], "validation": [], "test": []}
    source = None
    keys, ids, values = {}, set(), set()
    digest = sha256()
    size = 0
    with path.open("rb") as data:
        for line in data:
            size += len(line)
            if size > _MAX_BYTES or len(line) > 32768:
                raise ValueError("Input exceeds budget")
            digest.update(line)
            row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
            if not isinstance(row, dict) or row.get("head") not in HEADS:
                raise ValueError("Unrecognized sample type")
            head = row["head"]
            fields = _FIELDS | ({"pixels"} if head == "vision" else {"text"})
            if (set(row) != fields or any(not isinstance(row[k], str) or not row[k].strip()
                                           or _PRIVATE.search(row[k]) for k in fields - {"pixels"})
                    or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,79}", row["label"])):
                raise ValueError("Invalid fields or possible private data")
            source = source or row["source"]
            part = row["split"]
            if (row["source"] != source or source not in ("synthetic", "reviewed")
                    or part not in partitions or len(partitions[part]) >= MAX_SAMPLES):
                raise ValueError("Invalid source or split")
            sid, group = (unicodedata.normalize("NFC", row[k].strip()) for k in ("id", "group"))
            value = normalized(head, row.get("text"), row.get("pixels"))
            if (sid in ids or (head, value) in values or len(sid) > 256 or len(group) > 256
                    or keys.setdefault(("group", group), part) != part
                    or keys.setdefault(("value", value), part) != part):
                raise ValueError("Duplicate or overlap across splits")
            ids.add(sid)
            values.add((head, value))
            partitions[part].append(row)
    if source == "reviewed" and digest.hexdigest() != approved_digest:
        raise ValueError("Supply the independently approved training file digest")
    labels = [{(r["head"], r["label"]) for r in split} for split in partitions.values()]
    if not labels[0] or any(items != labels[0] for items in labels[1:]):
        raise ValueError("All classes need independent train, validation and test examples")
    return partitions, source, digest.hexdigest()


def execute(path, directory, *, backend="cpu", seconds=60, epochs=10, budget=None,
            approved_digest=None, resume=False, initial_checkpoint=None):
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV") in ("preview","production"):
        raise ValueError("Use an isolated training machine")
    charge = authorize(backend, seconds, budget)
    output = Path(directory)
    if output.is_symlink() or not output.parent.is_dir():
        raise ValueError("Expected an isolated local output directory")
    if shutil.disk_usage(output.parent).free < _RESERVE:
        raise ValueError("Insufficient local checkpoint space")
    partitions, source, fingerprint = ingest(path, approved_digest)
    if backend == "cuda" and source == "synthetic":
        raise ValueError("The demonstration runs on CPU")
    ticket = output / "receipt.training.json"
    if (resume and not output.is_dir()) or (not resume and output.exists()) or ticket.exists():
        raise FileExistsError("Use a new output folder or resume an interrupted run")
    if not resume:
        output.mkdir(mode=0o700)
    spec = output / "input.training.json"
    identity = {"sha256": fingerprint, "source": source, "backend": backend}
    if resume:
        if json.loads(spec.read_text()) != identity:
            raise ValueError("Input changed since interruption")
    else:
        with spec.open("x") as f:
            json.dump(identity, f)
    report = train(partitions["train"], partitions["validation"], output,
                   epochs=epochs, backend=backend, max_seconds=seconds, resume=resume,
                   initial_checkpoint=initial_checkpoint)
    result = {**identity, "training": report, "evaluation": None,
              "estimated_compute_units": charge, "database_write_bytes": 0,
              "publication_authorized": False, "release_authorized": False}
    if report["stop_reason"] != "deadline":
        best = load_checkpoint(output / "best.npz")
        result["evaluation"] = evaluate(best, partitions["test"])
        with ticket.open("x") as f:
            json.dump(result, f, sort_keys=True, allow_nan=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--backend", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--budget", type=Path)
    parser.add_argument("--approved-digest")
    run = parser.add_mutually_exclusive_group()
    run.add_argument("--resume", action="store_true")
    run.add_argument("--initial-checkpoint", type=Path)
    args = vars(parser.parse_args())
    if args["budget"]:
        args["budget"] = json.loads(args["budget"].read_text(), object_pairs_hook=_unique)
    print(json.dumps(execute(**args), allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
