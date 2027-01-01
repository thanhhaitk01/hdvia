"""Use generated data only. The reviewed marker exercises the approval boundary."""

import json
from hashlib import sha256
from types import SimpleNamespace

import pytest

from hdvia_neural import HEADS
from hdvia_neural import preflight as pf
from hdvia_neural.example import examples


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)


def _fixture(tmp_path, records=None, source="reviewed"):
    path = tmp_path / "fake-private-name.training.jsonl"
    data = b"".join(
        pf.encode({**r, "source": source}) + b"\n" for r in (records or examples())
    )
    path.write_bytes(data)
    return {"input_path": path, "approved_digest": sha256(data).hexdigest()}


def test_no_numpy_dry_run_and_no_training(tmp_path, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("Dry run must not train")

    monkeypatch.setattr(pf, "train", forbidden)
    monkeypatch.setitem(pf.sys.modules, "numpy", None)
    assert pf.main([str(tmp_path), "--demo"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "validated_only" and result["measurement"] is None
    assert result["source"] == "synthetic" and "synthetic_only" in result["holds"]
    assert result["dataset"]["rows"] == {"train": 78, "validation": 13, "test": 26}
    assert set(result["dataset"]["class_counts"]) == set(HEADS)
    assert result["dataset"]["parameters"] == 34477
    assert result["dataset"]["fit_feature_matrix_bytes"] == 256256
    assert not list(tmp_path.iterdir())


def test_preapproved_synthetic_fixture_only_measures_train_and_dev(
    tmp_path, monkeypatch
):
    pytest.importorskip("numpy")
    rows = list(examples())
    rows[0].update(id="ConfidentialCanary", text="Tình huống tổng hợp chưa công bố")
    evidence = _fixture(tmp_path, rows)
    path = evidence["input_path"]
    original = path.read_bytes()
    calls, train = [], pf.train

    def verified(fit, dev, directory, **options):
        assert {r["split"] for r in fit} == {"train"}
        assert {r["split"] for r in dev} == {"validation"}
        assert options["backend"] == "cpu"
        calls.append(options["resume"])
        return train(fit, dev, directory, **options)

    monkeypatch.setattr(pf, "train", verified)
    root = tmp_path / "scratch"
    report = pf.check(root, **evidence, rehearse=True, epochs=2)
    assert calls == [False, True]
    assert report["sha256"] == evidence["approved_digest"]
    assert report["source"] == "reviewed"
    assert report["status"] == "cpu_rehearsed"
    assert report["raw_records_exported"] == report["database_write_bytes"] == 0
    assert not report["test_scored"]
    assert report["cuda_measurement"] is report["gpu_cost_estimate"] is None
    assert "independent_cuda_benchmark_missing" in report["holds"]
    assert "approved_budget_and_external_stop_missing" in report["holds"]
    assert not any(v for k, v in report.items() if k.endswith("_authorized"))
    assert report["estimated_external_compute_units"] == 0
    assert report["measurement"]["backend"] == "cpu"
    for epoch, metrics in enumerate(report["measurement"]["epochs"], 1):
        assert metrics["epoch"] == epoch
        assert metrics["cpu_seconds"] >= 0 and metrics["wall_seconds"] > 0
        assert metrics["checkpoint_bytes"] > 0
        assert metrics["train_rows_per_wall_second"] > 0
    data = json.dumps(report, ensure_ascii=False)
    for private in (
        path.name,
        rows[0]["text"],
        rows[0]["id"],
        rows[0]["group"],
        rows[0]["label"],
    ):
        assert private not in data
    assert path.read_bytes() == original
    assert not list(root.iterdir())


def test_approval_source_and_changed_bytes_fail_closed(tmp_path):
    root = tmp_path / "runs"
    evidence = _fixture(tmp_path)
    path = evidence["input_path"]
    with pytest.raises(pf.Rejected, match="independent_digest"):
        pf.check(root, input_path=path)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    with pytest.raises(pf.Rejected, match="approval_mismatch"):
        pf.check(root, **evidence)
    with pytest.raises(pf.Rejected, match="unexpected_source"):
        pf.check(root, **_fixture(tmp_path, source="synthetic"))
    with pytest.raises(pf.Rejected, match="choose_demo"):
        pf.check(root, demo=True, **evidence)
    assert not list(root.iterdir())


@pytest.mark.parametrize(
    "problem", ["id", "group", "normalized", "same_rgb", "missing_head", "private"]
)
def test_reject_overlap_before_rehearsal(problem, tmp_path):
    rows = list(examples())
    test = next(r for r in rows if r["split"] == "test")
    if problem in {"id", "group"}:
        test[problem] = rows[0][problem].swapcase()
    elif problem == "normalized":
        test["text"] = rows[0]["text"].upper() + "!"
    elif problem == "same_rgb":
        # x - 127.5 and 3(x - 127.5) produce the same normalized model input.
        for split, level in (("train", 128), ("test", 129)):
            row = next(r for r in rows if r["head"] == "vision" and r["split"] == split)
            row["pixels"] = [level] * 192
    elif problem == "missing_head":
        rows = [r for r in rows if r["head"] != "context"]
    else:
        test["text"] = "private@example.invalid"
    with pytest.raises(pf.Rejected):
        pf.check(tmp_path / "scratch", **_fixture(tmp_path, rows), rehearse=True)


def test_quota_permissions_limits_and_host(tmp_path, monkeypatch):
    for updates in ({"quota_mib": 99}, {"seconds": True}, {"epochs": 4}, {"epochs": 0}):
        with pytest.raises(pf.Rejected):
            pf.check(tmp_path, demo=True, **updates)
    old = tmp_path / "old"
    old.write_bytes(b"prior")
    with pytest.raises(pf.Rejected, match="quota"):
        pf.check(tmp_path, demo=True, quota_mib=100)
    assert old.read_bytes() == b"prior"
    link = tmp_path / "link"
    link.symlink_to(old)
    with pytest.raises(ValueError, match="regular"):
        pf.check(tmp_path, demo=True)
    link.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(pf.shutil, "disk_usage", lambda root: SimpleNamespace(free=3))
        with pytest.raises(pf.Rejected, match="disk"):
            pf.check(tmp_path, demo=True)
    tmp_path.chmod(0o755)
    with pytest.raises(pf.Rejected, match="private_directory"):
        pf.check(tmp_path, demo=True)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    with pytest.raises(pf.Rejected, match="offline"):
        pf.check(tmp_path, demo=True)


def test_cli_failures_never_echo_input_or_preserve_scratch(
    tmp_path, monkeypatch, capsys
):
    def fail(*args):
        (args[0].parent / "temporary").write_bytes(b"synthetic")
        raise OSError("CanaryUntrustedPath")

    monkeypatch.setattr(pf, "_rehearse", fail)
    for args in (
        ["--demo", "--rehearse"],
        ["--demo", "--backend", "CanaryUntrustedPath"],
    ):
        assert pf.main([str(tmp_path), *args]) == 2
        text = capsys.readouterr()
        assert text.out == "" and "CanaryUntrustedPath" not in text.err
        assert json.loads(text.err)["status"] == "blocked"
        assert not list(tmp_path.iterdir())


def test_timeout_aborts_measurement_and_cleans_private_checkpoints(
    tmp_path, monkeypatch
):
    pytest.importorskip("numpy")

    def overrun(fit, dev, directory, **options):
        directory.mkdir()
        (directory / "latest.npz").write_bytes(b"synthetic")
        return {"stop_reason": "deadline", "epochs_completed": 0}

    monkeypatch.setattr(pf, "train", overrun)
    with pytest.raises(pf.Rejected, match="cpu_deadline"):
        pf.check(tmp_path, demo=True, rehearse=True)
    assert not list(tmp_path.iterdir())
