"""Offline training admission, local resources and a separate test receipt.

No database connection, rental, deployment, automatic retraining or web import.
"""

import argparse
import json
import re
import shutil
import unicodedata
from hashlib import sha256
from pathlib import Path
from time import monotonic

from . import HEADS, evaluate, load_checkpoint, train
from ._data import MAX_SAMPLES, normalized

_MAX_BYTES = 64 * 1024**2
# Two checkpoints plus the largest in-flight atomic replacement and a receipt.
_RESERVE = 100 * 1024**2
_FIELDS = {"id", "group", "head", "label", "split", "source"}
_PRIVATE = re.compile(
    r"@|https?://|(?:\d[ .-]?){9}|(?:password|token|secret|api[-_ ]?key)\s*[:=]",
    re.IGNORECASE,
)


def authorize(backend, seconds, budget):
    """Use integer billing units. Supply up-to-date remaining costs on every invocation."""
    if type(seconds) is not int or not 1 <= seconds <= 31 * 86400:
        raise ValueError("Invalid time allowance")
    if backend == "cpu" and budget is None:
        return 0
    numbers = {
        "month_limit",
        "reserved",
        "spent",
        "fixed_fees",
        "hourly",
        "billing_seconds",
        "shutdown_seconds",
    }
    if (
        backend != "cuda"
        or not isinstance(budget, dict)
        or set(budget) != numbers | {"benchmarked", "provider_stop"}
        or budget["benchmarked"] is not True
        or budget["provider_stop"] is not True
        or any(type(budget[k]) is not int or budget[k] < 0 for k in numbers)
        or not budget["hourly"]
        or not budget["billing_seconds"]
        or not budget["shutdown_seconds"]
    ):
        raise ValueError(
            "A benchmark, external shutdown and complete billing terms are required"
        )
    step = budget["billing_seconds"]
    billable = ((seconds + budget["shutdown_seconds"] + step - 1) // step) * step
    charge = (billable * budget["hourly"] + 3599) // 3600
    if (
        charge + budget["reserved"] + budget["spent"] + budget["fixed_fees"]
        > budget["month_limit"]
    ):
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
            if (
                set(row) != fields
                or any(
                    not isinstance(row[k], str)
                    or not row[k].strip()
                    or _PRIVATE.search(row[k])
                    for k in fields - {"pixels"}
                )
                or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,79}", row["label"])
            ):
                raise ValueError("Invalid fields or possible private data")
            source = source or row["source"]
            part = row["split"]
            if (
                row["source"] != source
                or source not in ("synthetic", "reviewed")
                or part not in partitions
                or len(partitions[part]) >= MAX_SAMPLES
            ):
                raise ValueError("Invalid source or split")
            sid, group = (
                unicodedata.normalize("NFC", row[k].strip()) for k in ("id", "group")
            )
            value = normalized(head, row.get("text"), row.get("pixels"))
            if (
                sid in ids
                or (head, value) in values
                or len(sid) > 256
                or len(group) > 256
                or keys.setdefault(("group", group), part) != part
                or keys.setdefault(("value", value), part) != part
            ):
                raise ValueError("Duplicate or overlap across splits")
            ids.add(sid)
            values.add((head, value))
            partitions[part].append(row)
    if source == "reviewed" and digest.hexdigest() != approved_digest:
        raise ValueError("Supply the independently approved training file digest")
    labels = [{(r["head"], r["label"]) for r in split} for split in partitions.values()]
    if not labels[0] or any(items != labels[0] for items in labels[1:]):
        raise ValueError(
            "All classes need independent train, validation and test examples"
        )
    return partitions, source, digest.hexdigest()


