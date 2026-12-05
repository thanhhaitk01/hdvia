import unittest

from data_core_bridge import DataCoreBridge


class DataCoreBridgeResolutionTests(unittest.TestCase):
    def test_accented_alias_resolves_to_canonical_destination(self):
        records = {"destinations": [
            {"destination_id": "dst:hoi-an", "name": "Hội An", "slug": "hoi-an", "aliases": ["Faifo"]}
        ]}
        bridge = DataCoreBridge(lambda: None)
        self.assertEqual(bridge.resolve_destination_ids([{"name": "HOI AN"}], records), ["dst:hoi-an"])
        self.assertEqual(bridge.resolve_destination_ids([{"name": "Faifo"}], records), ["dst:hoi-an"])

    def test_ambiguous_alias_is_not_resolved_by_iteration_order(self):
        records = {"destinations": [
            {"destination_id": "dst:old-a", "name": "Địa danh A", "aliases": ["Tên cũ"]},
            {"destination_id": "dst:old-b", "name": "Địa danh B", "aliases": ["Tên cũ"]},
        ]}
        bridge = DataCoreBridge(lambda: None)
        self.assertEqual(bridge.resolve_destination_ids([{"name": "Tên cũ"}], records), [])

    def test_repeated_alias_for_same_destination_remains_resolvable(self):
        records = {"destinations": [
            {"destination_id": "dst:hoi-an", "name": "Hội An", "aliases": ["Phố cổ", "Phố cổ"]}
        ]}
        bridge = DataCoreBridge(lambda: None)
        self.assertEqual(bridge.resolve_destination_ids([{"name": "Phố cổ"}], records), ["dst:hoi-an"])


if __name__ == "__main__":
    unittest.main()
