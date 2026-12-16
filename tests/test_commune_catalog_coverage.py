import json
from pathlib import Path

from data_core import seed, graph_integrity_report


def test_commune_catalog_contains_only_name_identity_fields_and_attribution(synthetic_commune_catalog):
    catalog=synthetic_commune_catalog
    assert catalog["count"]==3321
    assert catalog["license"]=="QA synthetic"
    assert catalog["data_as_of"]=="2026-01-01"
    assert len(catalog["units"])==3321
    expected={"code","name","type","province_code","province_name"}
    assert all(set(row)==expected for row in catalog["units"])
    assert len({row["code"] for row in catalog["units"]})==3321


def test_commune_catalog_is_complete_and_linked_to_all_34_provinces(verified_catalog_graph):
    graph=verified_catalog_graph
    provinces={str(r.get("code")):r for r in graph["administrative"] if len(str(r.get("code") or ""))==2}
    communes=[r for r in graph["administrative"] if len(str(r.get("code") or ""))==5]
    assert len(provinces)==34
    assert len(communes)==3321
    assert len({r["code"] for r in communes})==3321
    province_ids={p.get("admin_id") for p in provinces.values()}
    assert all(r.get("parent_admin_id") in province_ids for r in communes)
    counts={}
    for row in communes:
        counts[row["type"]]=counts.get(row["type"],0)+1
    assert counts=={"phường":709,"xã":2599,"đặc khu":13}
    assert graph_integrity_report(graph)["ok"] is True


def test_duplicate_commune_names_require_province_context_and_resolve_exactly(synthetic_commune_catalog):
    catalog=synthetic_commune_catalog
    grouped={}
    for row in catalog["units"]:
        grouped.setdefault(row["name"],[]).append(row)
    duplicate=next(rows for rows in grouped.values()
                   if len({r["province_code"] for r in rows})>1)
    records={"administrative":[
        {"admin_id":"adm:"+r["code"],"code":r["code"],"name":r["name"],
         "province_code":r["province_code"],"province_name":r["province_name"],
         "level":"commune","aliases":[]}
        for r in duplicate
    ]}
    from data_core_bridge import DataCoreBridge
    bridge=DataCoreBridge(lambda: None)
    assert bridge.resolve_admin_ids([{"name":duplicate[0]["name"]}],records)==[]
    for row in duplicate:
        assert bridge.resolve_admin_ids(
            [{"name":row["name"],"province_code":row["province_code"]}],records
        )==["adm:"+row["code"]]


def test_conflicting_province_hint_never_resolves_even_for_unique_name():
    from data_core_bridge import DataCoreBridge
    bridge=DataCoreBridge(lambda: None)
    records={"administrative":[
        {"admin_id":"adm:99999","name":"Xã Kiểm Thử Độc Nhất",
         "province_code":"68","province_name":"Tỉnh Lâm Đồng",
         "level":"commune","aliases":[]}
    ]}
    assert bridge.resolve_admin_ids(
        [{"name":"Xã Kiểm Thử Độc Nhất","province_code":"79"}],records
    )==[]


def test_commune_parent_names_match_canonical_34_province_catalog(synthetic_commune_catalog):
    root=Path(__file__).resolve().parents[1]
    catalog=synthetic_commune_catalog
    provinces=json.loads((root/"data"/"province_catalog_2026.json").read_text(encoding="utf-8"))["provinces"]
    names={str(p["code"]):p["name"] for p in provinces}
    assert all(row["province_name"]==names.get(str(row["province_code"]))
               for row in catalog["units"])


def test_candidate_old_to_current_crosswalk_is_complete_scoped_and_not_authoritative():
    root=Path(__file__).resolve().parents[1]
    index=json.loads((root/"data"/"warehouse"/"admin_crosswalk_candidates"/"index.json").read_text(encoding="utf-8"))
    catalog=json.loads((root/"data"/"warehouse"/"commune_catalog_2026.json").read_text(encoding="utf-8"))
    current_codes={str(row["code"]) for row in catalog["units"]}
    assert index["verification_status"]=="candidate_unverified_against_official_row_level_crosswalk"
    assert "không dùng làm căn cứ pháp lý" in index["usage_policy"]
    assert len(index["files"])==34
    records=[]
    for item in index["files"]:
        path=root/item["path"]
        payload=json.loads(path.read_text(encoding="utf-8"))
        assert payload["new_province_code"]==item["new_province_code"]
        assert len(payload["records"])==item["rows"]
        records.extend(payload["records"])
    assert len(records)==10618
    assert all(str(row["new_code"]) in current_codes for row in records)
    assert all(row["scope"] in {"whole","part","remainder","unknown"} for row in records)
    assert all(set(row)=={
        "old_code","old_name","old_district","old_province",
        "new_code","new_name","new_province_code","new_province_name","scope"
    } for row in records)
    assert sum(not row["old_code"] for row in records)==32
    assert sum(row["scope"]=="unknown" for row in records)==22
    assert index["counts"]["rows"]==len(records)


