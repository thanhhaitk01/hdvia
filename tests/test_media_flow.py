"""Run with PYTHONPATH pointing to the chosen HDVIA source tree. No saved grants."""
import os, unittest, json, copy
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from media_fixtures import build_media,media_questions,digest
from qa.media_review_scope import reviewed_media_answer
from qa.reviewed_inputs import reviewed_inputs
from qa.media_assessment import assess_media
from self_qa_loop import evaluate_case
from conversation_engine import ConversationIntelligenceEngine
from selfqa_catalog import fingerprint
from qa import media_review_scope
from selfqa_feedback_loop import offline

NOW=datetime(2026,1,12,10,0,0,tzinfo=timezone.utc)
SHA='a'*40
TREE='b'*40
NEW=hasattr(media_review_scope,'_binding')
def replay(data):
    raw=json.dumps(dict(schema='hdvia-reviewed-inputs-v1',target_sha=SHA,target_tree=TREE,review_time=NOW.isoformat(),
                        purpose='INTERNAL_QA_ONLY',execution_authorized=False,publication_authorized=False,
                        provider_receipts=[],provider_sources=[],**data),sort_keys=True).encode()
    return reviewed_inputs(raw,expected_sha256=sha256(raw).hexdigest(),target_sha=SHA,target_tree=TREE,review_time=NOW)

class Flow(unittest.TestCase):
    def setUp(self):
        ctx=patch.dict(os.environ,{'VERCEL_ENV':'qa','HDVIA_AUTOMATION_STOP':'1','HDVIA_PRODUCTION_LEDGER_READ':'0'},clear=True)
        ctx.start()
        self.addCleanup(ctx.stop)
        a=offline()
        a.__enter__()
        self.addCleanup(a.__exit__,None,None,None)
        self.data=build_media(NOW)
    def test_all_20(self):
        engine=ConversationIntelligenceEngine()
        with replay(self.data):
            for (i,q),receipt in zip(media_questions().items(),self.data['media_receipts'],strict=True):
                with self.subTest(number=i):
                    self.assertEqual(receipt['request_sha256'],fingerprint(q))
                    out=engine.answer(q,allow_inline_research=False)
                    self.assertIsNone(assess_media(q,out,instant=NOW))
                    x=evaluate_case(q,'MEDIA',out,review_time=NOW)
                    self.assertTrue(x['ok'],(x.get('failures'),x['actual_intent']))
                    if receipt.get('complete_inventory'):
                        self.assertEqual(len(out['inventory_findings']),1)
                        self.assertEqual(out['inventory_findings'][0]['decision'],'SOURCE_UNCONFIRMED')
                        self.assertEqual(len(out['media_evidence']),2)
                        self.assertTrue(all(a['state']=='APPROVED' for a in out['media_evidence']))
                    elif receipt.get('complete_comparison'):
                        self.assertEqual(out['media_evidence'],receipt['assets'][:1])
                    else:
                        self.assertEqual({r['kind'] for r in out['media_evidence']},{'image','video'})
                    self.assertIsNone(reviewed_media_answer(q,instant=NOW+timedelta(seconds=1)))
                    self.assertIsNotNone(assess_media(q,{**out,'answer':out['answer']+' edited'},instant=NOW))
        for q in media_questions().values():
            self.assertIsNone(reviewed_media_answer(q))
    def rejected(self,data):
        with self.assertRaises(ValueError):
            with replay(data): pass
    def test_bad_snapshots(self):
        for idx,record in enumerate(self.data['media_receipts']):
            for k,bad in (('checked_at',(NOW-timedelta(hours=25)).isoformat()),
                          ('checked_at',(NOW+timedelta(minutes=1)).isoformat()),('scope','OTHER'),
                          ('entity_id','test:wrong'),('inventory_sha256','0'*64)):
                with self.subTest(idx=idx,field=k,bad=bad):
                    row=dict(record,**{k:bad})
                    self.rejected(dict(self.data,media_receipts=[row]))
    def test_invalid_assets(self):
        for idx,record in enumerate(self.data['media_receipts']):
            for k,v in (('rights','WITHDRAWN'),('rights_valid_to',NOW.isoformat()),
                        ('entity_id','test:wrong'),('license',''),('content_review',{})):
                with self.subTest(idx=idx,field=k):
                    r=copy.deepcopy(record)
                    r['assets'][0][k]=v
                    r['inventory_sha256']=digest(r['assets'])
                    self.rejected(dict(self.data,media_receipts=[r]))
    def test_incomplete(self):
        for i,r in enumerate(self.data['media_receipts']):
            with self.subTest(i=i):
                row=copy.deepcopy(r)
                if row.get('complete_inventory'): row['complete_inventory']=False
                elif row.get('complete_comparison'): row['complete_comparison']=False
                else:
                    row['assets'].pop()
                    row['inventory_sha256']=digest(row['assets'])
                self.rejected(dict(self.data,media_receipts=[row]))
    def test_invalid_inventory_decision(self):
        for row in self.data['media_receipts']:
            if row.get('complete_inventory'):
                with self.subTest(eid=row['entity_id']):
                    row['assets'][-1]['inventory_review']['binding_sha256']='f'*64
                    row['inventory_sha256']=digest(row['assets'])
                    self.rejected(dict(self.data,media_receipts=[row]))
    def test_duplicate_request(self):
        self.rejected(dict(self.data,media_receipts=self.data['media_receipts'][:1]*2))
    def test_unapproved_source(self):
        self.rejected(dict(self.data,media_sources=[]))
    def test_incorrect_format(self):
        self.rejected(build_media(NOW,version='scope1' if NEW else 'scope2'))
    def test_stopped_scope_required(self):
        with patch.dict(os.environ,{'HDVIA_AUTOMATION_STOP':'0'}):
            self.rejected(self.data)
    @unittest.skipUnless(NEW,'only v2 binds these fields')
    def test_renamed_decision(self):
        for row in self.data['media_receipts']:
            if row.get('complete_inventory'):
                with self.subTest(eid=row['entity_id']):
                    row['assets'][-1]['inventory_review']['decision']='RIGHTS_WITHDRAWN'
                    row['inventory_sha256']=digest(row['assets'])
                    self.rejected(dict(self.data,media_receipts=[row]))
    @unittest.skipUnless(NEW,'only v2 checks conflicting copies')
    def test_cross_request_conflict(self):
        row=self.data['media_receipts'][0]
        row['assets'][0]['license']='SYNTHETIC CONFLICT'
        row['inventory_sha256']=digest(row['assets'])
        self.rejected(self.data)
if __name__=='__main__':unittest.main(verbosity=2)
