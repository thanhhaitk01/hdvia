import os,sys
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from data_core_bridge import DataCoreBridge
from data_core import seed

def test_bridge_resolves_multi_stop_journey_to_linked_domains():
    class C:
        def execute(self, q, params):
            kind=params[0]
            rows=[{"payload_json":__import__('json').dumps(x)} for x in seed().get(kind,[])]
            class R:
                def fetchall(self): return rows
            return R()
        def close(self): pass
    b=DataCoreBridge(lambda:C())
    result=b.enrich_journey({"title":"Đà Nẵng - Hội An - Huế","places":[{"name":"Đà Nẵng"},{"name":"Hội An"},{"name":"Huế"}]})
    assert result["data_core"]["linked"] is True
    assert set(result["data_core"]["destination_ids"])=={"dst:da-nang","dst:hoi-an","dst:hue"}
    assert result["data_core"]["counts"]["knowledge"] >= 3
    assert result["data_core"]["counts"]["experiences"] >= 2
    assert result["data_core"]["counts"]["market"] >= 2
    assert result["data_core"]["counts"]["lineage"] >= 1

def test_bridge_does_not_invent_destination_links():
    class C:
        def execute(self,q,params):
            rows=[{"payload_json":__import__('json').dumps(x)} for x in seed().get(params[0],[])]
            class R:
                def fetchall(self): return rows
            return R()
        def close(self): pass
    b=DataCoreBridge(lambda:C())
    result=b.enrich_journey({"places":[{"name":"Một điểm chưa có trong kho"}]})
    assert result["data_core"]["linked"] is False
    assert all(v==0 for v in result["data_core"]["counts"].values())


def test_pending_commune_snapshot_is_not_seeded_into_runtime():
    import json
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    catalog=json.loads((root/"data/warehouse/commune_catalog_2026.json").read_text(encoding="utf-8"))
    graph=seed()
    assert catalog["verification_status"]=="PENDING_OFFICIAL_RECONCILIATION"
    assert catalog["type_counts"]=={"Phường":709,"Xã":2599,"Đặc khu":13}
    assert len([r for r in graph["administrative"] if r.get("admin_level") in {"commune","special_zone"}])==0


def test_duplicate_commune_names_require_province_disambiguation():
    import json
    from collections import defaultdict
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    catalog=json.loads((root/"data/warehouse/commune_catalog_2026.json").read_text(encoding="utf-8"))
    grouped=defaultdict(list)
    for row in catalog["units"]:
        grouped[row["name"]].append(row)
    duplicates=[(name,rows) for name,rows in grouped.items() if len(rows)>1]
    assert duplicates
    assert all(len({r["province_code"] for r in rows})==len(rows) for _,rows in duplicates)
    name,rows=duplicates[0]
    records={"administrative":[
        {"admin_id":"adm:"+r["code"],"admin_level":"commune","name":r["name"],
         "slug":"xa-"+r["code"],"province_code":r["province_code"],
         "province_name":r["province_name"]}
        for r in rows
    ]}
    bridge=DataCoreBridge(lambda:None)
    assert bridge.resolve_admin_ids([{"name":name}],records)==[]
    chosen=rows[0]
    assert bridge.resolve_admin_ids(
        [{"name":name,"province_code":chosen["province_code"]}],records
    )==["adm:"+chosen["code"]]


def test_commune_context_displays_parent_and_labels_parent_facts():
    from data_core import COLLECTIONS, resolve_context
    records={kind:[] for kind in COLLECTIONS}
    records["administrative"]=[
        {"admin_id":"adm:01","code":"01","name":"Thành phố Hà Nội","admin_level":"province"},
        {"admin_id":"adm:00004","code":"00004","name":"Phường Ba Đình","admin_level":"commune","parent_admin_id":"adm:01"},
    ]
    records["knowledge"]=[
        {"knowledge_id":"kn:province","admin_id":"adm:01","title":"Tri thức cấp tỉnh"},
        {"knowledge_id":"kn:commune","admin_id":"adm:00004","title":"Tri thức cấp phường"},
    ]
    graph=resolve_context(records,admin_ids=["adm:00004"])
    assert {r["admin_id"] for r in graph["administrative"]}=={"adm:01","adm:00004"}
    scopes={r["knowledge_id"]:r["_context_scope"] for r in graph["knowledge"]}
    assert scopes=={"kn:province":"parent_admin_context","kn:commune":"direct_admin"}

