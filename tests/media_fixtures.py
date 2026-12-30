"""Unit-test media, no actual asset, source, authorization, or score."""
from datetime import datetime,timedelta
from hashlib import sha256
import json
from qa import media_review_scope
from selfqa_catalog import catalog,fingerprint
from knowledge_recognition import recognize
from media_warehouse import inventory_subject,is_inventory_request

def digest(obj):
    return sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def media_questions():
    return {number:q for number,q in enumerate(catalog(),1)
            if q.startswith(('Ảnh/video đại diện','Ảnh đại diện','Trong kho ảnh'))}

def build_media(instant, *, version=None):
    """Create .invalid TEST fixtures in memory. Each version uses its own binding format."""
    if isinstance(instant,str):
        instant=datetime.fromisoformat(instant)
    if not isinstance(instant,datetime) or instant.utcoffset() is None:
        raise ValueError('Provide timezone-aware test time')
    if version is None:
        version='scope2' if hasattr(media_review_scope,'_binding') else 'scope1'
    if version not in ('scope1','scope2'):
        raise ValueError('Unsupported binding')
    def stamp(days=0,minutes=0):
        return (instant+timedelta(days=days,minutes=minutes)).isoformat()
    def fixture(eid,kind,index,disputed=False):
        fake_id='TEST-ONLY-'+sha256(eid.encode()).hexdigest()[:12]+'-'+kind+'-'+str(index)
        row=dict(media_id=fake_id,entity_id=eid,revision=1,
                 media_url='https://test-files.invalid/'+fake_id,
                 source_url='https://test-source.invalid/'+fake_id)
        if version=='scope2':
            row['kind']=kind
        binding=dict(row)
        row['kind']=kind
        if disputed:
            flag='SOURCE_UNCONFIRMED'
            if version=='scope2':
                binding.update(review_entity_id=eid,decision=flag)
            row.update(state='QUARANTINED',rights='BLOCKED',
                       inventory_review=dict(binding_sha256=digest(binding),decision=flag,reviewed_at=stamp(minutes=-35)))
        else:
            row.update(state='APPROVED',rights='DISPLAY_ALLOWED',license='TEST ONLY',locator='Synthetic, no real source',
                       rights_valid_to=stamp(days=1),capture_basis='SOURCE_CAPTURE_METADATA',captured_at=stamp(days=-index-2))
            capture={k:row[k] for k in ('media_id','revision','captured_at')}
            row['content_review']=dict(state='EXACT_CONTENT_CONFIRMED',binding_sha256=digest(binding),
                                       capture_sha256=digest(capture),reviewed_at=stamp(minutes=-35))
        return row
    sources=set()
    receipts=[]
    for number,q in media_questions().items():
        eid=inventory_subject(recognize(q))['entity_id']
        assets=[fixture(eid,'image',0)]
        flags={}
        if is_inventory_request(q):
            flags['complete_inventory']=True
            assets.extend([fixture(eid,'image',1),fixture(eid,'image',2,True)])
        elif q.startswith('Ảnh/video'):
            assets.append(fixture(eid,'video',0))
        else:
            flags['complete_comparison']=True
            assets.append(fixture(eid,'image',1))
        sources.update(row['source_url'] for row in assets if row['state']=='APPROVED')
        receipts.append(dict(request_sha256=fingerprint(q),entity_id=eid,assets=assets,
                             inventory_sha256=digest(assets),scope='EXACT_REQUEST_SNAPSHOT',checked_at=stamp(minutes=-15),
                             **flags))
    if len(receipts)!=20: raise ValueError('Unexpected question count')
    return dict(media_receipts=receipts,media_sources=sorted(sources))
