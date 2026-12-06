from pathlib import Path

from warehouse import COLLECTIONS as LEGACY_COLLECTIONS
from data_core import COLLECTIONS as CORE_COLLECTIONS


def test_legacy_and_core_store_contract_is_explicit_and_nonduplicative():
    legacy = set(LEGACY_COLLECTIONS)
    core = set(CORE_COLLECTIONS)
    assert len(legacy) == 5
    assert len(core) == 8
    assert legacy & core == {"destinations", "knowledge", "experiences"}
    assert len(legacy | core) == 10


def test_both_store_families_persist_through_one_runtime_record_table():
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS warehouse_records" in source
    assert "warehouse_records(kind,payload_json,status,created_by,created_at,updated_at)" in source
    bridge = (Path(__file__).resolve().parents[1] / "data_core_bridge.py").read_text(encoding="utf-8")
    assert 'FROM warehouse_records ' in bridge
    assert "WHERE kind=?" in bridge
