"""Local advisory lock, cost reservations and split history for the pilot CLI."""

import json
import math
import os
import shutil
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import load_checkpoint
from ._checkpoint import MAX_BYTES, checksum
from ._data import encode, normalized
from .evolution import _usage
from .preflight import _identity, _local

MIB = 1024**2
TRAIN_BYTES = 3 * MAX_BYTES + 4 * MIB


def save_json(path, record):
    """Replace one complete file in the private folder while holding its lock."""
    data = encode(record) + b"\n"
    if len(data) > MAX_BYTES:
        raise ValueError("Oversized local record")
    with NamedTemporaryFile(dir=path.parent, prefix=".hdvia-", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
            fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            tmp.unlink(missing_ok=True)


def read_json(path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Missing or oversized campaign record")
    return json.loads(path.read_bytes())


def space(root, quota, reserve):
    used = _usage(root)
    if used + reserve > quota or shutil.disk_usage(root).free < reserve:
        raise ValueError("Insufficient local checkpoint space or campaign quota")
    return used


@contextmanager
def locked(directory, quota_mib):
    import fcntl

    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV") in ("preview", "production"):
        raise ValueError("Use an isolated training machine")
    if type(quota_mib) is not int or not 1 <= quota_mib <= 16384:
        raise ValueError("Invalid campaign quota")
    output = _local(directory)
    root = output.parent
    if not root.is_dir() or output.name.startswith("."):
        raise ValueError("Expected a run inside a dedicated local parent folder")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Use a private campaign directory with mode 0700")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield output, quota_mib * MIB
    finally:
        os.close(fd)


def reserve_cost(root, budget, charge, seconds, now=None):
    """Hold maximum billable costs for each attempt. Never refund on interruption."""
    if budget is None:
        return None
    now = now or datetime.now(UTC)
    period = now.strftime("%Y-%m")
    span = seconds + budget["shutdown_seconds"]
    step = budget["billing_seconds"]
    end = now + timedelta(seconds=((span + step - 1) // step) * step)
    if end.strftime("%Y-%m") != period:
        raise ValueError("Split billing periods require separate operator review")
    path = root / f".hdvia-cost-{period}.training.json"
    prior = (
        read_json(path)
        if path.exists()
        else {
            "period_utc": period,
            "held": 0,
            "attempts": 0,
            "month_limit": budget["month_limit"],
        }
    )
    if prior["period_utc"] != period or any(
        type(prior[key]) is not int or prior[key] < 0
        for key in ("held", "attempts", "month_limit")
    ):
        raise ValueError("Invalid local billing history")
    # External spend is additional to local holds. A stale provider receipt
    # or a resumed process must never reset this month's known obligations.
    limit = min(prior["month_limit"], budget["month_limit"])
    held = prior["held"] + charge + budget["fixed_fees"]
    if held + budget["reserved"] + budget["spent"] > limit:
        raise ValueError("Insufficient cumulative monthly budget")
    new = {
        "period_utc": period,
        "held": held,
        "month_limit": limit,
        "attempts": prior["attempts"] + 1,
    }
    save_json(path, new)
    return new


def _tokens(rows):
    result = set()
    for row in rows:
        value = normalized(row["head"], row.get("text"), row.get("pixels"))
        if isinstance(value, tuple):
            pixels = tuple(2 * v - 255 for v in value)
            common = math.gcd(*pixels)
            value = tuple(v // common for v in pixels)
        for kind, key in (
            ("id", _identity(row["id"])),
            ("group", _identity(row["group"])),
            ("input", value),
        ):
            result.add(sha256(encode([kind, key])).hexdigest())
    return result


def seal_splits(root, parts, digest, quota, *, score=False, resume=False):
    """Guard against moving cases between roles across reviewed generations."""
    active = {role: _tokens(rows) for role, rows in parts.items()}
    target = root / f".hdvia-splits-{digest}.training.json"
    found = False
    for entry in root.glob(".hdvia-splits-*.training.json"):
        history = read_json(entry)
        split = history["splits"]
        if (
            set(split) != set(active)
            or sha256(encode(split)).hexdigest() != history["checksum"]
        ):
            raise ValueError("Corrupt split history")
        if entry == target:
            found = True
            if any(set(split[k]) != active[k] for k in active):
                raise ValueError("Mismatched dataset seal")
        for role, old in split.items():
            if any(not new.isdisjoint(old) for k, new in active.items() if role != k):
                raise ValueError("Split role changed across reviewed runs")
        if (
            score
            and entry.with_suffix(".used").exists()
            and not active["test"].isdisjoint(split["test"])
        ):
            raise ValueError("Held-out set already used for review")
    if not found:
        if resume or score:
            raise ValueError("Missing original split seal")
        split = {k: sorted(values) for k, values in active.items()}
        record = {"splits": split, "checksum": sha256(encode(split)).hexdigest()}
        space(root, quota, TRAIN_BYTES + len(encode(record)) + 1)
        save_json(target, record)
    if score:
        # Consume before scoring. A crash cannot silently open a second look.
        save_json(target.with_suffix(".used"), {"sha256": digest})


def selected(path, root, source="reviewed"):
    """Only accept completed runs of the same provenance in this campaign."""
    path = _local(path)
    if path.parent.parent != root or path.name != "best.npz":
        raise ValueError("Expected the selected model in this campaign")
    receipt = read_json(path.parent / "receipt.training.json")
    if (
        receipt.get("source") != source
        or receipt["training"]["stop_reason"] != "epochs"
        or (
            source == "reviewed"
            and not (root / f".hdvia-splits-{receipt['sha256']}.training.json").exists()
        )
    ):
        raise ValueError("Expected a completed run of the same provenance")
    model = load_checkpoint(path)
    if checksum(model.arrays, model.meta) != receipt["training"]["best_digest"]:
        raise ValueError("Selection changed since training")
    return model, receipt
