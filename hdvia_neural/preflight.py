"""Validate a reviewed six-head dataset and optionally measure short CPU epochs.

Only aggregate diagnostics leave this process. The CLI has no GPU, remote IO,
activation, test scoring or dataset export mode.
"""

import argparse
import json
import math
import os
import re
import shutil
import sys
import unicodedata
from collections import Counter
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, process_time

from . import HEADS, load_checkpoint, train
from ._checkpoint import checksum, shapes
from ._data import WIDTH, encode
from .evolution import _remaining, _usage
from .example import examples
from .pilot import _MAX_BYTES, _RESERVE, authorize, ingest

_MIB = 1024**2
_HOLDS = (
    "independent_cuda_benchmark_missing",
    "approved_budget_and_external_stop_missing",
    "release_review_missing",
)


class Rejected(ValueError):
    """A safe reason code suitable for CLI output without private data."""


def _local(path):
    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise Rejected("symlink_not_allowed")
    return path


def _read(stage, demo, input_path, approved_digest):
    if demo:
        path = stage / "demo.training.jsonl"
        with path.open("xb") as stream:
            for row in examples():
                stream.write(encode(row) + b"\n")
    else:
        if not isinstance(approved_digest, str) or not re.fullmatch(
            "[a-f0-9]{64}", approved_digest
        ):
            raise Rejected("independent_digest_required")
        path = _local(input_path)
        if not path.is_file() or path.stat().st_size > _MAX_BYTES:
            raise Rejected("invalid_input_file")
        # Bind approval before parsing. ingest checks the digest of the exact
        # bytes parsed as well, including line endings and row order.
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != approved_digest:
                raise Rejected("approval_mismatch")
    try:
        partitions, source, digest = ingest(path, approved_digest)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise Rejected("invalid_dataset_or_split_overlap") from None
    if source != ("synthetic" if demo else "reviewed"):
        raise Rejected("unexpected_source")
    return partitions, source, digest, path.stat().st_size


