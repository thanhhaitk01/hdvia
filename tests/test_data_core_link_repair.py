import unittest

from data_core_link_repair import (
    reconcile_auto_knowledge_links,
    should_skip_legacy_auto_knowledge,
)


class DataCoreLinkRepairTests(unittest.TestCase):
    def test_legacy_mirror_is_skipped_when_core_copy_exists(self):
        self.assertTrue(should_skip_legacy_auto_knowledge(
            "knowledge", "kn:auto:abc", {"kn:auto:abc"}
        ))
        self.assertFalse(should_skip_legacy_auto_knowledge(
            "knowledge", "kn:curated", {"kn:auto:abc"}
        ))
        self.assertFalse(should_skip_legacy_auto_knowledge(
            "media", "kn:auto:abc", {"kn:auto:abc"}
        ))

    def test_repair_changes_only_generated_record_link_fields(self):
        existing = {
            "knowledge_id": "kn:auto:abc",
            "title": "Hà Nội",
            "content": "Nội dung đã được lưu.",
            "destination_id": "dst:ha-noi",
            "admin_id": "",
            "status": "ACTIVE",
        }
        canonical = {"destination_id": None, "admin_id": "adm:01"}
        repaired = reconcile_auto_knowledge_links(
            existing, canonical, {"dst:hoi-an", "dst:hue"}, {"adm:01"}
        )
        self.assertIsNone(repaired["destination_id"])
        self.assertEqual(repaired["admin_id"], "adm:01")
        self.assertEqual(repaired["title"], existing["title"])
        self.assertEqual(repaired["content"], existing["content"])
        self.assertEqual(repaired["status"], existing["status"])

    def test_valid_existing_links_are_preserved(self):
        existing = {
            "knowledge_id": "kn:auto:abc",
            "destination_id": "dst:hoi-an",
            "admin_id": "adm:48",
        }
        repaired = reconcile_auto_knowledge_links(
            existing, {"destination_id": None, "admin_id": None},
            {"dst:hoi-an"}, {"adm:48"}
        )
        self.assertEqual(repaired, existing)

    def test_curated_record_is_never_modified(self):
        existing = {"knowledge_id": "kn:curated", "destination_id": "dst:legacy"}
        repaired = reconcile_auto_knowledge_links(
            existing, {"destination_id": "dst:hoi-an", "admin_id": "adm:48"},
            {"dst:hoi-an"}, {"adm:48"}
        )
        self.assertEqual(repaired, existing)


if __name__ == "__main__":
    unittest.main()
