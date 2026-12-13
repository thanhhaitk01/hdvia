"""Regression cases for malformed provider responses and image selection."""
import unittest
from unittest.mock import patch, MagicMock
from image_entity_resolution import VerifiedImageResolver
from public_apis import PublicProvider, overpass_query


class Adapter:
    live_image_vision = True
    def __init__(self, answers): self.answers = answers
    def image(self, name):
        return {'ok': True, 'data': {'query': {'pages': {
            str(i): {'title': f'File:Japanese Bridge Hoi An {i}.jpg', 'imageinfo': [{'url': url, 'extmetadata': {'ImageDescription': {'value': 'Japanese Bridge Hoi An'}, 'LicenseShortName': {'value': 'CC BY 4.0'}}}]}
            for i, url in enumerate(self.answers)}}}}
    def verify_image(self, url, name, context=''):
        return {'ok': True, 'result': {'analysis': self.answers[url]}}


def evidence(**changes):
    return {'match_score': 96, 'verdict': 'MATCH', 'observed_subjects': ['Japanese Bridge Hoi An'], 'contradictions': [], **changes}


class MediaIntegrityTests(unittest.TestCase):
    def test_empty_or_invalid_subject_cannot_approve(self):
        for subjects in ([], [' '], [None], 'unstructured subject', [123]):
            with self.subTest(subjects=subjects):
                resolver=VerifiedImageResolver(Adapter({'https://example.test/a.jpg':evidence(observed_subjects=subjects)}))
                self.assertFalse(resolver.resolve('Chùa Cầu Hội An')['ok'])
                self.assertFalse(resolver.verify_known_image('https://example.test/a.jpg','Chùa Cầu Hội An')['ok'])

    def test_invalid_score_cannot_be_clamped_into_match(self):
        for score in (101, -1, float('nan'), float('inf'), 'Infinity', 'invalid'):
            with self.subTest(score=score):
                resolver=VerifiedImageResolver(Adapter({'https://example.test/a.jpg':evidence(match_score=score)}))
                self.assertFalse(resolver.resolve('Chùa Cầu Hội An')['ok'])
                self.assertFalse(resolver.verify_known_image('https://example.test/a.jpg','Chùa Cầu Hội An')['ok'])

    def test_valid_candidate_not_displaced_by_invalid_metadata_tie(self):
        resolver=VerifiedImageResolver(Adapter({'https://example.test/a.jpg':evidence(observed_subjects=[]), 'https://example.test/b.jpg':evidence(match_score=90)}))
        result=resolver.resolve('Chùa Cầu Hội An')
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['image_url'],'https://example.test/b.jpg')

    def test_valid_pixel_match_still_accepted(self):
        resolver=VerifiedImageResolver(Adapter({'https://example.test/a.jpg':evidence()}))
        self.assertTrue(resolver.resolve('Chùa Cầu Hội An')['ok'])
        self.assertTrue(resolver.verify_known_image('https://example.test/a.jpg','Chùa Cầu Hội An')['ok'])


class ProviderIntegrityTests(unittest.TestCase):
    def response(self, body):
        res=MagicMock();res.__enter__.return_value=res;res.read.return_value=body;res.status=200
        res.headers.get_content_charset.return_value='utf-8';return res

    def test_unusable_json_not_success(self):
        for body in (b'<html>maintenance</html>', b'', b'{', b'null', b'42', b'"text"', b'{"x":NaN}', b'\xff'):
            with self.subTest(body=body), patch('public_apis.urllib.request.urlopen',return_value=self.response(body)) as opened:
                result=PublicProvider('qa','https://example.test','QA').get('/x')
                self.assertFalse(result['ok']);self.assertEqual(result['failure_class'],'INVALID_PAYLOAD')
                opened.assert_called_once()

    def test_json_objects_and_lists_still_supported(self):
        for body in (b'{}', b'[]', b'{"places":[1]}'):
            with self.subTest(body=body), patch('public_apis.urllib.request.urlopen',return_value=self.response(body)):
                self.assertTrue(PublicProvider('qa','https://example.test','QA').get('/x')['ok'])

    def test_post_rejects_unusable_payload(self):
        with patch('public_apis._throttle_public_host'), patch('public_apis.urllib.request.urlopen',return_value=self.response(b'null')):
            result=overpass_query('[out:json];out;')
        self.assertFalse(result['ok']);self.assertEqual(result['failure_class'],'INVALID_PAYLOAD')
