import json
from pathlib import Path

from knowledge_health import KnowledgeHealth


def test_health_normalizes_persisted_legacy_and_linked_records():
    rows = [
        {
            "kind": "knowledge",
            "status": "ACTIVE",
            "updated_at": "2026-12-05T00:00:00Z",
            "payload_json": json.dumps({
                "knowledge_id": "kn:hoi-an",
                "destination_id": "dst:hoi-an",
                "place": "Hội An",
                "content": "Hội An là đô thị di sản và thương cảng cổ.",
                "source": "HDVIA curated seed",
                "status": "ACTIVE",
            }),
        },
        {
            "kind": "guide_scripts",
            "status": "PUBLISHED",
            "updated_at": "2026-12-04T00:00:00Z",
            "payload_json": json.dumps({
                "title": "Thuyết minh Chùa Cầu",
                "place": "Hội An",
                "content": "Chùa Cầu là công trình kiến trúc tiêu biểu của phố cổ.",
                "source": "HDVIA guide seed",
            }),
        },
        {
            "kind": "knowledge",
            "status": "CANDIDATE",
            "payload_json": json.dumps({"place": "Huế", "content": "Chưa được duyệt."}),
        },
        {
            "kind": "knowledge",
            "status": "ACTIVE",
            "payload_json": "{malformed",
        },
    ]

    records = KnowledgeHealth.normalize_records(rows)
    assert len(records) == 2
    assert records[0]["entity_id"] == "dst:hoi-an"
    assert records[0]["answer"] == "Hội An là đô thị di sản và thương cảng cổ."
    assert records[1]["entity_id"] == "Hội An"
    score = KnowledgeHealth().score(records)
    assert score["records"] == 2
    assert score["coverage"] == 1.0
    assert score["provenance"] == 1.0


def test_shared_warehouse_seed_bootstrap_uses_stable_ids_not_kind_counts():
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    core_start = source.index("core_seed_data = core_seed()")
    core_end = source.index("# Additive autonomous knowledge/media bootstrap", core_start)
    core_block = source[core_start:core_end]
    assert "CORE_ID_FIELDS[kind]" in core_block
    assert "existing_ids" in core_block
    assert "COUNT(*)" not in core_block

    legacy_start = source.index("seed = warehouse_seed()")
    legacy_end = source.index("# Additive bootstrap for the linked 8-domain data core", legacy_start)
    legacy_block = source[legacy_start:legacy_end]
    assert "legacy_id_fields" in legacy_block
    assert "existing_ids" in legacy_block
    assert "COUNT(*)" not in legacy_block


def test_health_endpoint_scores_real_active_warehouse_rows():
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    route_start = source.index("def hdvia_intelligence_health():")
    route_end = source.index("@app.route(\"/api/hdvia/intelligence/learning-loop\"", route_start)
    block = source[route_start:route_end]
    assert "SELECT kind,payload_json,status,updated_at FROM warehouse_records" in block
    assert "normalize_records(rows)" in block
    assert "hdvia21_orchestrator.health(health_records)" in block