def _identity(value):
    if any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in value):
        raise Rejected("ambiguous_identity_or_group")
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _audit(parts):
    # ingest checks full normalized inputs, exact IDs, groups, rights digest
    # and all labels per split. Also guard case variants of IDs/groups and
    # equivalent positive rescalings of the normalized RGB feature vector.
    identities, groups, directions = set(), {}, {}
    counts, labels = {}, {head: set() for head in HEADS}
    for split, rows in parts.items():
        counts[split] = dict(Counter(r["head"] for r in rows))
        for row in rows:
            head = row["head"]
            key, group = _identity(row["id"]), _identity(row["group"])
            if key in identities or groups.setdefault(group, split) != split:
                raise Rejected("ambiguous_identity_or_group")
            identities.add(key)
            if split == "train":
                labels[head].add(row["label"])
            if head == "vision":
                rgb = tuple(2 * v - 255 for v in row["pixels"])
                scale = math.gcd(*rgb)
                direction = tuple(v // scale for v in rgb)
                if directions.setdefault(direction, split) != split:
                    raise Rejected("equivalent_rgb_across_splits")
    if not all(2 <= len(values) <= 256 for values in labels.values()):
        raise Rejected("six_heads_with_2_to_256_classes_required")
    params = sum(math.prod(dims) for dims in shapes(labels).values())
    return {
        "rows": {split: len(rows) for split, rows in parts.items()},
        "by_head": counts,
        "class_counts": {head: len(codes) for head, codes in labels.items()},
        "parameters": params,
        "fp32_weight_bytes": params * 4,
        "fit_feature_matrix_bytes": (len(parts["train"]) + len(parts["validation"]))
        * WIDTH
        * 4,
    }


def _rehearse(directory, fit, dev, epochs, deadline):
    # Resume from the latest complete epoch. Each measurement includes the
    # validation, preprocessing and checkpoint cost of one offline invocation.
    from importlib.util import find_spec

    if find_spec("numpy") is None:
        raise Rejected("numpy_required_for_cpu_rehearsal")
    import numpy

    timings = []
    for epoch in range(1, epochs + 1):
        start, cpu = monotonic(), process_time()
        report = train(
            fit,
            dev,
            directory,
            epochs=epoch,
            resume=epoch > 1,
            backend="cpu",
            max_seconds=_remaining(deadline),
        )
        wall = monotonic() - start
        cpu = process_time() - cpu
        if report["stop_reason"] != "epochs" or report["epochs_completed"] != epoch:
            raise Rejected("cpu_deadline")
        _remaining(deadline)
        best = load_checkpoint(directory / "best.npz")
        latest = load_checkpoint(directory / "latest.npz")
        if (
            checksum(best.arrays, best.meta) != report["best_digest"]
            or latest.meta["epoch"] != epoch
            or latest.meta["best_epoch"] != best.meta["epoch"]
        ):
            raise Rejected("checkpoint_verification_failed")
        timings.append(
            {
                "epoch": epoch,
                "wall_seconds": wall,
                "cpu_seconds": cpu,
                "train_rows_per_wall_second": len(fit) / max(wall, 1e-9),
                "checkpoint_bytes": sum(
                    (directory / name).stat().st_size
                    for name in ("best.npz", "latest.npz")
                ),
            }
        )
    return {
        "backend": "cpu",
        "numpy": numpy.__version__,
        "epochs": timings,
        "mean_wall_seconds_per_epoch": sum(t["wall_seconds"] for t in timings) / epochs,
        "mean_cpu_seconds_per_epoch": sum(t["cpu_seconds"] for t in timings) / epochs,
    }


def check(
    directory,
    *,
    demo=False,
    input_path=None,
    approved_digest=None,
    rehearse=False,
    epochs=2,
    seconds=60,
    quota_mib=128,
):
    """Return an aggregate report only, even for approved data. Linux only."""
    import fcntl
    import resource

    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV") in ("preview", "production"):
        raise Rejected("offline_only")
    if (
        type(demo) is not bool
        or type(rehearse) is not bool
        or demo == (input_path is not None)
        or (demo and approved_digest is not None)
    ):
        raise Rejected("choose_demo_or_reviewed_input")
    for value, limit in ((epochs, 3), (seconds, 3600), (quota_mib, 16384)):
        if type(value) is not int or not 1 <= value <= limit:
            raise Rejected("invalid_limits")
    charge = authorize("cpu", seconds, None)
    start = monotonic()
    deadline = start + seconds
    root = _local(directory)
    root.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise Rejected("use_private_directory")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        used = _usage(root)
        quota = quota_mib * _MIB
        if used + _RESERVE > quota or shutil.disk_usage(root).free < _RESERVE:
            raise Rejected("insufficient_disk_or_quota")
        _remaining(deadline)
        with TemporaryDirectory(prefix=".hdvia-preflight-", dir=root) as temp:
            stage = Path(temp)
            parts, source, digest, size = _read(
                stage, demo, input_path, approved_digest
            )
            stats = _audit(parts)
            del parts["test"]  # The training path never receives holdout examples.
            _remaining(deadline)
            measured = None
            if rehearse:
                measured = _rehearse(
                    stage / "cpu", parts["train"], parts["validation"], epochs, deadline
                )
            if _usage(stage) > _RESERVE or _usage(root) > quota:
                raise Rejected("storage_overrun")
        _remaining(deadline)
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return {
            "schema": "hdvia-offline-preflight-v1",
            "source": source,
            "sha256": digest,
            "input_bytes": size,
            "dataset": stats,
            "status": "cpu_rehearsed" if rehearse else "validated_only",
            "measurement": measured,
            "elapsed_seconds": monotonic() - start,
            "process_peak_rss_bytes": peak * (1 if sys.platform == "darwin" else 1024),
            "seconds_limit": seconds,
            "quota_bytes": quota,
            "used_before_bytes": used,
            "reserve_bytes": _RESERVE,
            "estimated_external_compute_units": charge,
            "test_scored": False,
            "raw_records_exported": 0,
            "database_write_bytes": 0,
            "cuda_measurement": None,
            "gpu_cost_estimate": None,
            "gpu_rental_authorized": False,
            "release_authorized": False,
            "publication_authorized": False,
            "integration_authorized": False,
            "holds": list(_HOLDS) + (["synthetic_only"] if demo else []),
        }
    finally:
        os.close(fd)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejected("invalid_arguments")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", type=Path)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--demo", action="store_true")
    inputs.add_argument("--input", dest="input_path", type=Path)
    parser.add_argument("--approved-digest")
    parser.add_argument("--rehearse", action="store_true")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--quota-mib", type=int, default=128)
    # Never reflect raw text, paths or exception payloads into CLI logs.
    try:
        report = check(**vars(parser.parse_args(argv)))
    except Rejected as exc:
        reason = str(exc)
    except TimeoutError:
        reason = "wall_deadline"
    except BlockingIOError:
        reason = "storage_busy"
    except Exception:  # noqa: BLE001 - redact every unexpected CLI failure
        reason = "local_validation_or_training_failed"
    else:
        print(json.dumps(report, allow_nan=False, sort_keys=True))
        return 0
    print(
        json.dumps(
            {
                "status": "blocked",
                "reason": reason,
                "gpu_rental_authorized": False,
                "release_authorized": False,
            }
        ),
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
