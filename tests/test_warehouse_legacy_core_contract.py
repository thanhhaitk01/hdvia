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
    from persistent_db import PersistentConnection
    from web_schema import create_web_schema

    connection = PersistentConnection(":memory:", backend="sqlite")
    try:
        create_web_schema(connection, now=lambda: "2026-12-19T00:00:00Z")
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(warehouse_records)").fetchall()}
        assert {"id", "kind", "payload_json", "status", "created_by", "created_at", "updated_at"} <= columns
    finally:
        connection.close()
    root = Path(__file__).resolve().parents[1]
    source = (root / "app.py").read_text(encoding="utf-8")
    assert "warehouse_records(kind,payload_json,status,created_by,created_at,updated_at)" in source
    bridge = (root / "data_core_bridge.py").read_text(encoding="utf-8")
    assert 'FROM warehouse_records ' in bridge
    assert "WHERE kind=?" in bridge
