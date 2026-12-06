import json
from pathlib import Path

from data_core import seed, graph_integrity_report


def test_commune_catalog_contains_only_name_identity_fields_and_attribution():
    path=Path(__file__).resolve().parents[1]/"data"/"warehouse"/"commune_catalog_2026.json"
    catalog=json.loads(path.read_text(encoding="utf-8"))
    assert catalog["count"]==3321
    assert catalog["license"]=="CC BY 4.0"
    assert catalog["data_as_of"]=="2026-09-20"
    assert len(catalog["units"])==3321
    expected={"code","name","type","province_code","province_name"}
    assert all(set(row)==expected for row in catalog["units"])
    assert len({row["code"] for row in catalog["units"]})==3321


def test_commune_catalog_is_complete_and_linked_to_all_34_provinces():
    graph=seed()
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
