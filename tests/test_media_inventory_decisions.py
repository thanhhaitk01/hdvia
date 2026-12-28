"""Synthetic inventory decisions in stopped QA. No network or production access."""
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from qa.media_assessment import assess_media
from qa.media_review_scope import _digest, media_review_scope, reviewed_media_answer
from selfqa_catalog import fingerprint

WHEN = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
SOURCE = 'https://example.invalid/independent-reviewed-source'
SHOW = 'Ảnh và video đại diện đã kiểm chứng về Huế?'
LATEST = 'Ảnh đại diện mới nhất của Huế là ảnh nào?'
AUDIT = 'Kiểm kê kho ảnh của Huế có hồ sơ gắn sai địa điểm không?'
DECISIONS = ('RIGHTS_WITHDRAWN', 'WRONG_SUBJECT', 'SOURCE_UNCONFIRMED')


def _asset(slug, kind='image', day=21):
    stamp = f'2026-12-{day}T08:00:00+07:00'
    binding = dict(kind=kind, media_id=slug, entity_id='dst:hue', revision=3, media_url=f'https://example.invalid/{slug}', source_url=SOURCE)
    return {**binding, 'state':'APPROVED', 'rights':'DISPLAY_ALLOWED', 'license':'CC BY 4.0',
            'rights_valid_to':'2027-01-01T00:00:00+00:00', 'locator':'QA fixture location',
            'captured_at':stamp, 'capture_basis':'SOURCE_CAPTURE_METADATA',
            'content_review': {'state':'EXACT_CONTENT_CONFIRMED', 'binding_sha256':_digest(binding),
                               'reviewed_at':'2026-12-26T10:00:00+00:00',
                               'capture_sha256':_digest({'media_id':slug,'revision':3,'captured_at':stamp})}}


def adverse(asset, decision, review_entity_id=None):
    binding = {key: asset[key] for key in ('media_id','entity_id','revision','media_url','source_url','kind')}
    binding.update(review_entity_id=review_entity_id or 'dst:hue', decision=decision)
    asset['inventory_review'] = dict(decision=decision, reviewed_at=WHEN.isoformat(),
                                     binding_sha256=_digest(binding))
    return asset


class MediaInventoryDecisionTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {'VERCEL_ENV': 'qa', 'HDVIA_AUTOMATION_STOP': '1',
                                       'HDVIA_PRODUCTION_LEDGER_READ': '0'}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def replay(self, question, *items):
        records = list(items)
        receipt = dict(request_sha256=fingerprint(question), entity_id='dst:hue', assets=records,
                       inventory_sha256=_digest(records), complete_comparison=True, complete_inventory=True,
                       scope='EXACT_REQUEST_SNAPSHOT', checked_at=WHEN.isoformat())
        with media_review_scope([receipt], allowed_sources={SOURCE}, instant=WHEN):
            result = reviewed_media_answer(question, instant=WHEN)
            if result:
                self.assertIsNone(assess_media(question, result, instant=WHEN))
            return result

    def test_inventory_findings_override_prior_display_approval(self):
        for decision in DECISIONS:
            with self.subTest(decision=decision):
                photo = adverse(_asset('held'), decision)
                answer = self.replay(AUDIT, photo, _asset('other'))
                self.assertEqual([a['media_id'] for a in answer['media_evidence']], ['other'])
                self.assertEqual(answer['inventory_findings'], [{'media_id':'held', 'decision':decision}])

    def test_latest_and_combined_requests_cannot_reuse_disputed_assets(self):
        for decision in DECISIONS:
            for question in (LATEST, SHOW):
                with self.subTest(decision=decision, question=question):
                    photo = adverse(_asset('held'), decision)
                    self.assertIsNone(self.replay(question, photo, _asset('film', 'video')))
        self.assertIsNone(self.replay(SHOW, _asset('clean'), adverse(_asset('film','video'), DECISIONS[0])))

    def test_no_unsupported_quarantine_or_fallback_to_approval(self):
        for invalid in ('invalid', {'decision': 'RIGHTS_WITHDRAWN'}, {'decision': 'OTHER'}):
            with self.subTest(review=invalid):
                photo = dict(_asset('held'), inventory_review=invalid)
                self.assertIsNone(self.replay(AUDIT, photo))
                self.assertIsNone(self.replay(LATEST, photo))

    def test_invalid_or_future_decisions_never_become_findings(self):
        for changes in ({'decision': ['WRONG_SUBJECT']}, {'binding_sha256': 'wrong'},
                        {'reviewed_at': '2026-12-27T00:00:00+00:00'}):
            with self.subTest(changes=changes):
                photo = adverse(_asset('held'), 'WRONG_SUBJECT')
                photo['inventory_review'].update(changes)
                self.assertIsNone(self.replay(AUDIT, photo))
                self.assertIsNone(self.replay(LATEST, photo))

    def test_clean_alternative_never_restores_disputed_item(self):
        held = adverse(_asset('held', day=22), 'RIGHTS_WITHDRAWN')
        clean = _asset('clean')
        film = _asset('film', 'video')
        answer = self.replay(SHOW, held, clean, film)
        self.assertEqual([a['media_id'] for a in answer['media_evidence']], ['clean', 'film'])
        self.assertIsNone(self.replay(LATEST, held, clean))

    def test_quarantine_keeps_individually_reviewed_mislabels(self):
        photo = dict(_asset('mislabel'), state='QUARANTINED', entity_id='dst:other')
        result = self.replay(AUDIT, adverse(photo, 'WRONG_SUBJECT'))
        self.assertEqual(result['inventory_findings'], [{'media_id':'mislabel','decision':'WRONG_SUBJECT'}])
        self.assertEqual(result['media_evidence'], [])

    def test_unchallenged_media_remain_available(self):
        for question in (SHOW, LATEST, AUDIT):
            with self.subTest(question=question):
                result = self.replay(question, _asset('photo'), _asset('film', 'video'))
                self.assertIn('photo', [a['media_id'] for a in result['media_evidence']])
