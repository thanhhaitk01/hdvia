import unittest

from data_core import COLLECTIONS, graph_integrity_report, resolve_context, validate


class AdministrativeTemporalHierarchyTests(unittest.TestCase):
    def test_province_identity_remains_backward_compatible(self):
        province = validate("administrative", {
            "code": "48",
            "slug": "da-nang",
            "name": "Thành phố Đà Nẵng",
            "type": "thành phố",
            "region": "Miền Trung",
            "effective_from": "2025-07-01",
            "source": "fixture",
        })
        self.assertEqual(province["admin_id"], "adm:48")
        self.assertEqual(province["admin_level"], "province")

    def test_commune_identity_is_level_and_effective_date_aware(self):
        province = validate("administrative", {
            "code": "48", "slug": "da-nang", "name": "Thành phố Đà Nẵng",
            "type": "thành phố", "region": "Miền Trung",
            "effective_from": "2025-07-01", "source": "fixture",
        })
        current = validate("administrative", {
            "code": "00001", "slug": "xa-thu-nghiem", "name": "Xã thử nghiệm",
            "type": "xã", "admin_level": "commune", "region": "Miền Trung",
            "parent_admin_id": province["admin_id"], "effective_from": "2025-07-01",
            "source": "fixture",
        })
        historical = validate("administrative", {
            "code": "00001", "slug": "xa-thu-nghiem-cu", "name": "Xã thử nghiệm cũ",
            "type": "xã", "admin_level": "commune", "region": "Miền Trung",
            "effective_from": "1990-01-01", "source": "fixture",
        })
        self.assertTrue(current["admin_id"].startswith("adm:commune:00001:"))
        self.assertNotEqual(current["admin_id"], historical["admin_id"])

    def test_special_zone_has_its_own_admin_level(self):
        row = validate("administrative", {
            "code": "00099", "slug": "dac-khu-thu-nghiem",
            "name": "Đặc khu thử nghiệm", "type": "đặc khu",
            "region": "Miền Trung", "effective_from": "2025-07-01",
            "source": "fixture",
        })
        self.assertEqual(row["admin_level"], "special_zone")
        self.assertTrue(row["admin_id"].startswith("adm:special_zone:00099:"))

    def test_context_expands_only_explicit_parent_admin_links(self):
        records = {kind: [] for kind in COLLECTIONS}
        records["administrative"] = [
            {"admin_id": "adm:48", "code": "48", "admin_level": "province"},
            {"admin_id": "adm:commune:00001:test", "code": "00001",
             "admin_level": "commune", "parent_admin_id": "adm:48"},
        ]
        records["destinations"] = [
            {"destination_id": "dst:commune-place", "admin_id": "adm:commune:00001:test"}
        ]
        records["knowledge"] = [
            {"knowledge_id": "kn:commune", "admin_id": "adm:commune:00001:test"},
            {"knowledge_id": "kn:province", "admin_id": "adm:48"},
        ]
        graph = resolve_context(records, destination_id="dst:commune-place")
        self.assertEqual(
            {row["admin_id"] for row in graph["administrative"]},
            {"adm:48", "adm:commune:00001:test"},
        )
        self.assertEqual(
            {row["knowledge_id"] for row in graph["knowledge"]},
            {"kn:commune", "kn:province"},
        )

    def test_historical_relation_targets_are_integrity_checked(self):
        records = {kind: [] for kind in COLLECTIONS}
        records["administrative"] = [
            {"admin_id": "adm:48", "code": "48"},
            {"admin_id": "adm:commune:00001:test", "code": "00001",
             "parent_admin_id": "adm:48",
             "relations": [{
                 "relation_type": "PARTIAL_TRANSFER_TO",
                 "target_admin_id": "adm:missing",
             }]},
        ]
        report = graph_integrity_report(records)
        self.assertTrue(any(
            issue["kind"] == "administrative"
            and issue.get("field") == "relations.target_admin_id"
            and issue.get("value") == "adm:missing"
            for issue in report["issues"]
        ))


if __name__ == "__main__":
    unittest.main()
