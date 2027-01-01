"""Isolated CPU rehearsal of inherited training and paired holdout evaluation."""

import argparse
import json
import math
import os
import platform
import shutil
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter_ns
from uuid import uuid4
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from . import HEADS, evaluate, load_checkpoint, predict, train
from ._checkpoint import MAX_BYTES, checksum
from ._data import encode
from .example import examples
from .pilot import ingest

_MIB = 1024**2
# Four snapshots and two copies in the ZIP exceed the five concurrent files
# needed during atomic replacement. Leave room for the fixed fixture and receipts.
_RESERVE = 6 * MAX_BYTES + 8 * _MIB
_BUNDLE = ".hdvia-bundle.zip"
_PAIR = ("baseline", "candidate")
# New fixture, disjoint from the demonstration, frozen before comparing models.
_CHALLENGE = {
    "semantics": {
        "RELIGION": ("Giải thích nghi thức lễ Phật", "Kể chuyện tín ngưỡng ở miền Tây"),
        "FOOD": ("Đặc sản của vùng này là gì?", "Giới thiệu món mì Quảng"),
    },
    "context": {
        "REPEAT": ("Đọc giúp tôi đoạn vừa rồi lần nữa", "Nhắc giúp em địa chỉ vừa nêu"),
        "CHANGE": ("Thay điểm dừng thứ hai nhé", "Chuyển sang nói về di sản"),
    },
    "relations": {
        "LOCATED_IN": (
            "Bãi biển này thuộc địa phận nào?",
            "Khu di tích nằm trong xã nào?",
        ),
        "FORMER_NAME": (
            "Ngày trước con sông mang tên gì?",
            "Tên cổ của hòn đảo này là gì?",
        ),
    },
    "routing": {
        "WEATHER": ("Chiều nay trời có nắng không?", "Xem dự báo mưa tại Đà Lạt"),
        "ROUTE": ("Đi từ ga đến cảng mất mấy phút?", "Chỉ đường tới bến tàu"),
        "ITINERARY": (
            "Sắp xếp chuyến đi hai ngày một đêm",
            "Soạn chương trình tour Huế",
        ),
    },
    "language": {
        "COACH": ("Dẫn chuyện lúc xe đang chạy", "Lời chào đoàn trên xe khách"),
        "ON_SITE": (
            "Giới thiệu ngay trước cổng thành",
            "Thuyết minh khi đã tới bảo tàng",
        ),
    },
}


def _samples():
    for row in examples():
        if row["split"] != "test":
            yield row
    for head, labels in _CHALLENGE.items():
        for label, texts in labels.items():
            for i, text in enumerate(texts):
                yield _test_case(head, label, i, text=text)
    # Shift the edge and vary intensity across both axes, unlike the training set.
    for label in ("HORIZONTAL", "VERTICAL"):
        for edge in (3, 5):
            pixels = [
                (25 if (x if label == "VERTICAL" else y) < edge else 181)
                + 2 * x
                + 4 * y
                + c
                for y in range(8)
                for x in range(8)
                for c in range(3)
            ]
            yield _test_case("vision", label, edge, pixels=pixels)


def _test_case(head, label, index, **payload):
    key = f"challenge-{head}-{label}-{index}"
    return dict(
        id=key,
        group=key,
        source="synthetic",
        head=head,
        label=label,
        split="test",
        **payload,
    )


def _remaining(deadline):
    left = deadline - monotonic()
    if left <= 0:
        raise TimeoutError("CPU rehearsal exceeded the wall-clock allowance")
    return left


def _usage(root):
    size = 0
    # Fail closed on unreadable subdirectories and links to unrelated files.
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.is_file(follow_symlinks=False):
                size += entry.stat(follow_symlinks=False).st_size
            elif entry.is_dir(follow_symlinks=False):
                size += _usage(entry.path)
            else:
                raise ValueError("Only local directories and regular files are allowed")
    return size


def _package(stage, parts):
    # Never glob arbitrary files or include the test labels in the transport ZIP.
    files = {
        "train.training.jsonl": b"".join(encode(r) + b"\n" for r in parts["train"]),
        "validation.training.jsonl": b"".join(
            encode(r) + b"\n" for r in parts["validation"]
        ),
    }
    for name in _PAIR:
        files[name + ".npz"] = (stage / name / "best.npz").read_bytes()
    manifest = {
        key: {"bytes": len(data), "sha256": sha256(data).hexdigest()}
        for key, data in files.items()
    }
    files["manifest.json"] = encode({"source": "synthetic", "files": manifest})
    path = stage / _BUNDLE
    with ZipFile(path, "x", compression=ZIP_STORED) as bundle:
        for key, data in files.items():
            bundle.writestr(ZipInfo(key), data)
    with ZipFile(path) as bundle:
        if set(bundle.namelist()) != set(files) or any(
            bundle.read(key) != data for key, data in files.items()
        ):
            raise ValueError("Failed to verify package")
    return {
        "file": _BUNDLE,
        "sha256": sha256(path.read_bytes()).hexdigest(),
        "bytes": path.stat().st_size,
        "files": manifest,
    }


def _latencies(values):
    values = sorted(values)
    return {
        "observations": len(values),
        "p50_ns": values[math.ceil(0.50 * len(values)) - 1],
        "p95_ns": values[math.ceil(0.95 * len(values)) - 1],
    }


