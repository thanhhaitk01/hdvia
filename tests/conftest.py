

import pytest
import json
from pathlib import Path

@pytest.fixture
def synthetic_commune_catalog():
    # Preserve cardinality/type/parent and duplicate-name contracts using
    # generated QA identifiers, not the retired real commune records.
    from province_data import PROVINCES_CURRENT
    parents=sorted(PROVINCES_CURRENT,key=lambda p:str(p["code"]))
    assert len(parents)==34
    units=[]
    for i,kind in enumerate(["Xã"]*2599+["Phường"]*709+["Đặc khu"]*13):
        parent=parents[i%len(parents)]
        label="Xã QA trùng tên" if i<2 else f"{kind} QA {i+1}"
        units.append({"code":str(10000+i),"name":label,"type":kind,
                      "province_code":str(parent["code"]),"province_name":parent["name"]})
    return {"count":len(units),"units":units,"version":"qa-fixture",
            "license":"QA synthetic","data_as_of":"2026-01-01",
            "built_at":"2026-01-01","official_source_url":"https://example.invalid/qa",
            "dataset_source_url":"https://example.invalid/qa",
            "verification_status":"PENDING_OFFICIAL_RECONCILIATION"}


@pytest.fixture
def verified_catalog_graph(tmp_path, monkeypatch,synthetic_commune_catalog):
    import data_core
    catalog=synthetic_commune_catalog
    # Synthetic authorization for exercising the success path only.
    # This does NOT attest that the real catalog is verified.
    catalog["verification_status"]="OFFICIAL_VERIFIED"
    local=tmp_path/"verified-fixture.json"
    local.write_text(json.dumps(catalog,ensure_ascii=False),encoding="utf-8")
    monkeypatch.setattr(data_core,"COMMUNE_CATALOG",str(local))
    # The release seed is intentionally empty. Build temporary parent
    # records from the existing name-only catalog for this explicit graph
    # rehearsal, never from an archived or production warehouse.
    parents={}
    for row in catalog["units"]:
        code=str(row["province_code"])
        name=row["province_name"]
        parent={"admin_id":"adm:"+code,"code":code,"name":name,
                "admin_level":"province","region":"QA fixture"}
        assert parents.setdefault(code,parent)==parent
    assert len(parents)==34
    # Each synthetic parent needs its own provenance; seed() adds commune
    # lineage only. Never satisfy the integrity check by weakening it or
    # restoring historical records.
    parent_lineage=[
        {"lineage_id":"lin:administrative:"+row["admin_id"],
         "record_ref":"administrative:"+row["admin_id"],
         "source":"https://example.invalid/qa",
         "source_type":"QA_SYNTHETIC",
         "collected_at":"2026-01-01T00:00:00Z",
         "version":"qa-fixture","confidence":"SYNTHETIC_ONLY",
         "license":"QA synthetic","status":"ACTIVE"}
        for row in parents.values()
    ]
    parent_graph={k:[] for k in data_core.COLLECTIONS}
    parent_graph["administrative"]=list(parents.values())
    parent_graph["lineage"]=parent_lineage
    parent_seed=tmp_path/"parent-fixture.json"
    parent_seed.write_text(json.dumps(parent_graph,ensure_ascii=False),encoding="utf-8")
    monkeypatch.setattr(data_core,"SEED",str(parent_seed))
    return data_core.seed()


# These exact cases inject fake provider responses; the full regression
# intentionally disables live providers. Exercise the enabled branches only
# for these fixtures, while denying socket connections and restoring all flags
# after each test. No application configuration or assertion is relaxed.
@pytest.fixture(autouse=True)
def isolated_injected_provider_flags(request, monkeypatch):
    import socket
    fusion_cases = {
        "test_fusion_builds_one_unified_live_package",
        "test_fusion_isolates_provider_failure",
        "test_fusion_respects_place_budget",
        "test_entity_resolution_bridges_vietnamese_landmark_to_wikidata",
    }
    module = request.node.path.name
    case = request.node.originalname if hasattr(request.node, "originalname") else request.node.name
    fusion = module == "test_journey_data_fusion_1148.py" and case in fusion_cases
    weather = module == "test_open_api_adapters_1144.py" and case == "test_weather_adapter_normalizes_public_response"
    if not (fusion or weather):
        return
    if fusion:
        monkeypatch.setenv("HDVIA_JOURNEY_LIVE_FUSION", "true")
    if weather:
        monkeypatch.setenv("HDVIA_LIVE_WEATHER", "true")
    def deny(*args, **kwargs):
        raise RuntimeError("Network forbidden in injected-provider fixture")
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
