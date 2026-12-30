"""Regression checks for geographic grouping of approved campaign cases."""
import unicodedata
from unittest import TestCase
from unittest.mock import patch

from campaign_rollover import catalogue, descriptor
from online_training_campaign import geography
from test_adaptive_training_engine import claim


class ProvinceAttributionTests(TestCase):
    def test_real_index_destination_and_administrative_ids(self):
        rows = [claim(i, eid) for i, eid in enumerate(
            ("dst:da-nang", "dst:hoi-an", "dst:hue", "adm:01", "adm:00", "unknown:48"))]
        rows[-1].update(entity="Đà Nẵng", question="Hội An thuộc tỉnh nào?")
        self.assertEqual(geography(rows), {
            "fixture:0": "48", "fixture:1": "48", "fixture:2": "46",
            "fixture:3": "01", "fixture:4": "UNMAPPED", "fixture:5": "UNMAPPED",
        })

    def test_exact_ids_disambiguate_aliases_and_reject_conflicts(self):
        exact = {
            "trùng tên": {
                "rec:a": {"province": unicodedata.normalize("NFD", "  ĐÀ  NẴNG ")},
                "rec:b": {"admin_unit": "Thành phố Huế"},
                "rec:c": {"admin_code": "48", "province": "Huế"},
                "rec:d": {"province_code": "01"},
                "rec:e": {"province": "Huế"},
                "rec:f": {"province": "Huế", "admin_code": "00"},
                "rec:g": {"province": "Huế", "is_geographic": False},
                "rec:h": {"province_code": "48", "recognition_status": "PENDING_OFFICIAL_RECONCILIATION"},
                "adm:48": {"province": "Huế"},
            },
            "tên khác": {"rec:a": {"admin_code": "48"}, "rec:e": {"admin_code": "48"}},
        }
        rows = [claim(i, eid) for i, eid in enumerate(exact["trùng tên"])]
        with patch("online_training_campaign.build_index", return_value=({False: exact, True: {}}, {})):
            result = geography(rows)
        self.assertEqual([result[r["knowledge_id"]] for r in rows],
                         ["48", "46", "UNMAPPED", "01"] + ["UNMAPPED"] * 5)

    def test_rebucketing_keeps_snapshot_and_checkpoint_identities(self):
        rows = [claim(i, eid) for i, eid in enumerate(("dst:da-nang", "dst:hue", "adm:01", "other:x"))]

        def identities():
            manifest, geo, cases, coverage, _ = catalogue(rows, "a" * 40)
            descriptors = [descriptor(c, manifest, geo) for c in cases]
            for item in descriptors:
                item.pop("province_code")
            return manifest.identity, sorted(descriptors, key=lambda d: d["case_id"]), coverage

        with patch("online_training_campaign.build_index", return_value=({False: {}, True: {}}, {})):
            snapshot_before, ids_before, coverage_before = identities()
        snapshot_after, ids_after, coverage_after = identities()
        self.assertEqual((coverage_before, coverage_after), (["01"], ["01", "46", "48"]))
        self.assertEqual(snapshot_before, snapshot_after)
        self.assertEqual(ids_before, ids_after)
