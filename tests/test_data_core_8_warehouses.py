import os,sys
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from data_core import COLLECTIONS,schema,validate,LearningPipeline

def test_eight_domains_exist():
    assert len(COLLECTIONS)==8
    assert set(COLLECTIONS)==set(schema()['collections'])

def test_admin_record():
    r=validate('administrative',{'code':'01','slug':'ha-noi','name':'Thành phố Hà Nội','type':'thành phố','region':'Miền Bắc','effective_from':'2025-07-01'})
    assert r['code']=='01' and r['updated_at'].endswith('Z')

def test_destination_uses_province_code():
    r=validate('destinations',{'slug':'son-tra','name':'Sơn Trà','province_code':'48','type':'danh-thang','overview':'Bán đảo'})
    assert r['province_code']=='48'

def test_pipeline_does_not_auto_publish():
    p=LearningPipeline(); item=p.ingest(kind='knowledge',payload={'title':'x','place':'Huế','content':'Nội dung kiểm chứng đủ dài cho pipeline dữ liệu HDVIA.','source':'gov'},source='gov')
    assert item['status']=='CANDIDATE'
    assert p.validate(item)['status']=='VALIDATED'
    assert item['status']!='PUBLISHED'

def test_34_provinces_seeded(verified_catalog_graph):
    rows=[r for r in verified_catalog_graph["administrative"] if len(str(r["code"]))==2]
    assert len(rows)==34
    assert len({r['code'] for r in rows})==34


def test_clean_packaged_seed_empty_and_verified_catalog_cannot_bypass_parents(tmp_path,monkeypatch):
    import json
    import pytest
    import data_core
    assert data_core.seed()=={k:[] for k in COLLECTIONS}
    # A reviewed flag alone cannot create a linked graph without explicit
    # parent records, including if a packaged snapshot were mislabeled.
    catalog=json.loads(open(data_core.COMMUNE_CATALOG,encoding="utf-8").read())
    catalog["verification_status"]="OFFICIAL_VERIFIED"
    path=tmp_path/"catalog.json"
    path.write_text(json.dumps(catalog),encoding="utf-8")
    monkeypatch.setattr(data_core,"COMMUNE_CATALOG",str(path))
    with pytest.raises(ValueError,match="Explicit complete province graph required"):
        data_core.seed()


def test_integrity_checks_admin_link_even_when_destination_link_exists():
    from data_core import graph_integrity_report
    records = {kind: [] for kind in COLLECTIONS}
    records["administrative"] = [
        {"admin_id": "adm:01", "code": "01", "name": "Hà Nội"}
    ]
    records["destinations"] = [
        {"destination_id": "dst:one", "admin_id": "adm:01"}
    ]
    records["knowledge"] = [
        {
            "knowledge_id": "kn:one",
            "destination_id": "dst:one",
            "admin_id": "adm:missing"
        }
    ]
    report = graph_integrity_report(records)
    assert any(
        issue["kind"] == "knowledge"
        and issue["type"] == "BROKEN_REFERENCE"
        and issue["field"] == "admin_id"
        and issue["value"] == "adm:missing"
        for issue in report["issues"]
    )


def test_generated_knowledge_ids_use_full_natural_key():
    from data_core import validate
    first = validate("knowledge", {
        "title": "Lịch sử địa phương",
        "place": "Đà Nẵng",
        "topic": "Lịch sử",
        "content": "Nội dung kiểm thử đủ dài.",
        "source": "fixture",
    })
    second = validate("knowledge", {
        "title": "Lịch sử địa phương",
        "place": "Huế",
        "topic": "Lịch sử",
        "content": "Nội dung kiểm thử đủ dài.",
        "source": "fixture",
    })
    repeated = validate("knowledge", {
        "title": "Lịch sử địa phương",
        "place": "Đà Nẵng",
        "topic": "Lịch sử",
        "content": "Nội dung kiểm thử đủ dài.",
        "source": "fixture",
    })
    assert first["knowledge_id"] != second["knowledge_id"]
    assert first["knowledge_id"] == repeated["knowledge_id"]


def test_generated_experience_ids_use_place_and_season():
    from data_core import validate
    base = {
        "title": "Điều phối đoàn",
        "content": "Nội dung kinh nghiệm đủ dài cho kiểm thử.",
        "source": "fixture",
    }
    first = validate("experiences", {**base, "place": "Đà Nẵng", "season": "Mùa hè"})
    second = validate("experiences", {**base, "place": "Huế", "season": "Mùa hè"})
    third = validate("experiences", {**base, "place": "Đà Nẵng", "season": "Mùa mưa"})
    assert len({first["experience_id"], second["experience_id"], third["experience_id"]}) == 3


def test_34_provinces_and_3321_communes_seeded(verified_catalog_graph):
    from collections import Counter
    from data_core import seed
    rows=verified_catalog_graph['administrative']
    provinces=[r for r in rows if r.get('level')=='province' or len(str(r.get('code') or ''))==2]
    communes=[r for r in rows if r.get('admin_level')=='commune']
    assert len(provinces)==34
    assert len({r['code'] for r in provinces})==34
    assert len(communes)==3321
    assert len({r['code'] for r in communes})==3321
    assert Counter(r['type'] for r in communes)=={'xã':2599,'phường':709,'đặc khu':13}


def test_core_schema_declares_the_correct_stable_id_field_for_every_domain():
    from data_core import ID_FIELDS

    collections = schema()["collections"]
    assert set(collections) == set(ID_FIELDS)
    for kind, id_field in ID_FIELDS.items():
        assert id_field in collections[kind]["required"]
        assert id_field in collections[kind]["fields"]
    assert "knowledg_id" not in collections["knowledge"]["fields"]