def execute(
    path,
    directory,
    *,
    backend="cpu",
    seconds=60,
    epochs=10,
    budget=None,
    approved_digest=None,
    resume=False,
    initial_checkpoint=None,
    quota_mib=256,
):
    """Train locally. Reviewed tests require a separate, one-time review command."""
    from ._campaign import (
        locked,
        read_json,
        reserve_cost,
        save_json,
        seal_splits,
        selected,
        space,
    )
    from .evolution import _remaining
    from .preflight import _audit, _local, _read

    started = monotonic()
    charge = authorize(backend, seconds, budget)
    if (
        type(epochs) is not int
        or not 1 <= epochs <= 10000
        or type(resume) is not bool
        or (resume and initial_checkpoint is not None)
    ):
        raise ValueError("Invalid epoch or resume request")
    deadline = started + seconds
    with locked(directory, quota_mib) as (output, quota):
        root = output.parent
        ticket = output / "receipt.training.json"
        if (
            (resume and not output.is_dir())
            or (not resume and output.exists())
            or ticket.exists()
        ):
            raise FileExistsError(
                "Use a new output folder or resume an interrupted run"
            )
        if shutil.disk_usage(root).free < _RESERVE:
            raise ValueError("Insufficient local checkpoint space")
        prior = space(root, quota, _RESERVE)
        if approved_digest is not None:
            partitions, source, fingerprint, _ = _read(
                None, False, path, approved_digest
            )
        else:
            partitions, source, fingerprint = ingest(_local(path))
        if backend == "cuda" and source == "synthetic":
            raise ValueError("The demonstration runs on CPU")
        spec = output / "input.training.json"
        identity = {
            "sha256": fingerprint,
            "source": source,
            "backend": backend,
            "target_epochs": epochs,
        }
        if resume:
            if read_json(spec) != identity:
                raise ValueError("Input or requested target changed since interruption")
            if not (output / "latest.npz").is_file():
                raise ValueError("Missing latest checkpoint")
        if source == "reviewed":
            _audit(partitions)
            if initial_checkpoint is not None:
                parent, _ = selected(initial_checkpoint, root)
                expected = {
                    h: sorted(
                        {r["label"] for r in partitions["train"] if r["head"] == h}
                    )
                    for h in HEADS
                }
                if parent.meta["labels"] != expected:
                    raise ValueError("Warm start requires identical heads and classes")
            seal_splits(root, partitions, fingerprint, quota, resume=resume)
            del partitions["test"]
        elif initial_checkpoint is not None:
            selected(initial_checkpoint, root, source="synthetic")
        _remaining(deadline)
        held = reserve_cost(root, budget, charge, seconds)
        if not resume:
            output.mkdir(mode=0o700)
            save_json(spec, identity)
        report = train(
            partitions["train"],
            partitions["validation"],
            output,
            epochs=epochs,
            backend=backend,
            max_seconds=_remaining(deadline),
            resume=resume,
            initial_checkpoint=initial_checkpoint,
        )
        result = {
            **identity,
            "training": report,
            "evaluation": None,
            "estimated_compute_units": charge,
            "local_cost_reservation": held,
            "database_write_bytes": 0,
            "publication_authorized": False,
            "release_authorized": False,
            "gpu_rental_authorized": False,
            "quota_bytes": quota,
            "campaign_bytes_before": prior,
            "test_scored": False,
        }
        if report["stop_reason"] == "epochs":
            if source == "synthetic":
                best = load_checkpoint(output / "best.npz")
                result["evaluation"] = evaluate(best, partitions["test"])
                result["test_scored"] = True
            result["checkpoint_bytes"] = sum(
                (output / name).stat().st_size for name in ("best.npz", "latest.npz")
            )
            result["elapsed_seconds"] = monotonic() - started
            space(root, quota, 1024**2)
            _remaining(deadline)
            save_json(ticket, result)
        return result


def score_once(path, directory, *, approved_digest, quota_mib=256):
    """Independent operator action. Only one look per held-out family per root."""
    from ._campaign import locked, save_json, seal_splits, selected, space
    from .preflight import _audit, _read

    with locked(directory, quota_mib) as (output, quota):
        root = output.parent
        space(root, quota, 1024**2)
        target = output / "review.training.json"
        if target.exists():
            raise FileExistsError("This selection was already reviewed")
        partitions, source, digest, _ = _read(None, False, path, approved_digest)
        _audit(partitions)
        model, receipt = selected(output / "best.npz", root)
        if digest != receipt["sha256"]:
            raise ValueError("Review data differs from the approved training file")
        seal_splits(root, partitions, digest, quota, score=True)
        metrics = evaluate(model, partitions["test"])
        result = {
            "source": source,
            "sha256": digest,
            "best_digest": receipt["training"]["best_digest"],
            "evaluation": metrics,
            "publication_authorized": False,
            "release_authorized": False,
            "database_write_bytes": 0,
            "test_scored": True,
        }
        save_json(target, result)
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
    run.add_argument("--score-once", action="store_true")
    parser.add_argument("--quota-mib", type=int, default=256)
    args = vars(parser.parse_args())
    if args.pop("score_once"):
        if args["backend"] != "cpu" or args["budget"] is not None:
            parser.error("Independent review is CPU-only")
        review = score_once(
            args["path"],
            args["directory"],
            approved_digest=args["approved_digest"],
            quota_mib=args["quota_mib"],
        )
        print(json.dumps(review, allow_nan=False, sort_keys=True))
        return
    if args["budget"]:
        args["budget"] = json.loads(
            args["budget"].read_text(), object_pairs_hook=_unique
        )
    print(json.dumps(execute(**args), allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
