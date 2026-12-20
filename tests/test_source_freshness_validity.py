from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from source_freshness import temporal_status, assess_freshness
from travel_intelligence_brain import build_travel_brain

UTC = timezone.utc
NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)

class TestValidity(unittest.TestCase):
    def test_local_day_inclusive_end(self):
        self.assertEqual(temporal_status({'valid_to':'2026-12-13'}, NOW), 'CURRENT_OR_UNDATED')
    def test_local_day_start(self):
        now = datetime(2026, 12, 12, 18, tzinfo=UTC) # 01:00 in Vietnam on 13th
        self.assertEqual(temporal_status({'valid_from':'2026-12-13'}, now), 'CURRENT_OR_UNDATED')
    def test_local_end_boundary(self):
        now = datetime(2026, 12, 13, 17, tzinfo=UTC)
        self.assertEqual(temporal_status({'valid_to':'2026-12-13'}, now), 'EXPIRED_OR_HISTORICAL')
    def test_exact_expiration(self):
        self.assertEqual(temporal_status({'valid_to':NOW.isoformat()}, NOW), 'EXPIRED_OR_HISTORICAL')
    def test_planned(self):
        self.assertEqual(temporal_status({'valid_from':'2026-12-14'}, NOW), 'PLANNED')
    def test_undated(self):
        self.assertEqual(temporal_status({}, NOW), 'CURRENT_OR_UNDATED')
    def test_bad_bounds(self):
        for row in ({'valid_from':'không rõ'}, {'valid_to':'2026-02-30'}, {'valid_to':False},
                    {'valid_to':'2026-12-13T21:00:00'}, {'valid_from':'2026-12-14','valid_to':'2026-12-13'},
                    {'valid_from':NOW.isoformat(),'valid_to':NOW.isoformat()}):
            with self.subTest(row=row):
                self.assertEqual(temporal_status(row, NOW), 'INVALID_VALIDITY')
    def test_same_day_valid(self):
        self.assertEqual(temporal_status({'valid_from':'2026-12-13','valid_to':'2026-12-13'}, NOW), 'CURRENT_OR_UNDATED')
    def test_report_invalid(self):
        result = assess_freshness([{'fact':'Giờ mở cửa','valid_to':'???'}], now=NOW)
        self.assertTrue(result['has_invalid_validity'])
        self.assertEqual(result['items'][0]['temporal_status'],'INVALID_VALIDITY')
    def test_reasoning_warning(self):
        # Invalid metadata must not become a ready-to-use current observation.
        r = build_travel_brain('Đền Ngọc Sơn',profile={'sources':['test'], 'evidence':[{'fact':'Giờ mở cửa','valid_to':'???'}]})
        self.assertEqual(r['reasoning']['status'],'PARTIAL_DATA')
        self.assertEqual(r['reasoning']['temporal_warning_count'],1)
        self.assertIn('hiệu lực',r['reasoning']['next_action'])
    def test_conflict_priority_unchanged(self):
        r=build_travel_brain('Đền Ngọc Sơn',profile={'evidence':[{'subject':'hours','fact':'A','valid_to':'???'}, {'subject':'hours','fact':'B'}]})
        self.assertEqual(r['reasoning']['status'],'CONFLICT_REQUIRES_VERIFICATION')
