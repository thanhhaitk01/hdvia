"""Join private Phase 2 master, prior fact audit and source-screening artifacts.
No publication, network calls, production writes or inferred fact verification.
Run with the original private matrix and downloaded artifacts, not web requests.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

def require(condition, message):
    if not condition:
        raise ValueError(message)

def keyed(rows):
    result = {}
    for row in rows:
        cid = row['cell_id']
        require(cid not in result, 'duplicate cell: '+cid)
        result[cid] = row
    return result

def reconcile(master_bytes, audit, v8, triage):
    digest = hashlib.sha256(master_bytes).hexdigest()
    require(audit['input_sha256'] == digest, 'audit does not belong to this matrix')
    matrix = json.loads(master_bytes)
    master = keyed(matrix['records'])
    require(len(master) == 1360, 'unexpected matrix size')
    provinces = {r['entity_id']: r['province_name'] for r in master.values()}
    topics = {r['topic_id']: r['topic'] for r in master.values()}
    require(len(provinces)==34 and len(topics)==40 and set(master)=={p+':'+t for p in provinces for t in topics}, 'invalid matrix dimensions')
    candidates = {cid for cid,r in master.items() if r['candidate_present']}
    require(len(candidates)==1109, 'unexpected candidate coverage')
    for cid,r in master.items():
        require(r['publication_authorized'] is False and r['independent_depth_accepted'] is False, 'matrix publication gate changed')
        require(r['entity_id']+':'+r['topic_id']==cid and provinces[r['entity_id']]==r['province_name'] and topics[r['topic_id']]==r['topic'], 'matrix identity mismatch')
        if cid in candidates:
            c=r['candidate_record']
            require(c['candidate_id']==r['candidate_id'] and c['entity_id']==r['entity_id'] and c['topic_id']==r['topic_id'] and c['province_name']==r['province_name'] and c['publication_authorized'] is False, 'candidate identity mismatch')
    prior=keyed(audit['prior_audit']['fact_level_review']['checks'])
    bulk=keyed(audit['bulk_review']['table_comparisons'])
    earlier=set(prior)|set(bulk)
    require(not (set(prior)&set(bulk)) and earlier<=candidates, 'prior fact review mismatch')
    screened=keyed(triage['rows'])
    replacements={cid for cid,r in v8.items() if r['next_action']=='FIND_REPLACEMENT_SOURCE'}
    require(len(v8)==849 and set(v8)<=candidates and len(screened)==638 and set(screened)==replacements, 'V8 / triage join mismatch')
    require(triage['publication_authorized'] is False and triage['verified_facts']==0, 'triage cannot be treated as verified')
    for cid,r in screened.items():
        require(r['province']==master[cid]['province_name'] and r['topic']==master[cid]['topic'] and r['publication_authorized'] is False and r['verified'] is False,'triage identity mismatch')
    for r in v8.values():
        require(r['publication_authorized'] is False and r['verified'] is False, 'V8 publication gate changed')
    for r in list(prior.values())+list(bulk.values()):
        require(r['publication_authorized'] is False and r['independent_depth_accepted'] is False, 'prior publication gate changed')
    pending=candidates-earlier
    by_source=[]
    for entry in audit['prior_audit']['source_review_queue']:
        require(set(entry['cell_ids'])<=candidates,'unknown source queue cell')
        ids=sorted(set(entry['cell_ids'])&pending)
        if ids:
            by_source.append({'url':entry['url'],'cell_ids':ids,'count':len(ids),'state':'EXACT_CLAIM_REVIEW_REQUIRED'})
    by_source.sort(key=lambda x:(-x['count'],x['url']))
    rows=[]
    for cid,r in sorted(master.items()):
        status=('PRIOR_FACT_COMPARISON_RECORDED' if cid in earlier else 'EXACT_CLAIM_REVIEW_REQUIRED' if cid in candidates else 'BASELINE_DEPTH_RESEARCH_REQUIRED')
        rows.append({'cell_id':cid,'province_name':r['province_name'],'topic':r['topic'],'state':status,'candidate_record':r.get('candidate_record'),'baseline_present':r['baseline_present'],'prior_fact_comparison':prior.get(cid) or bulk.get(cid),'v8_screen':v8.get(cid),'content_triage':screened.get(cid),'verified':False,'publication_authorized':False,'independent_depth_accepted':False})
    return {'version':'phase2-claim-reconcile-v1','input_sha256':digest,'summary':{'cells':len(rows),'candidate_cells':len(candidates),'prior_comparison_cells':len(earlier),'exact_claim_pending_cells':len(pending),'baseline_depth_pending_cells':len(master)-len(candidates),'pending_not_in_v8':len(pending-set(v8)),'replacement_cells_already_compared':len(replacements&earlier),'replacement_cells_without_prior_comparison':len(replacements&pending),'independent_depth_accepted':0,'new_verified_facts':0},'publication_authorized':False,'formal_acceptance':'LOCKED','source_groups':by_source,'rows':rows}

def loadzip(path,name):
    with ZipFile(path) as z:
        matches=[n for n in z.namelist() if n==name or n.endswith('/'+name)]
        require(len(matches)==1, 'ambiguous ZIP member: '+name)
        require(z.getinfo(matches[0]).file_size<=20_000_000, 'oversize input')
        return json.loads(z.read(matches[0]))

def main():
    p=argparse.ArgumentParser()
    for name in ('master','audit','v8','triage','output'):
        p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args()
    result=reconcile(a.master.read_bytes(),json.loads(a.audit.read_text(encoding='utf8')),loadzip(a.v8,'cell_screening_report.json'),loadzip(a.triage,'triage.json'))
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result['summary'],ensure_ascii=False))

if __name__=='__main__':main()
