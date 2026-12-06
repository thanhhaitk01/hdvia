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

def test_34_provinces_and_3321_communes_seeded():
    from collections import Counter
    from data_core import seed
    rows=seed()['administrative']
    provinces=[r for r in rows if r.get('level')=='province' or len(str(r.get('code') or ''))==2]
    communes=[r for r in rows if r.get('level')=='commune']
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
