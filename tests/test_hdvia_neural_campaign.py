"""Only synthetic fixtures exercise the offline reviewed-data controls."""

import fcntl
import json
import os
from datetime import UTC, datetime
from hashlib import sha256

import pytest

from hdvia_neural import _campaign as guard
from hdvia_neural import pilot
from hdvia_neural.example import examples


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)


def reviewed(root, rows=None):
    path = root / "fixture.training.jsonl"
    data = b"".join(
        guard.encode({**r, "source": "reviewed"}) + b"\n" for r in (rows or examples())
    )
    path.write_bytes(data)
    return {"path": path, "approved_digest": sha256(data).hexdigest()}


def test_reviewed_checkpoint_one_review_and_no_score_during_fit(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    approved = reviewed(tmp_path)
    first, second = tmp_path / "a", tmp_path / "b"
    with monkeypatch.context() as patch:
        patch.setattr(
            pilot, "evaluate", lambda *_: pytest.fail("No test scores during training")
        )
        result = pilot.execute(directory=first, epochs=2, **approved)
        candidate = pilot.execute(
            directory=second,
            epochs=1,
            initial_checkpoint=first / "best.npz",
            **approved,
        )
    assert candidate["training"]["parent"] == result["training"]["best_digest"]
    assert result["evaluation"] is None and not result["test_scored"]
    assert result["checkpoint_bytes"] == sum(
        (first / n).stat().st_size for n in ("best.npz", "latest.npz")
    )
    assert result["local_cost_reservation"] is None
    assert json.loads((first / "receipt.training.json").read_bytes()) == result
    evaluation = pilot.score_once(directory=second, **approved)
    assert (
        evaluation["evaluation"]["cases"] == 26 and not evaluation["release_authorized"]
    )
    with pytest.raises(FileExistsError):
        pilot.score_once(directory=second, **approved)
    with pytest.raises(ValueError, match="already used"):
        pilot.score_once(directory=first, **approved)
    assert not (first / "review.training.json").exists()


def test_cross_run_leakage_rejected_before_optimizer(tmp_path, monkeypatch):
    def interrupted(*args, **kwargs):
        return {"stop_reason": "deadline"}

    monkeypatch.setattr(pilot, "train", interrupted)
    pilot.execute(directory=tmp_path / "first", **reviewed(tmp_path))
    original = list(examples())
    old_test = next(r for r in original if r["split"] == "test")
    # Remove the original test record from its split, then try to reuse one
    # attribute under another role without any collision inside the new file.
    for kind in ("text", "id", "group"):
        rows = [r.copy() for r in original if r is not old_test]
        rows[0][kind] = old_test[kind].swapcase()
        with pytest.raises(ValueError, match="Split role"):
            pilot.execute(directory=tmp_path / kind, **reviewed(tmp_path, rows))
        assert not (tmp_path / kind).exists()


def test_reviewed_resume_binds_to_file_and_epoch_goal(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    approved = reviewed(tmp_path)
    run = tmp_path / "run"
    train = pilot.train

    def partial(*args, **kwargs):
        kwargs["max_seconds"] = 1e-9
        return train(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(pilot, "train", partial)
        outcome = pilot.execute(directory=run, epochs=2, **approved)
        assert outcome["training"]["stop_reason"] == "deadline"
    assert not (run / "receipt.training.json").exists()
    with pytest.raises(ValueError, match="target"):
        pilot.execute(directory=run, resume=True, epochs=3, **approved)
    result = pilot.execute(directory=run, resume=True, epochs=2, **approved)
    assert result["training"]["epochs_completed"] == 2 and not result["test_scored"]


def test_holdout_consumed_even_if_reviewer_fails(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    run = tmp_path / "work"
    approved = reviewed(tmp_path)
    pilot.execute(directory=run, epochs=1, **approved)

    def fail(*args):
        raise RuntimeError("interrupted review")

    monkeypatch.setattr(pilot, "evaluate", fail)
    with pytest.raises(RuntimeError):
        pilot.score_once(directory=run, **approved)
    with pytest.raises(ValueError, match="already used"):
        pilot.score_once(directory=run, **approved)
    assert not (run / "review.training.json").exists()


def test_review_rejects_changed_model_before_consuming(tmp_path):
    pytest.importorskip("numpy")
    run = tmp_path / "run"
    approved = reviewed(tmp_path)
    pilot.execute(directory=run, epochs=1, **approved)
    snapshot = run / "best.npz"
    original = snapshot.read_bytes()
    snapshot.write_bytes(b"broken")
    with pytest.raises(ValueError):
        pilot.score_once(directory=run, **approved)
    snapshot.write_bytes(original)
    assert pilot.score_once(directory=run, **approved)["test_scored"]


def test_private_directory_quota_and_concurrent_lock(tmp_path):
    approved = reviewed(tmp_path)
    out = tmp_path / "new"
    with pytest.raises(ValueError, match="quota"):
        pilot.execute(directory=out, quota_mib=100, **approved)
    with (tmp_path / "other").open("wb") as f:
        f.write(b"x")
    link = tmp_path / "alias"
    link.symlink_to(tmp_path / "other")
    with pytest.raises(ValueError, match="regular"):
        pilot.execute(directory=out, **approved)
    link.unlink()
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            pilot.execute(directory=out, **approved)
    finally:
        os.close(fd)
    tmp_path.chmod(0o755)
    with pytest.raises(ValueError, match="0700"):
        pilot.execute(directory=out, **approved)
    assert not out.exists()


def test_reservations_accumulate_and_span_blocked_without_cuda(tmp_path):
    # Test arithmetic with fictitious units only, never invoke the CUDA backend.
    budget = {
        "month_limit": 100,
        "spent": 4,
        "reserved": 5,
        "hourly": 40,
        "fixed_fees": 4,
        "billing_seconds": 3600,
        "shutdown_seconds": 1,
        "benchmarked": True,
        "provider_stop": True,
    }
    charge = pilot.authorize("cuda", 30, budget)
    now = datetime(2027, 1, 2, tzinfo=UTC)
    for n in (1, 2):
        result = guard.reserve_cost(tmp_path, budget, charge, 30, now)
        assert result["held"] == 44 * n
        assert result["attempts"] == n
    with pytest.raises(ValueError, match="cumulative"):
        guard.reserve_cost(tmp_path, {**budget, "month_limit": 1000}, charge, 30, now)
    with pytest.raises(ValueError, match="periods"):
        guard.reserve_cost(
            tmp_path, budget, charge, 30, datetime(2027, 1, 31, 23, 59, tzinfo=UTC)
        )
    assert json.loads(next(tmp_path.glob(".hdvia-cost*")).read_bytes()) == result


def test_native_reproduction_cannot_overwrite_existing_or_project(tmp_path):
    from qa.rehearse_comparison import ROOT, reproduce

    for target in (tmp_path, ROOT / "must-not-write"):
        with pytest.raises(ValueError, match="fresh output"):
            reproduce(target)


def test_synthetic_runs_cannot_inherit_reviewed_data(tmp_path):
    pytest.importorskip("numpy")
    approved = reviewed(tmp_path)
    run = tmp_path / "reviewed"
    pilot.execute(directory=run, epochs=1, **approved)
    synthetic = tmp_path / "demo.training.jsonl"
    synthetic.write_bytes(b"".join(guard.encode(r) + b"\n" for r in examples()))
    with pytest.raises(ValueError, match="provenance"):
        pilot.execute(
            synthetic, tmp_path / "other", initial_checkpoint=run / "best.npz"
        )
