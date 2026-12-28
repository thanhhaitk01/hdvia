"""Negative controls for scoped newest-photo comparisons. Synthetic metadata only."""
from datetime import timedelta
import copy
import unittest
from test_media_flow import NOW, replay
import test_media_flow
from media_fixtures import digest

class CheckCaptureOrder(unittest.TestCase):
    setUp=test_media_flow.Flow.setUp
    def test_each_time_boundary(self):
        count=0
        for r in self.data['media_receipts']:
            if not r.get('complete_comparison'):
                continue
            count+=1
            for check,review,capture,ok in (
                (-10,-20,-20,True), (-10,-20,-19,False),
                (-20,-10,-20,True), (-20,-10,-19,False),
                (-20,-20,-21,True), (-20,-20,-20,True), (-20,-20,-18,False)
            ):
                with self.subTest(entity=r['entity_id'],check=check,review=review,capture=capture):
                    row=copy.deepcopy(r)
                    asset=row['assets'][0]
                    stamp=lambda minutes: (NOW+timedelta(minutes=minutes)).isoformat()
                    row['checked_at']=stamp(check)
                    asset['captured_at']=stamp(capture)
                    asset['content_review']['reviewed_at']=stamp(review)
                    asset['content_review']['capture_sha256']=digest({k:asset[k] for k in ('media_id','revision','captured_at')})
                    row['inventory_sha256']=digest(row['assets'])
                    value=dict(self.data,media_receipts=[row])
                    if ok:
                        with replay(value): pass
                    else:
                        with self.assertRaises(ValueError):
                            with replay(value): pass
        self.assertEqual(count,8)
if __name__=='__main__': unittest.main(verbosity=2)
