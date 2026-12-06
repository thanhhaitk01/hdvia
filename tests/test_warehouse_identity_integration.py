import json
import sqlite3
from data_core import seed, graph_integrity_report
from warehouse_bootstrap import insert_missing_warehouse_records

def test_contextual_identity_preserves_revisions_and_restarts():
    c=sqlite3.connect(":memory:")
    c.execute("CREATE TABLE warehouse_records(kind TEXT,payload_json TEXT,status TEXT,created_by INTEGER,created_at TEXT,updated_at TEXT)")
    rows=[{"knowledge_id":"kn:1","title":"Di sản","place":"Huế"},{"knowledge_id":"kn:2","title":"Di sản","place":"Huế"},{"title":"Di sản","place":"Hội An"}]
    kw=dict(kind="knowledge",id_field="knowledge_id",identity_groups=(("knowledge_id",),("title","place")),records=rows,admin_id=1,now=lambda:"2026-12-06")
    assert insert_missing_warehouse_records(c,**kw)==3
    assert insert_missing_warehouse_records(c,**kw)==0
    assert c.execute("SELECT COUNT(*) FROM warehouse_records").fetchone()[0]==3

def test_legacy_row_does_not_prevent_linked_core_identity():
    c=sqlite3.connect(":memory:")
    c.execute("CREATE TABLE warehouse_records(kind TEXT,payload_json TEXT,status TEXT,created_by INTEGER,created_at TEXT,updated_at TEXT)")
    kw=dict(kind="destinations",admin_id=1,now=lambda:"2026-12-06")
    assert insert_missing_warehouse_records(c,**kw,id_field="slug",records=[{"slug":"hoi-an","name":"Hội An"}])==1
    assert insert_missing_warehouse_records(c,**kw,id_field="destination_id",records=[{"destination_id":"dst:hoi-an","slug":"hoi-an"}])==1
    assert insert_missing_warehouse_records(c,**kw,id_field="destination_id",records=[{"destination_id":"dst:hoi-an","slug":"hoi-an"}])==0

def test_existing_autonomous_knowledge_graph_integrity():
    from pathlib import Path
    base=seed()
    auto=json.loads((Path(__file__).resolve().parents[1]/"data/warehouse/auto_seed.json").read_text(encoding="utf-8"))["core"]
    combined={k:base[k]+auto.get(k,[]) for k in base}
    assert graph_integrity_report(combined)["ok"]
    assert len({r["knowledge_id"] for r in combined["knowledge"]})==len(combined["knowledge"])
