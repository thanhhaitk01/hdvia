

import pytest
import json
from pathlib import Path


@pytest.fixture
def mock_research_root(tmp_path, monkeypatch):
    """Run fixture collectors with local checkpoints and the network blocked."""
    from selfqa_feedback_loop import offline

    with offline(), monkeypatch.context() as isolated:
        isolated.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
        isolated.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
        isolated.setenv("HDVIA_AUTOMATION_STOP", "0")
        yield tmp_path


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
def synthetic_linked_graph(tmp_path, monkeypatch, synthetic_commune_catalog):
    """Complete, temporary eight-domain graph; no historical facts are restored."""
    import data_core as d
    graph={k:[] for k in d.COLLECTIONS}
    def add(kind, **fields):
        row=d.validate(kind, fields)
        graph[kind].append(row)
        graph["lineage"].append(d.lineage_for(kind,row[d.ID_FIELDS[kind]],
            source="https://example.invalid/qa",source_type="QA_SYNTHETIC",
            confidence="SYNTHETIC_ONLY",version="qa-fixture"))
        return row
    parents={r["province_code"]:r["province_name"] for r in synthetic_commune_catalog["units"]}
    assert len(parents)==34
    for code,name in parents.items():
        add("administrative",admin_id="adm:"+code,code=code,slug="qa-"+code,
            name=name,type="province",region="QA",effective_from="2025-07-01",admin_level="province")
    # These names exercise the established journey identity contract. All
    # linked content and observations are invented QA markers, not facts.
    destinations=[("da-nang","Đà Nẵng","48"),("hoi-an","Hội An","48"),("hue","Huế","46")]
    destinations += [(f"qa-{i}",f"Điểm QA {i}",code)
                     for i,code in enumerate(sorted(parents)[:7],1)]
    for slug,name,code in destinations:
        dest="dst:"+slug
        scope={"destination_id":dest,"admin_id":"adm:"+code}
        source="https://example.invalid/qa"
        add("destinations",**scope,slug=slug,name=name,province_code=code,type="QA",
            overview="SYNTHETIC QA ONLY")
        add("knowledge",**scope,title="QA "+name,place=name,content="SYNTHETIC QA ONLY",source=source)
        add("experiences",**scope,title="QA "+name,place=name,content="SYNTHETIC QA ONLY",source=source,
            confidence="RULE_BASED",experience_kind="PLANNING_GUIDANCE_NOT_FIELD_REPORT")
        add("weather_risk",**scope,location_code=slug,observed_at="2026-01-01T00:00:00Z",
            forecast_type="QA_FIXTURE",risk_level="LOW")
        add("market",**scope,segment="PRODUCT_FIT",market="QA",insight="SYNTHETIC QA ONLY",
            source=source,demand_signal="NOT_MEASURED",confidence="REFERENCE_ONLY")
    add("journeys",journey_id="jny:da-nang-hoi-an-hue-4d",title="QA itinerary",
        destination_ids=["dst:da-nang","dst:hoi-an","dst:hue"],locations=["Đà Nẵng","Hội An","Huế"],
        source="https://example.invalid/qa")
    path=tmp_path/"linked-fixture.json"
    path.write_text(json.dumps(graph,ensure_ascii=False),encoding="utf-8")
    monkeypatch.setattr(d,"SEED",str(path))
    return d.seed()


@pytest.fixture
def verified_catalog_graph(tmp_path, monkeypatch,synthetic_commune_catalog,synthetic_linked_graph):
    import data_core
    # Synthetic authorization only; real catalog remains unverified.
    catalog=synthetic_commune_catalog
    catalog["verification_status"]="OFFICIAL_VERIFIED"
    local=tmp_path/"verified-fixture.json"
    local.write_text(json.dumps(catalog,ensure_ascii=False),encoding="utf-8")
    monkeypatch.setattr(data_core,"COMMUNE_CATALOG",str(local))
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

@pytest.fixture
def synthetic_transport_inventory(tmp_path, monkeypatch):
    """A test-only inventory of equal cardinality with no real transport evidence."""
    from journey_engine import transport_site_review as review
    root = tmp_path / "transport-fixture"
    monkeypatch.setattr(review, "ROOT", root)
    policy = "REVIEW_REQUIRED_NO_ROUTING_OR_PUBLICATION"
    def write(path, payload):
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
    def coordinate(scope):
        return {"scope":scope, "latitude":1.2, "longitude":2.3,
                "source_url":"https://example.invalid/qa", "locator":"Synthetic test only",
                "observed_on":"2026-01-01"}
    leads = []
    for mode, size, prefix in (("air",24,"Sân bay"), ("rail",38,"Ga"),
                               ("water",9,"Cảng"), ("bus",8,"Bến xe")):
        rows = []
        for index in range(size):
            # Two special rail records exercise mixed scope and historical datum.
            # These are artificial identifiers, not real stations or locations.
            suffix = (("qa-mixed" if index == 0 else "qa-historic") if mode == "rail" and index < 2 else f"qa-{index:03}")
            cid = f"transport-lead:{mode}:{suffix}"
            name = f"{prefix} QA {index}"
            source = {"source":"QA", "url":"https://example.invalid/qa",
                      "locator":name, "evidence_status":"SYNTHETIC_TEST_ONLY"}
            leads.append({"candidate_id":cid,"canonical_name_candidate":name,
                          "source_reference":source, "publication_status":"NOT_PUBLISHED",
                          "identity_resolution_status":"UNRESOLVED","route_ready":False})
            row = {"candidate_id":cid,"identity_source":source,
                   "observed_on":"2026-01-01","review_status":"REVIEW_REQUIRED",
                   "publication_status":"NOT_PUBLISHED","route_ready":False,
                   "service_status":"UNCONFIRMED"}
            if mode == "rail":
                obs = [coordinate("RAIL_STATION_MAP_NODE_REFERENCE")]
                if index == 0:
                    obs = [coordinate("OPERATOR_PUBLIC_DIRECTIONS_TARGET"),
                           coordinate("RAIL_STATION_MAP_NODE_REFERENCE"),
                           coordinate("STATION_BUILDING_MAP_REFERENCE")]
                elif index == 1:
                    obs = [{**coordinate("HISTORICAL_GAZETTEER_CENTER_REFERENCE"),
                            "coordinate_datum":"NOT_VERIFIED_FOR_WGS84_ROUTING",
                            "original_coordinates_dms":{"latitude":"1°12′","longitude":"2°18′"},
                            "historical_administrative_label":"Historical QA locality"}]
                row.update(coordinate_observations=obs,
                           coordinate_review_status="MAP_REFERENCE_ONLY_PUBLIC_PICKUP_UNCONFIRMED",
                           coordinate_review_note="Synthetic test only")
            rows.append(row)
        write(review.STAGED_EVIDENCE_FILES[mode], {"policy":policy,"records":rows})
    write("data/warehouse/poi_name_candidates_v1.json",
          {"candidates":[{"candidate_id":"qa:unlinked","canonical_name_candidate":"Ga QA độc lập"}]})
    write("data/staging/beta3/transport_source_leads_2026-12-09.json", {"policy":policy,"candidates":leads})
    return root
