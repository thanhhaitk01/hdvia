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


def test_bridge_resolves_commune_name_and_parent_but_not_parent_knowledge_as_commune_fact():
    class C:
        def execute(self,q,params):
            import json
            rows=[{"payload_json":json.dumps(x)} for x in seed().get(params[0],[])]
            class R:
                def fetchall(self): return rows
            return R()
        def close(self): pass
    bridge=DataCoreBridge(lambda:C())
    result=bridge.enrich_journey({"places":[{"name":"Phường Ba Đình"}]})
    assert result["data_core"]["linked"] is True
    assert "adm:00004" in result["data_core"]["administrative_ids"]
    admins={r["admin_id"]:r for r in result["data_context"]["administrative"]}
    assert admins["adm:00004"]["parent_admin_id"]=="adm:01"
    assert "adm:01" in admins
    assert result["data_context"]["knowledge"]==[]


def test_bridge_does_not_guess_duplicate_commune_names_without_province_hint():
    from collections import defaultdict
    graph=seed()
    grouped=defaultdict(list)
    for row in graph["administrative"]:
        if len(str(row.get("code") or ""))==5:
            grouped[row["name"]].append(row)
    duplicate=next((name,items) for name,items in grouped.items()
                   if len(items)>1 and len({x.get("province_code") for x in items})>1)
    name,items=duplicate
    class C:
        def execute(self,q,params):
            import json
            rows=[{"payload_json":json.dumps(x)} for x in graph.get(params[0],[])]
            class R:
                def fetchall(self): return rows
            return R()
        def close(self): pass
    bridge=DataCoreBridge(lambda:C())
    ambiguous=bridge.enrich_journey({"places":[{"name":name}]})
    assert ambiguous["data_core"]["administrative_ids"]==[]
    selected=items[0]
    disambiguated=bridge.enrich_journey({"places":[{"name":name,"province_code":selected["province_code"]}]})
    assert selected["admin_id"] in disambiguated["data_core"]["administrative_ids"]


def test_destination_alias_collision_requires_parent_context():
    bridge = DataCoreBridge(lambda: None)
    records = {
        "destinations": [
            {"destination_id": "dst:north", "name": "Bến cổ", "slug": "ben-co", "province_code": "01", "province": "Hà Nội"},
            {"destination_id": "dst:south", "name": "Bến cổ", "slug": "ben-co-south", "province_code": "79", "province": "TP Hồ Chí Minh"},
        ]
    }
    assert bridge.resolve_destination_ids([{"name": "Bến cổ"}], records) == []
    assert bridge.resolve_destination_ids(
        [{"name": "Bến cổ", "province_code": "79"}], records
    ) == ["dst:south"]
    assert bridge.resolve_destination_ids(
        [{"name": "Bến cổ", "province_code": "01", "province": "TP Hồ Chí Minh"}], records
    ) == []


def test_repeated_alias_within_same_admin_record_is_not_false_ambiguity():
    bridge = DataCoreBridge(lambda: None)
    records = {
        "administrative": [
            {
                "admin_id": "adm:01",
                "name": "Phường Trung Tâm",
                "slug": "phuong-trung-tam",
                "aliases": ["Phường Trung Tâm", "phuong-trung-tam"],
                "province_code": "01",
                "province_name": "Thành phố Hà Nội",
            }
        ]
    }
    assert bridge.resolve_admin_ids(
        [{"name": "Phường Trung Tâm", "province_code": "01"}], records
    ) == ["adm:01"]
