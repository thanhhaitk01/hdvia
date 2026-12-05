import unittest

from data_core import validate


class AdministrativeIdentityContractTests(unittest.TestCase):
    def test_generated_admin_id_matches_child_province_code_reference(self):
        admin = validate("administrative", {
            "code": "01",
            "slug": "ha-noi",
            "name": "Thành phố Hà Nội",
            "type": "thành phố",
            "region": "Miền Bắc",
            "effective_from": "2025-07-01",
            "source": "test fixture",
        })
        destination = validate("destinations", {
            "slug": "ha-noi-test",
            "name": "Điểm thử Hà Nội",
            "province_code": "01",
            "type": "điểm đến",
            "overview": "Bản ghi dùng để kiểm tra liên kết hành chính.",
        })

        self.assertEqual(admin["admin_id"], "adm:01")
        self.assertEqual(destination["admin_id"], admin["admin_id"])


if __name__ == "__main__":
    unittest.main()
