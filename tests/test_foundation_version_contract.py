"""Detect version drift without renaming internal engine protocols."""
from pathlib import Path
from unittest.mock import patch
import shutil
import pytest
from qa.foundation_version_contract import inspect, pins

ROOT = Path(__file__).resolve().parents[1]

def test_release_bundle_consistency():
    report=inspect(ROOT)
    assert report["release"]=="1.0.0"
    assert (report["brain_capabilities"],report["support_departments"],report["ability_groups"],report["processes"])==(8,5,12,28)
    assert len(report["bundle_sha256"])==64
    assert not report["runtime_verified"] and not report["release_authorized"]
    assert report["runtime_dependencies"]["pypdf"][1]=="7.3.0"

@pytest.mark.parametrize("lines",[["Flask>=3"],["Flask==3.1.0","flask==3.1.0"]])
def test_invalid_dependency_pins(lines):
    with pytest.raises(ValueError):
        pins(lines)

def test_release_and_dependency_drift_rejected(tmp_path):
    for name in ("VERSION","pyproject.toml","package.json",".python-version","requirements.txt"):
        shutil.copyfile(ROOT/name,tmp_path/name)
    (tmp_path/"VERSION").write_text("2.4.2.3")
    with pytest.raises(ValueError,match="Release metadata mismatch"):
        inspect(tmp_path)
    (tmp_path/"VERSION").write_text("1.0.0")
    (tmp_path/"requirements.txt").write_text("Flask==3.1.0")
    with pytest.raises(ValueError,match="Runtime dependency declarations differ"):
        inspect(tmp_path)


def test_retired_operational_snapshots_rejected(tmp_path):
    from qa.foundation_version_contract import validate_clean_packaged_state, RETIRED_STATE_FILES
    p=tmp_path/"data/system/manifest.json"
    p.parent.mkdir(parents=True)
    p.write_text('{"updated_at":null,"stores":{}}')
    assert validate_clean_packaged_state(tmp_path)
    for name in [*RETIRED_STATE_FILES, "data/system/workflow_state/old.json",
                 "data/staging/phase2-legacy/old.json"]:
        old=tmp_path/name
        old.parent.mkdir(parents=True,exist_ok=True)
        old.write_text("{}")
        with pytest.raises(ValueError,match="Retired operational snapshots"):
            validate_clean_packaged_state(tmp_path)
        old.unlink()
    p.write_text('{"updated_at":"historical","stores":{"old":{}}}')
    with pytest.raises(ValueError,match="inherited operational state"):
        validate_clean_packaged_state(tmp_path)