def test_clean_commune_reference_empty_and_explicit_identity_validation(tmp_path,monkeypatch,synthetic_commune_catalog):
    import pytest
    import knowledge_recognition as rec
    assert rec._commune_reference_rows()==[]
    root=tmp_path
    path=root/"data"/"warehouse"/"commune_catalog_2026.json"
    path.parent.mkdir(parents=True)
    monkeypatch.setattr(rec,"ROOT",root)
    assert rec._commune_reference_rows()==[]
    catalog=synthetic_commune_catalog
    path.write_text(json.dumps(catalog),encoding="utf-8")
    assert len(rec._commune_reference_rows())==3321
    catalog["units"][1]["code"]=catalog["units"][0]["code"]
    path.write_text(json.dumps(catalog),encoding="utf-8")
    with pytest.raises(ValueError,match="Invalid commune reference identity"):
        rec._commune_reference_rows()
    catalog["units"][1]["code"]="99999"
    catalog["units"][1]["province_name"]="QA incorrect parent"
    path.write_text(json.dumps(catalog),encoding="utf-8")
    with pytest.raises(ValueError,match="Invalid commune reference identity"):
        rec._commune_reference_rows()
    # Rehearse the actual warm index against isolated, synthetic inputs.
    # The seed and identity review files contain no historical payload.
    (root/"data"/"recognition_seed_v3.json").write_text(
        json.dumps({"entities":[]}),encoding="utf-8")
    (root/"data"/"warehouse"/"poi_identity_review_2026-12-06.json").write_text(
        json.dumps({"decisions":[]}),encoding="utf-8")
    unit=dict(catalog["units"][0],name="Xã QA định danh độc nhất")
    payload={"count":1,"units":[unit]}
    def replace_reference(value):
        temporary=path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value),encoding="utf-8")
        temporary.replace(path)
    key=rec.normalize(unit["name"])
    eid="adm-commune:"+unit["code"]
    rec.build_index.cache_clear()
    try:
        replace_reference(payload)
        index,_=rec.build_index()
        assert eid in index[False][key]
        assert rec.build_index()[0] is index
        replace_reference({"count":0,"units":[]})
        index,_=rec.build_index()
        assert key not in index[False]
        replace_reference(payload)
        assert eid in rec.build_index()[0][False][key]
        path.unlink()
        assert key not in rec.build_index()[0][False]
        replace_reference(payload)
        assert eid in rec.build_index()[0][False][key]
        replace_reference({"count":1,"units":[]})
        with pytest.raises(ValueError,match="Invalid commune reference inventory"):
            rec.build_index()
        replace_reference({"count":0,"units":[]})
        assert key not in rec.build_index()[0][False]
    finally:
        rec.build_index.cache_clear()

    # A seed is identity-only. Missing data must not revive old candidates;
    # duplicate IDs or bindings and publication-like statuses fail closed.
    seed_path=root/"data"/"recognition_seed_v3.json"
    row={"id":"qa:unique","name":"Nhân vật QA độc nhất","type":"PERSON",
         "aliases":["Tên QA độc nhất"],"topics":[],"status":"RECOGNITION_ONLY"}
    seed_path.unlink()
    assert rec._recognition_seed_rows()==[]
    try:
        seed_path.write_text(json.dumps({"entities":[row]}),encoding="utf-8")
        assert rec._recognition_seed_rows()==[row]
        assert row["id"] in rec.build_index()[0][False][rec.normalize(row["name"])]
        for invalid in ([row,row], [{**row,"status":"VERIFIED"}],
                        [{**row,"aliases":"not a list"}]):
            seed_path.write_text(json.dumps({"entities":invalid}),encoding="utf-8")
            with pytest.raises(ValueError,match="Invalid recognition seed identity"):
                rec.build_index()
        binding={"legacy_name":"QA địa danh","legacy_province":"QA tỉnh"}
        seed_path.write_text(json.dumps({"entities":[
            {**row,"context_binding":binding},
            {**row,"id":"qa:second","context_binding":binding}]}),encoding="utf-8")
        with pytest.raises(ValueError,match="Duplicate recognition context binding"):
            rec.build_index()
        seed_path.unlink()
        assert rec.normalize(row["name"]) not in rec.build_index()[0][False]
    finally:
        rec.build_index.cache_clear()

    # Exercise actual alias intake and ensure mutable returned topic lists
    # cannot alter the cached recognition identity for subsequent requests.
    from copy import deepcopy
    original_root=Path(__file__).resolve().parents[1]
    for filename in ("knowledge_taxonomy_v3.json","knowledge_deep_facets_v1.json"):
        (root/"data"/filename).write_bytes((original_root/"data"/filename).read_bytes())
    rec.taxonomy.cache_clear()
    rec.deep_facets.cache_clear()
    review_path=root/"data"/"warehouse"/"poi_identity_review_2026-12-06.json"
    row["topics"]=["topic:15"]
    seed_path.write_text(json.dumps({"entities":[row]}),encoding="utf-8")
    alias="Bí danh QA độc nhất"
    decision={"relation":"SAME_ENTITY_CONFIRMED_FOR_SEARCH",
              "canonical_name":row["name"],"aliases":[alias]}
    try:
        review_path.write_text(json.dumps({"decisions":[decision]}),encoding="utf-8")
        result=rec.recognize(alias)
        assert [e["entity_id"] for e in result["entities"]]==[row["id"]]
        before=deepcopy(result["entities"])
        result["entities"][0]["topics"].append("topic:qa-tampered")
        assert rec.recognize(alias)["entities"]==before
        review_path.write_text(json.dumps({"decisions":[{**decision,"aliases":"invalid"}]}),encoding="utf-8")
        with pytest.raises(ValueError,match="Invalid search identity decision"):
            rec.build_index()
        review_path.unlink()
        assert rec._search_identity_decisions()==[]
        assert rec.normalize(alias) not in rec.build_index()[0][False]
    finally:
        rec.build_index.cache_clear()
        rec.taxonomy.cache_clear()
        rec.deep_facets.cache_clear()
