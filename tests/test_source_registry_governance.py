import unittest

from source_registry import get_source


class SourceRegistryGovernanceTests(unittest.TestCase):
    def test_khamphadisan_is_manual_review_and_name_only(self):
        source = get_source("khamphadisan")
        self.assertEqual(source["policy"], "MANUAL_REVIEW_ONLY")
        self.assertEqual(source["ingest_mode"], "name_only")
        self.assertEqual(set(source["data_types"]), {"tourism", "poi"})
        self.assertNotIn("metadata_and_compact_summary", source.values())


if __name__ == "__main__":
    unittest.main()
