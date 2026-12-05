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

def test_34_provinces_seeded():
    from data_core import seed
    rows=seed()['administrative']
    assert len(rows)==34
    assert len({r['code'] for r in rows})==34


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


def test_commune_admin_identity_is_level_and_effective_date_aware():
    from data_core import validate
    province = validate("administrative", {
        "code": "48", "slug": "da-nang", "name": "Thành phố Đà Nẵng",
        "type": "thành phố", "region": "Miền Trung",
        "effective_from": "2025-07-01", "source": "fixture",
    })
    current = validate("administrative", {
        "code": "00001", "slug": "xa-thu-nghiem", "name": "Xã thử nghiệm",
        "type": "xã", "admin_level": "commune", "region": "Miền Trung",
        "parent_admin_id": province["admin_id"], "effective_from": "2025-07-01",
        "source": "fixture",
    })
    historical = validate("administrative", {
        "code": "00001", "slug": "xa-thu-nghiem-cu", "name": "Xã thử nghiệm cũ",
        "type": "xã", "admin_level": "commune", "region": "Miền Trung",
        "effective_from": "1990-01-01", "source": "fixture",
    })
    assert province["admin_id"] == "adm:48"
    assert current["admin_id"].startswith("adm:commune:00001:")
    assert current["admin_id"] != historical["admin_id"]


def test_special_zone_is_not_collapsed_into_commune_level():
    from data_core import validate
    row = validate("administrative", {
        "code": "00099", "slug": "dac-khu-thu-nghiem",
        "name": "Đặc khu thử nghiệm", "type": "đặc khu",
        "region": "Miền Trung", "effective_from": "2025-07-01",
        "source": "fixture",
    })
    assert row["admin_level"] == "special_zone"
    assert row["admin_id"].startswith("adm:special_zone:00099:")


def test_resolve_context_expands_only_explicit_parent_admin_links():
    from data_core import resolve_context
    records = {kind: [] for kind in COLLECTIONS}
    records["administrative"] = [
        {"admin_id": "adm:48", "code": "48", "admin_level": "province"},
        {"admin_id": "adm:commune:00001:test", "code": "00001",
         "admin_level": "commune", "parent_admin_id": "adm:48"},
    ]
    records["destinations"] = [
        {"destination_id": "dst:commune-place", "admin_id": "adm:commune:00001:test"}
    ]
    records["knowledge"] = [
        {"knowledge_id": "kn:commune", "admin_id": "adm:commune:00001:test"},
        {"knowledge_id": "kn:province", "admin_id": "adm:48"},
    ]
    graph = resolve_context(records, destination_id="dst:commune-place")
    assert {r["admin_id"] for r in graph["administrative"]} == {
        "adm:48", "adm:commune:00001:test"
    }
    assert {r["knowledge_id"] for r in graph["knowledge"]} == {"kn:commune", "kn:province"}


def test_admin_historical_relation_references_are_checked():
    from data_core import graph_integrity_report
    records = {kind: [] for kind in COLLECTIONS}
    records["administrative"] = [
        {"admin_id": "adm:48", "code": "48"},
        {"admin_id": "adm:commune:00001:test", "code": "00001",
         "parent_admin_id": "adm:48",
         "relations": [{"relation_type": "PARTIAL_TRANSFER_TO",
                        "target_admin_id": "adm:missing"}]},
    ]
    report = graph_integrity_report(records)
    assert any(
        issue["kind"] == "administrative"
        and issue["field"] == "relations.target_admin_id"
        and issue["value"] == "adm:missing"
        for issue in report["issues"]
    )
