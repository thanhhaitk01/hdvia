"""Capture order for reviewed media. Synthetic metadata only."""
from datetime import timedelta, timezone
import copy
import unittest
from test_media_flow import NOW, replay
import test_media_flow
from media_fixtures import digest
from qa.media_review_scope import reviewed_media_answer
from selfqa_catalog import catalog, fingerprint


def _set_capture(asset, value):
    if value is None:
        asset.pop("captured_at")
        asset.pop("capture_basis")
        asset["content_review"].pop("capture_sha256")
        return
    asset["captured_at"] = value
    asset["content_review"]["capture_sha256"] = digest({
        key: asset[key] for key in ("media_id", "revision", "captured_at")
    })

class CheckCaptureOrder(unittest.TestCase):
    setUp=test_media_flow.Flow.setUp

    def test_optional_capture_precedes_both_checks(self):
        # First representative pair and first inventory. The newest-photo
        # comparison below has stricter, mandatory capture requirements.
        show = next(r for r in self.data["media_receipts"] if any(a["kind"] == "video" for a in r["assets"]))
        audit = next(r for r in self.data["media_receipts"] if r.get("complete_inventory"))
        offset = timezone(timedelta(hours=7))
        earlier = NOW - timedelta(minutes=35)
        later = NOW - timedelta(minutes=15)
        for original, index in ((show, 0), (show, 1), (audit, 0)):
            for check, review in ((earlier, later), (later, earlier)):
                for capture, valid in (
                    (None, True),
                    (earlier.astimezone(offset).isoformat(), True),
                    ((earlier + timedelta(seconds=1)).isoformat(), False),
                    ((NOW + timedelta(seconds=1)).isoformat(), False),
                    (earlier.replace(tzinfo=None).isoformat(), False),
                    ("not-a-time", False),
                ):
                    with self.subTest(asset=original["assets"][index]["media_id"],
                                      inventory=original.get("complete_inventory"), check=check, capture=capture):
                        row = copy.deepcopy(original)
                        row["checked_at"] = check.isoformat()
                        asset = row["assets"][index]
                        asset["content_review"]["reviewed_at"] = review.isoformat()
                        _set_capture(asset, capture)
                        row["inventory_sha256"] = digest(row["assets"])
                        data = dict(self.data, media_receipts=[row])
                        if valid:
                            with replay(data):
                                pass
                        else:
                            with self.assertRaises(ValueError), replay(data):
                                pass

    def test_disputed_photo_is_a_finding_only(self):
        row = copy.deepcopy(next(r for r in self.data["media_receipts"] if r.get("complete_inventory")))
        disputed = row["assets"][-1]
        disputed["captured_at"] = (NOW + timedelta(days=1)).isoformat()
        row["inventory_sha256"] = digest(row["assets"])
        question = next(q for q in catalog() if fingerprint(q) == row["request_sha256"])
        with replay(dict(self.data, media_receipts=[row])):
            result = reviewed_media_answer(question, instant=NOW)
            self.assertEqual(result["inventory_findings"], [
                {"media_id": disputed["media_id"], "decision": "SOURCE_UNCONFIRMED"}])
            self.assertNotIn(disputed["media_id"], [r["media_id"] for r in result["media_evidence"]])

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
                    asset['content_review']['reviewed_at']=stamp(review)
                    _set_capture(asset, stamp(capture))
                    row['inventory_sha256']=digest(row['assets'])
                    value=dict(self.data,media_receipts=[row])
                    if ok:
                        with replay(value): pass
                    else:
                        with self.assertRaises(ValueError):
                            with replay(value): pass
        self.assertEqual(count,8)
if __name__=='__main__': unittest.main(verbosity=2)
