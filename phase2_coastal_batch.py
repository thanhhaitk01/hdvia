"""Offline comparison of original coastal claims against reviewed 2025 reference.
Never publishes, promotes or independently verifies an entire knowledge cell.
"""
import argparse, copy, hashlib, json
from pathlib import Path

REFERENCE=dict(zip('01 04 08 11 12 14 15 19 20 22 24 25 31 33 37 38 40 42 44 46 48 51 52 56 66 68 75 79 80 82 86 91 92 96'.split(),'Hà Nội|Cao Bằng|Tuyên Quang|Điện Biên|Lai Châu|Sơn La|Lào Cai|Thái Nguyên|Lạng Sơn|Quảng Ninh|Bắc Ninh|Phú Thọ|Hải Phòng|Hưng Yên|Ninh Bình|Thanh Hóa|Nghệ An|Hà Tĩnh|Quảng Trị|Huế|Đà Nẵng|Quảng Ngãi|Gia Lai|Khánh Hòa|Đắk Lắk|Lâm Đồng|Đồng Nai|Hồ Chí Minh|Tây Ninh|Đồng Tháp|Vĩnh Long|An Giang|Cần Thơ|Cà Mau'.split('|')))
COASTAL=frozenset('22 31 33 37 38 40 42 44 46 48 51 52 56 66 68 79 82 86 91 92 96'.split())
SOURCES=['https://thuvienphapluat.vn/phap-luat/ho-tro-phap-luat/sau-sap-nhap-tinh-trong-nam-2025-co-21-tinh-thanh34-tinh-thanh-giap-bien-sau-sap-nhap-theo-nghi-quyet-243427.html','https://tuoitre.vn/nhung-cai-nhat-dang-chu-y-ve-34-tinh-thanh-moi-sap-nhap-20250613091406919.htm','https://vasi.mae.gov.vn/tuyen-truyen-bien-dao/dien-tich-dan-so-cac-tinh-co-bien-sau-sap-nhap-nam-2025-1925.htm']
PENDING='EXACT_CLAIM_REVIEW_REQUIRED'
MATCH='COASTAL_BOOLEAN_MATCH_SCOPE_PENDING'
CONFLICT='COASTAL_BOOLEAN_CONFLICT'

def require(ok,msg):
    if not ok: raise ValueError(msg)

def compare(queue):
    require(queue.get('publication_authorized') is False and queue.get('formal_acceptance')=='LOCKED','queue gate')
    rows=queue['rows']; require(len(rows)==1360 and len({r['cell_id'] for r in rows})==1360,'matrix size')
    require(all(r['publication_authorized'] is False and r['verified'] is False and r['independent_depth_accepted'] is False for r in rows),'row gate')
    target=[r for r in rows if r['cell_id'].endswith(':06')]
    require({r['cell_id'] for r in target}=={f'adm:{k}:topic:06' for k in REFERENCE},'coastal coverage')
    receipts=[]
    for r in target:
        cid=r['cell_id'];code=cid.split(':')[1];c=r['candidate_record']
        require(r['province_name']==REFERENCE[code]==c['province_name'] and c['entity_id']==f'adm:{code}' and c['topic_id']=='topic:06','scope mismatch')
        require(c['metric']=='coastal_province' and c['as_of']=='2025-07-01' and type(c['value']) is bool and c['publication_authorized'] is False,'claim mismatch')
        expected=code in COASTAL; state=MATCH if c['value']==expected else CONFLICT
        receipt={'cell_id':cid,'candidate_id':c['candidate_id'],'metric':c['metric'],'as_of':c['as_of'],'original_value':c['value'],'reference_value':expected,'result':state,'source_urls':SOURCES,'scope':'Historical 2025 boolean only. Complete secondary list; official article corroborates aggregate and part of list, not each inland record. No current administrative status or substantive depth accepted.','verified':False,'publication_authorized':False,'independent_depth_accepted':False}
        if r['state']==PENDING:receipts.append(receipt)
        else:require(r['state']==state and r.get('coastal_review')==receipt,'unexpected prior review')
    return receipts

def apply(queue):
    receipts=compare(queue)
    result=copy.deepcopy(queue)
    byid={r['cell_id']:r for r in result['rows']}
    for receipt in receipts:
        r=byid[receipt['cell_id']];r['state']=receipt['result'];r['coastal_review']=receipt
    pending={r['cell_id'] for r in result['rows'] if r['state']==PENDING}
    groups=[]
    for group in result['source_groups']:
        ids=sorted(set(group['cell_ids'])&pending)
        if ids:groups.append({**group,'cell_ids':ids,'count':len(ids)})
    groups.sort(key=lambda g:(-g['count'],g['url']))
    result['source_groups']=groups
    s=result['summary'];s['exact_claim_pending_cells']=s['candidate_cells_without_any_fact_comparison']=len(pending)
    s['candidate_cells_with_prior_or_new_comparison']=s['candidate_cells']-len(pending)
    s['pending_not_in_v8']=sum(r['cell_id'] in pending and r.get('v8_screen') is None for r in result['rows'])
    s['source_group_count']=len(groups)
    s['coastal_boolean_matches']=sum(r['state']==MATCH for r in result['rows']);s['coastal_boolean_conflicts']=sum(r['state']==CONFLICT for r in result['rows'])
    if receipts:
        result['version']='phase2-claim-review-v23';result['previous_review']=result.get('latest_review');result['latest_review']={'review_method':'OFFLINE_REVIEWED_REFERENCE_BOOLEAN_COMPARISON','checked_cells':len(receipts),'receipts':receipts,'publication_authorized':False}
    require(s['candidate_cells_with_prior_or_new_comparison']+len(pending)+s['baseline_depth_pending_cells']==1360,'accounting mismatch')
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('output',type=Path);a=p.parse_args();require(a.input.resolve()!=a.output.resolve(),'distinct output required');raw=a.input.read_bytes();result=apply(json.loads(raw));result['parent_queue_sha256']=hashlib.sha256(raw).hexdigest();a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(json.dumps(result['summary'],ensure_ascii=False))
if __name__=='__main__':main()
