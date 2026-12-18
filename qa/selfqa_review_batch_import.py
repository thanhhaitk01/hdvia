"""One sealed Self-QA batch, candidate-only; no network, no executor authorization.

This is an offline QA import into a disposable file-backed ledger, not a
production migration. Inputs are pinned to the audited 2026-12-13 checkpoint.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile, ZIP_DEFLATED
from unittest.mock import patch
from research_evidence_ledger import ResearchEvidenceLedger

TARGET = 'c13cc90ca23bfef43dd6553e0879851914037c91'
PACKAGE_SHA = '615132b3295c94d6636d4ed8be68df7a6500fbba8154639b31b07e047dfa7138'
STAGED_SHA = '54a0d75ccd96230e3935d34aae6b6f1412713d3810c4a678f46431e3292fedd8'
SEALED_FILES = (
    ('hdvia-selfqa-83-consolidated-review.json', 390733, PACKAGE_SHA),
    ('hdvia-selfqa-83-staged-review.zip', 27379, STAGED_SHA),
)
REPORT_SHA = 'add10de57191fcc1c5465ec1e5f9bff98a8ca2432b6db1fa794bd3315bcc3141'
LEDGER_PATH = 'data/warehouse/research_evidence_candidates.jsonl'
HOLDS = ('curator_approved_for_publication','execution_authorized','source_read_authorized',
         'publication_authorized','verified','published','retested')
LANES = {'STABLE_RESEARCH_REVIEW':14,'HOLD_IMAGE_IDENTITY_VERIFICATION':17,
         'HOLD_LIVE_PROVIDER_ACCEPTANCE':52}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_sealed_inputs(package_path, staged_path):
    """Return the checked bytes that the offline importer will parse."""
    checked = []
    for path, (name, size, sha) in zip((package_path, staged_path), SEALED_FILES):
        require(Path(path).is_file(), f'Missing sealed QA fixture: {name}')
        with Path(path).open('rb') as stream:
            raw = stream.read(size + 1)
        require(len(raw) == size and digest(raw) == sha, f'Sealed input digest mismatch: {name}')
        checked.append(raw)
    return tuple(checked)


def index(rows):
    require(isinstance(rows,list) and len(rows)==83,'Expected 83 rows')
    result={row['case_id']:row for row in rows}
    require(len(result)==len({row['task_id'] for row in rows})==83,'Duplicate identity')
    return result


def validate(package, staged):
    require(package['target_sha']==staged['target_sha']==TARGET and staged['report_sha256']==REPORT_SHA,'Wrong baseline')
    require(package['policy']=='REVIEW_ONLY_NOT_EXECUTOR_INPUT' and staged['policy']=='OFFLINE_REVIEW_STAGING_ONLY_NOT_EXECUTOR_INPUT','Unexpected policy')
    require(package['baseline_passed']==217 and package['case_count']==83 and all(type(package[k]) is int and package[k]==0 for k in ('verified_new','published_new','retested_new')),'Unexpected acceptance change')
    old=index(staged['tasks']); new=index(package['tasks'])
    require(old.keys()==new.keys(),'Missing or added case')
    require(Counter(t['lane'] for t in new.values())==LANES,'Lane mismatch')
    for cid,t in new.items():
        require(all(k in t and t[k]==v for k,v in old[cid].items()),'Retained task changed')
        require(all(t.get(k) is False for k in HOLDS),'Authority is not granted by review data')
        require(t['execution_status']=='WAIT_APPROVED_EXECUTOR' and t['publication_policy']=='REVIEW_REQUIRED','Hold missing')
        a=t['additional_review']
        require(a['case_id']==cid and a['question']==t['question'] and a['subject']==t['entity'],'Additional review scope mismatch')
        require(a.get('verified') is False and a.get('retested') is False,'Unapproved review')
        if t['domain']=='MEDIA':
            require(a['publication_approved'] is False and a['metadata_lead']['pixel_verified'] is False and a['metadata_lead']['latest_verified'] is False and a['metadata_lead']['publication_approved'] is False,'Unapproved image')
        else:
            require(a['published'] is False,'Unapproved publication')
    return list(new.values())


def pointer(url, text, label, date=None, scope=None):
    u=urlsplit(url)
    require(u.scheme=='https' and u.hostname and not u.username and not u.password,'Invalid source pointer')
    require(isinstance(text,str) and bool(text.strip()) and len(text)<=1800,'Invalid review note')
    result={'source':'manual_review_pointer','source_url':url,'accessed_at':date,
            'value':{'label':label,'description':text,'url':url,'reference_only':True}}
    if scope:
        result['scope']=scope
    return result


def observations(task):
    a=task['additional_review']; out=[]
    for lead in a.get('additional_review_leads',[]):
        require(lead.get('verified') is False and lead.get('published') is False,'Unapproved stable lead')
        out.append(pointer(lead['url'],lead['review_note'],'STABLE_REVIEW_POINTER',lead['reviewed_date'],lead.get('scope')))
    for lead in task.get('dated_review_leads',[]):
        require(lead.get('verified') is False and lead.get('published') is False and lead.get('source_read_authorized') is False,'Unapproved dated lead')
        text=' | '.join(str(lead[k]) for k in ('summary','temporal_review','event_start','event_end') if lead.get(k))
        out.append(pointer(lead['source_url'],text,'DATED_REVIEW_POINTER',lead['review_date']))
    if task['domain']=='MEDIA':
        m=a['metadata_lead']
        text=json.dumps({k:m.get(k) for k in ('file_name','depicted_subject_candidate','artist_reported','license_reported','capture_date_reported','upload_date_confirmed','scope_note')},ensure_ascii=False,sort_keys=True)
        out.append(pointer(m['source_url'],text,'MEDIA_METADATA_NOT_PIXEL_PROOF'))
    require(not out or task.get('entity_id'),'Missing candidate subject')
    return out


def import_batch(package_path, staged_path, output_path):
    raw, staged_raw = read_sealed_inputs(package_path, staged_path)
    with ZipFile(BytesIO(staged_raw)) as z:
        staged=json.loads(z.read('review_tasks.json')); original=z.read(LEDGER_PATH)
    tasks=validate(json.loads(raw),staged)
    with tempfile.TemporaryDirectory(prefix='hdvia-review-only-') as tmp, patch.dict(os.environ,{'HDVIA_TASK_CHECKPOINT_BACKEND':'file'}), patch('socket.create_connection',side_effect=RuntimeError('Offline QA only')), patch('socket.socket.connect',side_effect=RuntimeError('Offline QA only')):
        root=Path(tmp); ledger=ResearchEvidenceLedger(root)
        rows=[json.loads(line) for line in original.splitlines()]
        require(len(rows)==len({r['evidence_id'] for r in rows})==68,'Unexpected retained ledger size')
        require(all(ledger._identity(r)==r['evidence_id'] and r['evidence_status']=='CANDIDATE_REVIEW' and r['publication_status']=='NOT_PUBLISHED' and r['confidence'] is None and r['source_family'] is None for r in rows),'Invalid retained evidence')
        ledger.path.write_bytes(original); ledger=ResearchEvidenceLedger(root)
        batch=[(task,observations(task)) for task in tasks]
        expected=sum(len(o) for _,o in batch)
        require(expected==53,'Unexpected new pointer count')
        written=sum(ledger.record(t,o,status='CANDIDATE_REVIEW')['written'] for t,o in batch)
        replay=ResearchEvidenceLedger(root); skipped=0
        for task,obs in batch:
            receipt=replay.record(task,obs,status='CANDIDATE_REVIEW')
            require(receipt['written']==0,'Duplicate replay wrote data')
            skipped+=receipt['skipped_existing']
        final=[json.loads(line) for line in ledger.path.read_bytes().splitlines()]
        require(len(final)==68+written==len({r['evidence_id'] for r in final}),'Invalid final ledger')
        require(skipped==expected and all(ledger._identity(r)==r['evidence_id'] and r['evidence_status']=='CANDIDATE_REVIEW' and r['publication_status']=='NOT_PUBLISHED' and r['confidence'] is None and r['source_family'] is None for r in final),'Evidence authority changed')
        require(not (root/'data/warehouse/validated_knowledge.jsonl').exists(),'Unexpected verified ledger')
        receipt={'policy':'OFFLINE_REVIEW_IMPORT_ONLY','target_sha':TARGET,'package_sha256':PACKAGE_SHA,'staged_sha256':STAGED_SHA,'tasks':83,'lanes':LANES,'retained_rows':68,'pointer_attempts':expected,'new_rows':written,'replay_skipped':skipped,'total_rows':len(final),'baseline_passed':217,'provider_calls':0,'production_writes':0,'verified_new':0,'published_new':0,'retested_new':0,'formal_acceptance':'LOCKED'}
        # Exclusive creation prevents accidental replacement of another archive.
        with ZipFile(output_path,'x',ZIP_DEFLATED) as z:
            z.writestr(LEDGER_PATH,ledger.path.read_bytes())
            z.writestr('review_tasks.json',raw)
            z.writestr('receipt.json',json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
        return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package'); parser.add_argument('staged'); parser.add_argument('output')
    args=parser.parse_args()
    print(json.dumps(import_batch(args.package,args.staged,args.output),ensure_ascii=False,indent=2))
