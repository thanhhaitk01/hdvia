import json
import unittest
from pathlib import Path

from continuous_knowledge_media_engine import resolve_core_linkage


class ContinuousKnowledgeLinkageTests(unittest.TestCase):
    def setUp(self):
        self.core = {
            "destinations": [
                {"destination_id": "dst:hoi-an", "name": "Hội An", "slug": "hoi-an", "admin_id": "adm:48"}
            ],
            "administrative": [
                {"admin_id": "adm:01", "name": "Thành phố Hà Nội", "slug": "ha-noi", "aliases": ["Hà Nội"]},
                {"admin_id": "adm:48", "name": "Thành phố Đà Nẵng", "slug": "da-nang",
                 "aliases": ["Đà Nẵng", "Quảng Nam", "Hội An"], "formed_from": ["Đà Nẵng", "Quảng Nam"]},
            ],
        }

    def test_existing_destination_uses_its_canonical_id(self):
        self.assertEqual(resolve_core_linkage("Hội An", self.core), ("dst:hoi-an", "adm:48"))

    def test_administrative_alias_uses_existing_admin_id(self):
        self.assertEqual(resolve_core_linkage("Hà Nội", self.core), (None, "adm:01"))

    def test_reusable_linkage_index_preserves_existing_resolution_rules(self):
        from continuous_knowledge_media_engine import build_core_linkage_resolver
        resolver=build_core_linkage_resolver(self.core)
        for name in ("Hội An","Hà Nội","Quảng Nam","Lăng Khải Định",""):
            self.assertEqual(resolver(name),resolve_core_linkage(name,self.core))
        self.core["destinations"].append({"destination_id":"dst:other","name":"Hội An","admin_id":"adm:99"})
        # Rebuild on the next cycle, not globally across canonical revisions.
        self.assertEqual(build_core_linkage_resolver(self.core)("Hội An"),
                         resolve_core_linkage("Hội An",self.core))

    def test_unknown_poi_does_not_get_a_fabricated_destination_id(self):
        self.assertEqual(resolve_core_linkage("Lăng Khải Định", self.core), (None, None))

    def test_ambiguous_admin_alias_is_not_linked(self):
        self.core["administrative"].append({
            "admin_id": "adm:99", "name": "Đơn vị thử nghiệm", "aliases": ["Hà Nội"]
        })
        self.assertEqual(resolve_core_linkage("Hà Nội", self.core), (None, None))

    def test_committed_auto_seed_has_no_dangling_or_misclassified_canonical_references(self):
        root = Path(__file__).resolve().parents[1] / "data" / "warehouse"
        seed = json.loads((root / "seed_v2.json").read_text(encoding="utf-8"))
        auto = json.loads((root / "auto_seed.json").read_text(encoding="utf-8"))
        destination_ids = {row["destination_id"] for row in seed.get("destinations", [])}
        admin_ids = {row["admin_id"] for row in seed.get("administrative", [])}

        for row in auto.get("core", {}).get("knowledge", []):
            if row.get("destination_id"):
                self.assertIn(row["destination_id"], destination_ids, row.get("knowledge_id"))
            if row.get("admin_id"):
                self.assertIn(row["admin_id"], admin_ids, row.get("knowledge_id"))
            expected_destination, expected_admin = resolve_core_linkage(row.get("place"), seed)
            self.assertEqual(row.get("destination_id"), expected_destination, row.get("knowledge_id"))
            self.assertEqual(row.get("admin_id"), expected_admin, row.get("knowledge_id"))


if __name__ == "__main__":
    unittest.main()


def test_conflicting_administrative_parents_never_depend_on_row_order():
    rows = [{"name": "QA", "destination_id": "dst:qa", "admin_id": parent}
            for parent in ("adm:01", "adm:48")]
    for order in (rows, rows[::-1]):
        assert resolve_core_linkage("QA", {"destinations": order}) == ("dst:qa", None)
    assert resolve_core_linkage("QA", {"destinations": rows[:1] * 2}) == ("dst:qa", "adm:01")


def test_seed_reference_resolves_admins_and_does_not_misclassify_pois(synthetic_linked_graph):
    # Exercise the resolver on an isolated linked seed. The release seed
    # is intentionally empty and is independently checked by the CI gate.
    seed = synthetic_linked_graph
    for row in seed["administrative"]:
        row["aliases"] = [row["name"].removeprefix("Tỉnh ").removeprefix("Thành phố ")]
    assert resolve_core_linkage("Điện Biên", seed) == (None, "adm:11")
    assert resolve_core_linkage("Hội An", seed) == ("dst:hoi-an", "adm:48")
    assert resolve_core_linkage("Phong Nha", seed) == (None, None)
    assert resolve_core_linkage("Mỹ Sơn", seed) == (None, None)