def _paired(models, rows, repeats, deadline):
    scores = {key: evaluate(model, rows) for key, model in models.items()}
    if scores["baseline"]["suite_digest"] != scores["candidate"]["suite_digest"]:
        raise ValueError("Unequal evaluation suites")
    pairs = {
        head: {"gained": 0, "lost": 0, "both_correct": 0, "both_wrong": 0}
        for head in HEADS
    }
    times = {name: {head: [] for head in HEADS} for name in _PAIR}
    # First call per sample is untimed for reporting. Repeats never inflate N.
    for index, row in enumerate(rows):
        head = row["head"]
        inputs = {"text": row.get("text"), "pixels": row.get("pixels")}
        correct = {}
        for turn in range(repeats + 1):
            _remaining(deadline)
            for name in _PAIR if (turn + index) % 2 else reversed(_PAIR):
                start = perf_counter_ns()
                label = predict(models[name], head, **inputs)["label"]
                duration = perf_counter_ns() - start
                if turn:
                    times[name][head].append(duration)
                else:
                    correct[name] = label == row["label"]
        if correct["baseline"]:
            key = "both_correct" if correct["candidate"] else "lost"
        else:
            key = "gained" if correct["candidate"] else "both_wrong"
        pairs[head][key] += 1
    for name, key in zip(_PAIR, ("lost", "gained")):
        for head, counts in pairs.items():
            if (
                counts[key] + counts["both_correct"]
                != scores[name]["by_head"][head]["passed"]
            ):
                raise ValueError("Single prediction and batch scores disagree")
        scores[name]["latency_by_head"] = {
            head: _latencies(times[name][head]) for head in HEADS
        }
    totals = {k: sum(c[k] for c in pairs.values()) for k in pairs[HEADS[0]]}
    return {
        "models": scores,
        "by_head": pairs,
        "totals": totals,
        "regressed_heads": [
            head for head, c in pairs.items() if c["lost"] > c["gained"]
        ],
    }


def _run(stage, epochs, repeats, deadline):
    fixture = stage / "samples.training.jsonl"
    fixture.write_bytes(b"".join(encode(row) + b"\n" for row in _samples()))
    parts, source, digest = ingest(fixture)
    if source != "synthetic" or {row["head"] for row in parts["train"]} != set(HEADS):
        raise ValueError("Expected all six synthetic tasks")
    # Avoid charging just the baseline for the first NumPy import.
    import numpy

    training, models = {}, {}
    parent = None
    for name, count in zip(_PAIR, (3, epochs)):
        folder = stage / name
        result = train(
            parts["train"],
            parts["validation"],
            folder,
            backend="cpu",
            initial_checkpoint=parent,
            epochs=count,
            max_seconds=_remaining(deadline),
        )
        if result["stop_reason"] != "epochs" or result["epochs_completed"] != count:
            raise TimeoutError("Incomplete CPU rehearsal")
        _remaining(deadline)
        parent = folder / "best.npz"
        model = load_checkpoint(parent)
        if checksum(model.arrays, model.meta) != result["best_digest"]:
            raise ValueError("Checkpoint differs from the selected model")
        if (
            name == "candidate"
            and model.meta["parent"] != training["baseline"]["best_digest"]
        ):
            raise ValueError("Candidate is not derived from the baseline")
        training[name] = {
            **result,
            "training_cases_per_second": count
            * len(parts["train"])
            / max(result["elapsed_seconds"], 1e-9),
        }
        models[name] = model
    paired = _paired(models, parts["test"], repeats, deadline)
    _remaining(deadline)
    return {
        "source": source,
        "numpy": numpy.__version__,
        "fixture_sha256": digest,
        "split_rows": {part: len(rows) for part, rows in parts.items()},
        "training": training,
        "comparison": paired,
        "bundle": _package(stage, parts),
    }


def benchmark(directory, *, epochs=10, seconds=60, quota_mib=256, repeats=3):
    """Run once in an exclusive private POSIX storage root. Never resume or promote."""
    import fcntl
    import resource

    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV") in ("preview", "production"):
        raise ValueError("Use an isolated training machine")
    for value, limit in (
        (epochs, 100),
        (seconds, 3600),
        (quota_mib, 16384),
        (repeats, 100),
    ):
        if type(value) is not int or not 1 <= value <= limit:
            raise ValueError("Invalid CPU benchmark limits")
    started = monotonic()
    deadline = started + seconds
    root = Path(directory).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("Use a dedicated storage root without links")
    root.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        used = _usage(root)
        if (
            used + _RESERVE > quota_mib * _MIB
            or shutil.disk_usage(root).free < _RESERVE
        ):
            raise ValueError("Insufficient cumulative quota or disk space")
        with TemporaryDirectory(dir=root, prefix=".hdvia-staging-") as temp:
            stage = Path(temp)
            result = _run(stage, epochs, repeats, deadline)
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            result.update(
                schema="hdvia-cpu-evolution-v1",
                run_id="cpu-" + uuid4().hex,
                backend="cpu",
                machine=platform.machine(),
                python=platform.python_version(),
                process_peak_rss_bytes=peak * (1 if sys.platform == "darwin" else 1024),
                seconds_limit=seconds,
                elapsed_seconds=monotonic() - started,
                quota_bytes=quota_mib * _MIB,
                reserved_bytes=_RESERVE,
                used_before_bytes=used,
                bytes_before_receipt=_usage(stage),
                repeats=repeats,
                database_write_bytes=0,
                gpu_rental_authorized=False,
                release_authorized=False,
                publication_authorized=False,
                integration_authorized=False,
                gpu_memory_bytes=None,
            )
            (stage / "receipt.training.json").write_bytes(encode(result) + b"\n")
            if _usage(stage) > _RESERVE or _usage(root) > quota_mib * _MIB:
                raise ValueError("Storage allowance exceeded")
            _remaining(deadline)
            stage.rename(root / result["run_id"])
            return result
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--quota-mib", type=int, default=256)
    parser.add_argument("--repeats", type=int, default=3)
    result = benchmark(**vars(parser.parse_args()))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
