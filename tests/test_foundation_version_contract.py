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
    assert report["technology_groups"]==10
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
    empty_containers = {"data/acquisition/event_reference_leads_v1.json":{"records":[]},"data/acquisition/wikidata_reference_extract_v1.json":{"records":[]},"data/warehouse/poi_name_candidates_v1.json":{"candidates":[]},"data/warehouse/coordinate_index.json":{"records":{}},"data/poi_name_catalog_candidates.json":{"names":[],"rejected_non_place_labels":[]},"data/warehouse/poi_identity_review_2026-12-06.json":{"decisions":[]},"data/maps/admin-index-v1.candidate.json":{"provinces":[],"communes":[],"source_blobs":[]},"data/warehouse/admin_crosswalk_candidates/index.json":{"files":[]}}
    import json
    for name, fields in empty_containers.items():
        path=tmp_path/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(fields))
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

    p.write_text('{"updated_at":null,"stores":{}}')
    old=tmp_path/"data/warehouse/poi_name_candidates_v1.json"
    old.write_text('{"candidates":[{"candidate_id":"qa:old"}]}')
    with pytest.raises(ValueError,match="Inherited reference payload"):
        validate_clean_packaged_state(tmp_path)


def test_operational_seed_injection_rejected(tmp_path):
    import json
    from qa.foundation_version_contract import EMPTY_KNOWLEDGE_FIELDS, validate_empty_knowledge
    for name,fields in EMPTY_KNOWLEDGE_FIELDS.items():
        p=tmp_path/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(fields),encoding="utf8")
    assert validate_empty_knowledge(tmp_path)
    p=tmp_path/"data/warehouse/typed_knowledge_seed_v3.json"
    p.write_text('{"records":[{"id":"qa:unexpected"}]}',encoding="utf8")
    with pytest.raises(ValueError,match="Inherited operational knowledge"):
        validate_empty_knowledge(tmp_path)
    p.write_text('{"records":[]}',encoding="utf8")
    p=tmp_path/"data/warehouse/validated_knowledge.jsonl"
    p.touch()
    with pytest.raises(ValueError,match="Inherited published ledger"):
        validate_empty_knowledge(tmp_path)


@pytest.mark.parametrize("filename", ["geo_temporal_intelligence.py", "journey_data_fusion.py",
                                      "api_adapters.py", "map_release.py", "map_tile_release.py",
                                      "journey_engine/engine.py", "qa/workflow_inventory_v1.json"])
def test_geography_runtime_changes_invalidate_bundle(filename, monkeypatch):
    original = Path.read_bytes
    before = inspect(ROOT)["bundle_sha256"]

    def modified(path):
        data = original(path)
        if path == ROOT / filename:
            return data + b"\n# synthetic runtime change\n"
        return data

    monkeypatch.setattr(Path, "read_bytes", modified)
    assert inspect(ROOT)["bundle_sha256"] != before
