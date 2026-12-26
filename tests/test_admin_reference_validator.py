import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_admin_reference import build_candidate, validate_payloads


class DownloadTests(unittest.TestCase):
    def test_transient_and_permanent_http_errors(self):
        from unittest.mock import patch, MagicMock
        from urllib.error import HTTPError
        from validate_admin_reference import _download
        def error(status):
            return HTTPError("https://example.invalid", status, "test", {}, None)
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"ok":true}'
        with patch("validate_admin_reference.time.sleep") as sleep, patch(
                "validate_admin_reference.urllib.request.urlopen",
                side_effect=[error(503), response]) as fetch:
            self.assertEqual(_download("xa.json"), {"ok": True})
            sleep.assert_called_once_with(2)
            self.assertEqual(fetch.call_args_list[0], fetch.call_args_list[1])
        for status, limit in [(503, 3), (429, 1), (403, 1), (404, 1)]:
            with patch("validate_admin_reference.time.sleep"), patch(
                    "validate_admin_reference.urllib.request.urlopen",
                    side_effect=[error(status) for _ in range(limit)]) as fetch:
                with self.assertRaises(HTTPError):
                    _download("xa.json")
                self.assertEqual(fetch.call_count, limit)


class AdministrativeReferenceValidatorTests(unittest.TestCase):
    def setUp(self):
        self.provinces = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [{"ma_tinh": "01", "so_don_vi_cap_xa": 2}],
        }
        self.communes = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [
                {"ma_xa": "00001", "ma_tinh": "01"},
                {"ma_xa": "00002", "ma_tinh": "01"},
            ],
        }
        self.mapping = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [
                {"ma_xa_cu": "00010", "ma_xa_moi": "00001", "pham_vi": "toàn bộ"},
                {"ma_xa_cu": "00010", "ma_xa_moi": "00002", "pham_vi": "một phần"},
            ],
        }
        self.expected = {"provinces": 1, "communes": 2, "legacy_mapping": 2}

    def test_valid_snapshot_and_one_to_many_mapping_pass(self):
        report = validate_payloads(
            self.provinces, self.communes, self.mapping, expected=self.expected
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["counts"]["communes"], 2)
        self.assertEqual(report["counts"]["mapping_rows_with_partial_or_remainder_scope"], 1)

    def test_duplicate_commune_code_and_wrong_province_total_fail(self):
        self.communes["dong"].append({"ma_xa": "00002", "ma_tinh": "01"})
        report = validate_payloads(
            self.provinces, self.communes, self.mapping, expected=self.expected
        )
        self.assertFalse(report["ok"])
        self.assertIn("commune_codes_missing_or_duplicate", report["errors"])
        self.assertTrue(any(x.startswith("province_total_mismatch") for x in report["errors"]))

    def test_mapping_to_unknown_new_commune_fails(self):
        self.mapping["dong"][0]["ma_xa_moi"] = "99999"
        report = validate_payloads(
            self.provinces, self.communes, self.mapping, expected=self.expected
        )
        self.assertFalse(report["ok"])
        self.assertIn("mapping_targets_missing:1", report["errors"])

    def test_current_province_name_and_type_drift_is_reported(self):
        provinces = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [
                {"ma_tinh": "22", "ten_day_du": "Thành phố Quảng Ninh", "loai": "Thành phố", "so_don_vi_cap_xa": 2}
            ],
        }
        core = [
            {"code": "22", "name": "Tỉnh Quảng Ninh", "type": "tỉnh"}
        ]
        communes = {
            **self.communes,
            "dong": [
                {"ma_xa": "00001", "ma_tinh": "22"},
                {"ma_xa": "00002", "ma_tinh": "22"},
            ],
        }
        report = validate_payloads(
            provinces, communes, self.mapping,
            expected={"provinces": 1, "communes": 2, "legacy_mapping": 2},
            core_provinces=core,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["counts"]["core_province_drift"], 1)
        self.assertIn("core_province_drift:1", report["warnings"])
        self.assertEqual(report["core_province_drift_records"][0]["code"], "22")

    def test_candidate_keeps_only_names_identifiers_types_and_scope(self):
        provinces = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [{
                "ma_tinh": "01", "ten_day_du": "Tỉnh A", "loai": "Tỉnh",
                "so_don_vi_cap_xa": 2, "url": "https://example.invalid/tinh-a",
            }],
        }
        communes = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [{
                "ma_xa": "00001", "ten": "Xã A", "loai": "Xã",
                "ma_tinh": "01", "ten_tinh": "Tỉnh A",
                "ma_buu_chinh": "12345", "dien_tich_km2": 1.2,
                "quy_mo_dan_so": 5000, "url": "https://example.invalid/xa-a",
            }],
        }
        mapping = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [{
                "ma_xa_cu": "00010", "ten_xa_cu": "Xã cũ",
                "quan_huyen_cu": "Huyện cũ", "tinh_cu": "Tỉnh cũ",
                "ma_xa_moi": "00001", "ten_xa_moi": "Xã A",
                "ma_tinh": "01", "ten_tinh": "Tỉnh A", "pham_vi": "toàn bộ",
                "dan_so": 999, "url": "https://example.invalid/mapping",
            }],
        }
        report = validate_payloads(
            provinces, communes, mapping,
            expected={"provinces": 1, "communes": 1, "legacy_mapping": 1},
        )
        candidate = build_candidate(provinces, communes, mapping, report)
        self.assertEqual(set(candidate["provinces"][0]), {"ma_tinh", "ten_day_du", "loai"})
        self.assertEqual(set(candidate["communes"][0]), {
            "ma_xa", "ten", "loai", "ma_tinh", "ten_tinh",
        })
        self.assertEqual(set(candidate["legacy_mapping"][0]), {
            "ma_xa_cu", "ten_xa_cu", "quan_huyen_cu", "tinh_cu",
            "ma_xa_moi", "ten_xa_moi", "ma_tinh", "ten_tinh",
            "pham_vi", "ten_danh_muc_cu",
        })
        self.assertNotIn("ma_buu_chinh", candidate["communes"][0])
        self.assertNotIn("dien_tich_km2", candidate["communes"][0])
        self.assertNotIn("quy_mo_dan_so", candidate["communes"][0])
        self.assertNotIn("url", candidate["communes"][0])

    def test_scope_categories_and_one_to_many_relationships_are_reported(self):
        mapping = {
            "du_lieu_den": "20/09/2026",
            "giay_phep": "CC BY 4.0",
            "dong": [
                {"ma_xa_cu": "00010", "ma_xa_moi": "00001", "pham_vi": "toàn bộ"},
                {"ma_xa_cu": "00010", "ma_xa_moi": "00002", "pham_vi": "một phần"},
                {"ma_xa_cu": "00011", "ma_xa_moi": "00002", "pham_vi": "phần còn lại"},
                {"ma_xa_cu": "00012", "ma_xa_moi": "00001", "pham_vi": "phần còn lại sau khi sáp nhập vào phường Một"},
                {"ma_xa_cu": "", "ma_xa_moi": "00001", "pham_vi": "đến 20/9/2026"},
                {"ma_xa_cu": "", "ma_xa_moi": "00002", "pham_vi": "do huyện quản lý"},
                {"ma_xa_cu": "", "ma_xa_moi": "00001", "pham_vi": "bao gồm cụm đảo"},
            ],
        }
        report = validate_payloads(
            self.provinces, self.communes, mapping,
            expected={"provinces": 1, "communes": 2, "legacy_mapping": 7},
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["counts"]["mapping_scope_categories"], {
            "WHOLE": 1, "PARTIAL": 1, "REMAINDER": 1,
            "REMAINDER_WITH_TARGETS": 1, "TEMPORAL_REFERENCE": 1,
            "ADMINISTRATIVE_NOTE": 1, "GEOGRAPHIC_NOTE": 1,
        })
        self.assertEqual(report["counts"]["mapping_rows_without_old_code_by_scope_category"], {
            "TEMPORAL_REFERENCE": 1, "ADMINISTRATIVE_NOTE": 1, "GEOGRAPHIC_NOTE": 1,
        })
        self.assertEqual(report["counts"]["old_codes_with_multiple_new_targets"], 1)
        self.assertEqual(report["counts"]["rows_for_old_codes_with_multiple_new_targets"], 2)
        self.assertEqual(report["counts"]["max_new_targets_per_old_code"], 2)

    def test_candidate_never_claims_verified(self):
        report = validate_payloads(
            self.provinces, self.communes, self.mapping, expected=self.expected
        )
        candidate = build_candidate(
            self.provinces, self.communes, self.mapping, report
        )
        self.assertEqual(candidate["metadata"]["dataset_status"], "CANDIDATE_UNVERIFIED")
        self.assertTrue(candidate["metadata"]["official_validation_required"])


if __name__ == "__main__":
    unittest.main()
