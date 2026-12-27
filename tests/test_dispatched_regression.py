import hashlib

import pytest

from qa import dispatched_regression as runner
from qa import selfqa_review_batch_import as importer


def test_sealed_dispatch_requires_explicit_path(monkeypatch, tmp_path):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.delenv("HDVIA_REVIEW_FIXTURES", raising=False)
    with pytest.raises(ValueError, match="approved fixture directory"):
        runner.run(tmp_path, junit=tmp_path / "out.xml", sealed=True)


def test_sealed_dispatch_rejects_checkout_path(monkeypatch, tmp_path):
    checkout = tmp_path / "checkout"
    checkout.mkdir(mode=0o700)
    monkeypatch.setattr(runner, "ROOT", checkout)
    with pytest.raises(ValueError, match="outside the checkout"):
        runner.stage_sealed_fixtures(checkout, tmp_path / "snapshot")


def test_sealed_snapshot_checks_both_bytes_and_paths(monkeypatch, tmp_path):
    external = tmp_path / "external"
    external.mkdir(mode=0o700)
    documents = {"one.json": b"{}\n", "two.zip": b"synthetic archive"}
    pins = tuple((name, len(raw), hashlib.sha256(raw).hexdigest()) for name, raw in documents.items())
    monkeypatch.setattr(importer, "SEALED_FILES", pins)
    monkeypatch.setattr(runner, "SEALED_FILES", pins)
    snapshot = tmp_path / "snapshot"
    first, second = [external / name for name in documents]
    first.write_bytes(documents[first.name])
    with pytest.raises(ValueError, match="Missing sealed QA fixture"):
        runner.stage_sealed_fixtures(external, snapshot)
    second.write_bytes(b"x" * len(documents[second.name]))
    with pytest.raises(ValueError, match="digest mismatch"):
        runner.stage_sealed_fixtures(external, snapshot)
    assert not snapshot.exists()
    second.write_bytes(documents[second.name])
    runner.stage_sealed_fixtures(external, snapshot)
    assert snapshot.stat().st_mode & 0o777 == 0o700
    for name, raw in documents.items():
        assert (snapshot / name).read_bytes() == raw
        assert (snapshot / name).stat().st_mode & 0o777 == 0o400
    second.unlink()
    second.symlink_to(snapshot / second.name)
    with pytest.raises(ValueError, match="symlinks"):
        runner.stage_sealed_fixtures(external, tmp_path / "other")
