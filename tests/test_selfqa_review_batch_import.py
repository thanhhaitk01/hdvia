import copy
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile
import os
import pytest
from qa import selfqa_review_batch_import as batch

# Actual sealed review artifacts; opt-in acceptance suite, never fetched from CI.
@pytest.fixture
def inputs():
    root=Path(os.environ.get('HDVIA_REVIEW_FIXTURES','/mnt/data'))
    p=root/'hdvia-selfqa-83-consolidated-review.json'
    s=root/'hdvia-selfqa-83-staged-review.zip'
    if not p.exists() or not s.exists():
        pytest.skip('Sealed review artifacts not provided')
    package, archive = batch.read_sealed_inputs(p, s)
    with ZipFile(BytesIO(archive)) as z: staged=json.loads(z.read('review_tasks.json'))
    return p,s,json.loads(package),staged


def test_real_sealed_import(inputs,tmp_path):
    p,s,_,_=inputs
    out=tmp_path/'output.zip'
    receipt=batch.import_batch(p,s,out)
    assert receipt['tasks']==83 and receipt['new_rows']==receipt['replay_skipped']==53
    assert receipt['total_rows']==121 and receipt['verified_new']==receipt['published_new']==receipt['retested_new']==0
    with ZipFile(out) as z:
        assert set(z.namelist())=={batch.LEDGER_PATH,'review_tasks.json','receipt.json'}
        records=[json.loads(r) for r in z.read(batch.LEDGER_PATH).splitlines()]
    assert all(r['publication_status']=='NOT_PUBLISHED' for r in records)
    assert len({r['evidence_id'] for r in records})==121
    with pytest.raises(FileExistsError): batch.import_batch(p,s,out)

@pytest.mark.parametrize('key,value', [('execution_authorized',True),('publication_authorized',True),('source_read_authorized',True),('curator_approved_for_publication',True),('question','Wrong question'),('entity_id','wrong'),('lane','READY'),('source_access_holds',{}),('task_id','wrong'),('verified',True)])
def test_reject_changed_original(inputs,key,value):
    _,_,p,s=inputs
    p['tasks'][0][key]=value
    with pytest.raises(ValueError): batch.validate(p,s)


def test_reject_duplicate(inputs):
    _,_,p,s=inputs
    p['tasks'][1]=p['tasks'][0]
    with pytest.raises(ValueError): batch.validate(p,s)


def test_reject_wrong_baseline(inputs):
    _,_,p,s=inputs
    p['target_sha']='0'*40
    with pytest.raises(ValueError): batch.validate(p,s)


def test_reject_media_pixel_authority(inputs):
    _,_,p,s=inputs
    t=next(t for t in p['tasks'] if t['domain']=='MEDIA')
    t['additional_review']['metadata_lead']['pixel_verified']=True
    with pytest.raises(ValueError): batch.validate(p,s)


def test_reject_dated_lead_authority(inputs):
    _,_,p,_=inputs
    t=next(t for t in p['tasks'] if t.get('dated_review_leads'))
    t['dated_review_leads'][0]['source_read_authorized']=True
    with pytest.raises(ValueError): batch.observations(t)

@pytest.mark.parametrize('url',['http://example.com','https://user:password@example.com','file:///etc/passwd','https:///missing-host'])
def test_reject_invalid_pointer(url):
    with pytest.raises(ValueError): batch.pointer(url,'note','label')


def test_reject_tampered_bytes(inputs,tmp_path):
    p,s,_,_=inputs
    bad=tmp_path/'modified.json';bad.write_bytes(p.read_bytes()+b' ')
    with pytest.raises(ValueError): batch.import_batch(bad,s,tmp_path/'out.zip')
    assert not (tmp_path/'out.zip').exists()


def test_no_provider_execution_for_routes(inputs):
    _,_,p,s=inputs
    tasks=batch.validate(p,s)
    routes=[t for t in tasks if t['domain']=='ROUTE']
    assert len(routes)==8 and all(batch.observations(t)==[] and t['entity_id'] is None and t['execution_authorized'] is False for t in routes)
