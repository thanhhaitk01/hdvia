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
