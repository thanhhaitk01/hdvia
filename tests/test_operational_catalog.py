"""Run in stopped QA only. Tests do not create signed or operational inputs."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch
import json
import os

from synthetic_ops import TEST_SHA, TEST_TREE, SOURCE, cases, make_inputs
from qa.operational_evidence import _legacy_route_fields, _scope, assess_operation
from qa.reviewed_inputs import reviewed_inputs
from self_qa_loop import SelfQALoop, evaluate_case
from selfqa_feedback_loop import offline

CLOCK = datetime(2025, 2, 2, tzinfo=timezone.utc)
DETOURS = {30,68,106,144,182,219,256,293}
TRIAL = True


def bind(raw, **opts):
    arguments = dict(expected_sha256=sha256(raw).hexdigest(), target_sha=TEST_SHA,
                     target_tree=TEST_TREE, review_time=CLOCK)
    return reviewed_inputs(raw, **{**arguments, **opts})


def encode(data):
    return json.dumps(data, ensure_ascii=False).encode('utf-8')


class Operations(TestCase):
    def setUp(self):
        # The CI socket guard resolves loopback before every test. Keep the
        # stricter offline guard active during each case, including its setup,
        # and release it before the next pytest fixture is prepared.
        self.enterContext(patch.dict(os.environ, {
            "VERCEL_ENV": "qa", "HDVIA_AUTOMATION_STOP": "1",
            "HDVIA_PRODUCTION_LEDGER_READ": "0",
        }, clear=True))
        self.enterContext(offline())
        self.raw = make_inputs(CLOCK)
        self.questions = {r['number']: r for r in cases()}
        self.engine = SelfQALoop().engine

    def run_cases(self, *, named=False, split=False):
        raw = make_inputs(CLOCK, split_distances=split, named_detours=named)
        with bind(raw) as metadata:
            self.assertEqual(metadata['provider_receipts'], 96 if split else 88)
            self.assertFalse(metadata['publication_authorized'])
            self.assertFalse(metadata['execution_authorized'])
            failures = {}
            for number, row in self.questions.items():
                with self.subTest(number=number, named=named, split=split):
                    q, domain = row['question'], row['domain']
                    a = self.engine.answer(q, allow_inline_research=False)
                    decision = evaluate_case(q, domain, a, review_time=CLOCK)
                    if not decision['ok']:
                        failures[number] = decision['failures']
                    if named and not TRIAL and number in DETOURS:
                        self.assertEqual(a['data_status'], 'UNKNOWN')
                        self.assertFalse(a.get('operational_evidence'))
                        self.assertIn('knowledge_gap_declared', decision['failures'])
                    else:
                        self.assertEqual(a['data_status'], 'LIVE')
                        self.assertEqual(a['sources'], [SOURCE + str(number)])
                        self.assertIsNone(assess_operation(q, domain, a, CLOCK))
                        self.assertEqual(decision['failures'],
                                         ['place_context_missing'] if number in DETOURS and not named else [])
            self.assertEqual(set(failures), set() if named and TRIAL else DETOURS)
            self.assertEqual(len(self.questions), 88)
            print(json.dumps({'sample_only':True,'trial':TRIAL,'named':named,'split':split,
                              'questions':88,'matched':88-len(failures),'failures':failures}))

    def test_legacy(self):
        self.run_cases()

    def test_explicit_ordered_endpoints(self):
        self.run_cases(named=True)

    def test_split_measurements(self):
        self.run_cases(named=True, split=True)

    def test_invalid_snapshots_rejected(self):
        for fault in ('expired','future','stale','wrong_hash','wrong_subject','wrong_order',
                      'missing_coordinate','coordinate_changed','unknown_source','wrong_hash_of_file',
                      'duplicate_receipt','duplicate_source','duplicate_key','unauthorized','wrong_transport',
                      'wrong_commit','wrong_tree','execution_enabled','publication_enabled','wrong_clock'):
            with self.subTest(fault=fault):
                data=json.loads(self.raw)
                rows=data['provider_receipts']
                r=next(i for i in rows if i['domain']=='ROUTE')
                args={}
                if fault=='expired':
                    r.update(valid_from=(CLOCK-timedelta(minutes=1)).isoformat(),valid_to=CLOCK.isoformat())
                if fault=='future': r['observed_at']=(CLOCK+timedelta(seconds=1)).isoformat()
                if fault=='stale': r['observed_at']=(CLOCK-timedelta(hours=6,seconds=1)).isoformat()
                if fault=='wrong_hash': r['request_sha256']='0'*64
                if fault=='wrong_subject': r['subject_ids']=['dummy']
                if fault=='wrong_order': r['subject_ids'].reverse()
                if fault=='missing_coordinate': del r['coordinates']
                if fault=='coordinate_changed': r['coordinates'][0][0]+=0.1
                if fault=='unknown_source': r['source_url']=SOURCE+'unlisted'
                if fault=='wrong_hash_of_file': args['expected_sha256']='0'*64
                if fault=='duplicate_receipt': rows.append(dict(r))
                if fault=='duplicate_source': data['provider_sources'].append(r['source_url'])
                if fault=='unauthorized': r['status']='DENIED'
                if fault=='wrong_transport': r['transport_status']=200.0
                if fault=='wrong_commit': args['target_sha']='f'*40
                if fault=='wrong_tree': args['target_tree']='c'*40
                if fault=='execution_enabled': data['execution_authorized']=True
                if fault=='publication_enabled': data['publication_authorized']=True
                if fault=='wrong_clock': args['review_time']=CLOCK+timedelta(minutes=1)
                packet=encode(data)
                if fault=='duplicate_key': packet=b'{"schema":"duplicate",'+packet[1:]
                with self.assertRaises(ValueError):
                    with bind(packet,**args):
                        self.fail('Invalid packet entered review scope')

    def test_scope_isolation_guards(self):
        for key, value in [('VERCEL_ENV','preview'), ('HDVIA_AUTOMATION_STOP','0'),
                           ('HDVIA_PRODUCTION_LEDGER_READ','1'), ('VERCEL','1')]:
            with self.subTest(key=key), patch.dict(os.environ,{key:value}):
                with self.assertRaises(ValueError):
                    with bind(self.raw):
                        self.fail('Scope accepted outside isolated QA')

    def test_wrong_domain_and_conflicting_rows_never_answer(self):
        for fault in ['different_domain','conflicting_measurement']:
            with self.subTest(fault=fault):
                data=json.loads(self.raw)
                rows=data['provider_receipts']
                r=next(i for i in rows if i['source_url']==SOURCE+'29')
                if fault=='different_domain': r['domain']='SERVICE'
                else: rows.append({**r,'receipt_id':'synthetic-only:conflict','fact':'Tuyến thử dài 88888 km'})
                with bind(encode(data)):
                    q=self.questions[29]['question']
                    a=self.engine.answer(q,allow_inline_research=False)
                    self.assertEqual(a['data_status'],'UNKNOWN')
                    self.assertFalse(a.get('operational_evidence'))
                    self.assertFalse(evaluate_case(q,'ROUTE',a,review_time=CLOCK)['ok'])

    def test_scope_restored_after_exception(self):
        q=self.questions[29]['question']
        with self.assertRaisesRegex(RuntimeError,'stop test'):
            with bind(self.raw):
                result=self.engine.answer(q,allow_inline_research=False)
                self.assertIsNone(assess_operation(q,'ROUTE',result,CLOCK))
                raise RuntimeError('stop test')
        self.assertEqual(assess_operation(q,'ROUTE',result,CLOCK),'operational_snapshot_mismatch')

    def test_wrong_endpoint_order_and_waypoints(self):
        for number in sorted(DETOURS):
            endpoints=_scope(self.questions[number]['question'])
            origin, destination = (e['name'] for e in endpoints)
            prefix=f'Tuyến thay thế từ {origin} đến {destination} qua '
            valid='Điểm Mô Phỏng Hư Cấu'
            with self.subTest(number=number):
                self.assertEqual(_legacy_route_fields(prefix+valid,endpoints),{'alternative'} if TRIAL else set())
                self.assertEqual(_legacy_route_fields('Tuyến thay thế qua '+valid,endpoints),{'alternative'})
                for fact in [
                    f'Tuyến thay thế từ {destination} đến {origin} qua {valid}',
                    f'Tuyến thay thế từ {origin} đến Sai Tên qua {valid}',
                    f'Tuyến thay thế từ Sai Tên đến {destination} qua {valid}',
                    prefix+origin,prefix+destination,prefix,prefix+'đang bị chặn',
                    prefix+'không qua '+valid,prefix+valid+' hoặc điểm khác',
                    prefix+valid+' đến '+destination,prefix+valid+'. Thông tin hư cấu',
                    prefix+valid+' và '+prefix+valid,
                ]:
                    self.assertEqual(_legacy_route_fields(fact,endpoints),set(),fact)


if __name__=='__main__':
    main(verbosity=2)
