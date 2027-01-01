"""CPU-only diagnostics. No external services or private fixtures."""

import json
import os
from hashlib import sha256
from zipfile import ZipFile

import pytest

import hdvia_neural as net
from hdvia_neural import evolution as evo


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)


def test_measured_pair_and_transport(tmp_path):
    pytest.importorskip("numpy")
    result = evo.benchmark(tmp_path, quota_mib=200, repeats=2)
    run = tmp_path / result["run_id"]
    assert json.loads((run / "receipt.training.json").read_bytes()) == result
    assert result["source"] == "synthetic"
    assert result["database_write_bytes"] == 0
    for key in ("release", "publication", "integration", "gpu_rental"):
        assert result[key + "_authorized"] is False
    assert result["gpu_memory_bytes"] is None
    assert result["process_peak_rss_bytes"] > 0
    assert result["split_rows"] == {"train": 78, "validation": 13, "test": 26}
    a, b = (result["training"][k] for k in ("baseline", "candidate"))
    assert a["best_digest"] == b["parent"]
    assert b["initial_validation"] == a["validation"]
    pairs = result["comparison"]
    assert sum(pairs["totals"].values()) == 26
    assert set(pairs["by_head"]) == set(net.HEADS)
    for name, diff in (("baseline", "lost"), ("candidate", "gained")):
        scores = pairs["models"][name]
        assert scores["cases"] == 26
        for head, counts in pairs["by_head"].items():
            measured = scores["by_head"][head]
            assert sum(counts.values()) == measured["cases"]
            assert counts[diff] + counts["both_correct"] == measured["passed"]
            timing = scores["latency_by_head"][head]
            assert timing["observations"] == measured["cases"] * 2
            assert timing["p95_ns"] >= timing["p50_ns"] > 0
    info = result["bundle"]
    path = run / info["file"]
    assert info["bytes"] == path.stat().st_size
    assert info["sha256"] == sha256(path.read_bytes()).hexdigest()
    with ZipFile(path) as bundle:
        assert set(bundle.namelist()) == {
            "train.training.jsonl",
            "validation.training.jsonl",
            "manifest.json",
            "baseline.npz",
            "candidate.npz",
        }
        assert json.loads(bundle.read("manifest.json"))["files"] == info["files"]
        for key, entry in info["files"].items():
            data = bundle.read(key)
            assert sha256(data).hexdigest() == entry["sha256"]
            if key.endswith(".jsonl"):
                rows = [json.loads(line) for line in data.splitlines()]
                assert {row["split"] for row in rows} == {key.split(".")[0]}
            else:
                assert data == (run / key.split(".")[0] / "best.npz").read_bytes()
    # A second run may not count only its own bytes or destroy the earlier run.
    with pytest.raises(ValueError, match="quota"):
        evo.benchmark(tmp_path, quota_mib=200)
    assert list(tmp_path.iterdir()) == [run]


def test_private_cpu_guards_and_lock(tmp_path, monkeypatch):
    import fcntl

    for settings in (
        {"quota_mib": 199},
        {"epochs": 101},
        {"seconds": True},
        {"repeats": 0},
    ):
        with pytest.raises(ValueError):
            evo.benchmark(tmp_path, **settings)
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            evo.benchmark(tmp_path)
    finally:
        os.close(fd)
    link = tmp_path / "loop"
    link.symlink_to(tmp_path)
    with pytest.raises(ValueError, match="regular"):
        evo.benchmark(tmp_path)
    with pytest.raises(ValueError, match="links"):
        evo.benchmark(link)
    link.unlink()
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(ValueError, match="isolated"):
        evo.benchmark(tmp_path)
    assert not list(tmp_path.iterdir())


def test_holdout_overlap_fails_before_computation(tmp_path, monkeypatch):
    rows = list(evo._samples())
    next(r for r in rows if r["split"] == "test")["text"] = (
        rows[0]["text"].upper() + "!!"
    )
    monkeypatch.setattr(evo, "_samples", lambda: rows)
    with pytest.raises(ValueError, match="overlap"):
        evo.benchmark(tmp_path)
    assert not list(tmp_path.iterdir())


def test_budget_expired_while_packaging_leaves_no_receipt(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    package = evo._package
    now = [0.0]
    monkeypatch.setattr(evo, "monotonic", lambda: now[0])

    def slow_package(*args):
        now[0] += 80
        return package(*args)

    monkeypatch.setattr(evo, "_package", slow_package)
    with pytest.raises(TimeoutError):
        evo.benchmark(tmp_path)
    assert not list(tmp_path.iterdir())


def test_deadline_after_last_step_and_safe_resume(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    rows = list(evo._samples())
    train, valid = (
        [r for r in rows if r["split"] == k] for k in ("train", "validation")
    )
    step = net._epoch
    now = [0.0]

    def slow_step(*args):
        candidate = step(*args)
        now[0] += 3
        return candidate

    with monkeypatch.context() as patch:
        patch.setattr(net, "monotonic", lambda: now[0])
        patch.setattr(net, "_epoch", slow_step)
        report = net.train(train, valid, tmp_path, epochs=1, max_seconds=1)
    assert report["stop_reason"] == "deadline"
    assert report["epochs_completed"] == 0
    resumed = net.train(train, valid, tmp_path, epochs=1, resume=True)
    assert resumed["epochs_completed"] == 1
    # Even a validly serialized but different best at the same epoch is rejected.
    path = tmp_path / "best.npz"
    best = net.load_checkpoint(tmp_path / "latest.npz")
    best.arrays["W"][0, 0] += 1.0
    net.save(best, path)
    with pytest.raises(ValueError, match="pair"):
        net.train(train, valid, tmp_path, epochs=2, resume=True)