def test_parent_knowledge_is_available_with_explicit_parent_scope():
    from data_core import COLLECTIONS, resolve_context
    records={kind:[] for kind in COLLECTIONS}
    records["administrative"]=[
        {"admin_id":"adm:01","code":"01","name":"Thành phố Hà Nội","admin_level":"province"},
        {"admin_id":"adm:00004","code":"00004","name":"Phường Ba Đình","admin_level":"commune","parent_admin_id":"adm:01"},
    ]
    records["knowledge"]=[
        {"knowledge_id":"kn:province","admin_id":"adm:01","title":"Tri thức cấp tỉnh"},
        {"knowledge_id":"kn:commune","admin_id":"adm:00004","title":"Tri thức cấp phường"},
    ]
    graph=resolve_context(records,admin_ids=["adm:00004"])
    scopes={r["knowledge_id"]:r["_context_scope"] for r in graph["knowledge"]}
    assert scopes=={"kn:province":"parent_admin_context","kn:commune":"direct_admin"}


def test_destination_context_does_not_leak_sibling_destination_records():
    from data_core import COLLECTIONS, resolve_context
    records={kind:[] for kind in COLLECTIONS}
    records["administrative"]=[{"admin_id":"adm:48","code":"48","name":"Thành phố Đà Nẵng","admin_level":"province"}]
    records["destinations"]=[
        {"destination_id":"dst:da-nang","admin_id":"adm:48","name":"Đà Nẵng"},
        {"destination_id":"dst:hoi-an","admin_id":"adm:48","name":"Hội An"},
    ]
    records["knowledge"]=[
        {"knowledge_id":"kn:danang","destination_id":"dst:da-nang","admin_id":"adm:48","title":"Tri thức Đà Nẵng"},
        {"knowledge_id":"kn:hoian","destination_id":"dst:hoi-an","admin_id":"adm:48","title":"Tri thức Hội An"},
        {"knowledge_id":"kn:province","admin_id":"adm:48","title":"Tri thức cấp tỉnh"},
    ]
    graph=resolve_context(records,destination_id="dst:da-nang")
    assert [r["knowledge_id"] for r in graph["knowledge"]]==["kn:danang","kn:province"]
    scopes={r["knowledge_id"]:r["_context_scope"] for r in graph["knowledge"]}
    assert scopes=={"kn:danang":"destination_context","kn:province":"parent_admin_context"}

def test_bridge_filters_legacy_rows_and_merges_only_compatible_duplicates():
    import json
    from data_core import COLLECTIONS
    records={kind:[] for kind in COLLECTIONS}
    records["destinations"]=[
        {"destination_id":"dst:one","name":"Điểm Một","admin_id":"adm:01"},
        {"slug":"legacy-one","name":"Điểm cũ không có core ID"},
    ]
    records["knowledge"]=[
        {"knowledge_id":"kn:one","title":"Tri thức Một","admin_id":None,"content":"same fact"},
        {"knowledge_id":"kn:one","title":"Tri thức Một","admin_id":"adm:01","content":"same fact"},
        {"knowledge_id":"kn:conflict","title":"Bản A","content":"nội dung A"},
        {"knowledge_id":"kn:conflict","title":"Bản B","content":"nội dung B"},
    ]
    records["lineage"]=[
        {"lineage_id":"lin:one","record_ref":"knowledge:kn:one","source":"source-a"},
        {"lineage_id":"lin:one","record_ref":"knowledge:kn:one","source":"source-a"},
    ]
    class FakeConnection:
        def execute(self, query, params):
            rows=[{"payload_json":json.dumps(x,ensure_ascii=False)} for x in records[params[0]]]
            class Result:
                def fetchall(self): return rows
            return Result()
        def close(self): pass
    graph=DataCoreBridge(lambda:FakeConnection()).load_active()
    assert len(graph["destinations"])==1
    assert graph["destinations"][0]["destination_id"]=="dst:one"
    compatible=[r for r in graph["knowledge"] if r["knowledge_id"]=="kn:one"]
    assert len(compatible)==1
    assert compatible[0]["admin_id"]=="adm:01"
    conflicting=[r for r in graph["knowledge"] if r["knowledge_id"]=="kn:conflict"]
    assert len(conflicting)==2
    assert len(graph["lineage"])==1
