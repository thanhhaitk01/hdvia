"""A valid administrative ID can still name the wrong province."""
import unittest

from data_core import COLLECTIONS, ID_FIELDS, graph_integrity_report, resolve_context, validate
from data_core_bridge import DataCoreBridge


def linked_graph(child, *parents):
    graph = {kind: [] for kind in COLLECTIONS}
    graph["administrative"] = [child, *parents]
    graph["destinations"] = [{"destination_id": "dst:qa", "admin_id": child["admin_id"]}]
    for kind in ("knowledge", "experiences", "weather_risk", "market"):
        for row in graph["administrative"]:
            aid = row["admin_id"]
            graph[kind].append({ID_FIELDS[kind]: kind + ":" + aid, "admin_id": aid})
    for kind, rows in graph.items():
        if kind != "lineage":
            for row in rows:
                ref = kind + ":" + row[ID_FIELDS[kind]]
                graph["lineage"].append({"lineage_id": "lin:" + ref, "record_ref": ref})
    return graph


class AdministrativeParentTests(unittest.TestCase):
    def setUp(self):
        self.parents = [{"admin_id": "adm:" + code, "code": code, "admin_level": "province"}
                        for code in ("48", "91")]
        self.child = validate("administrative", {
            "name": "Hội An", "code": "20410", "type": "phường", "slug": "qa-20410",
            "province_code": "48", "parent_admin_id": "adm:48",
            "effective_from": "2025-07-01", "region": "QA",
        })

    def test_swaps_between_existing_provinces_rejected_before_write_and_in_audit(self):
        for code, unit_type, province, wrong in (("20410", "phường", "48", "91"),
                                                  ("30673", "xã", "91", "48")):
            with self.subTest(code=code):
                payload = dict(self.child, code=code, type=unit_type, province_code=province,
                               slug="qa-" + code, parent_admin_id="adm:" + province)
                del payload["admin_id"]
                valid = validate("administrative", payload)
                self.assertTrue(graph_integrity_report(linked_graph(valid, *self.parents))["ok"])
                bad = dict(valid, parent_admin_id="adm:" + wrong)
                report = graph_integrity_report(linked_graph(bad, *self.parents))
                self.assertFalse(report["ok"])
                self.assertEqual(report["broken_references"], 1)
                self.assertEqual(report["issues"][0]["type"], "ADMIN_PARENT_MISMATCH")
                self.assertEqual(report["issues"][0]["id"], valid["admin_id"])
                with self.assertRaisesRegex(ValueError, "parent_admin_id"):
                    validate("administrative", dict(payload, parent_admin_id=bad["parent_admin_id"]))

    def test_parent_code_only_and_legacy_ids(self):
        child = dict(self.child, admin_id="adm:20410", admin_level="special_zone",
                     parent_code="91", province_code=None)
        with self.assertRaisesRegex(ValueError, "parent_admin_id"):
            validate("administrative", child)
        child["parent_code"] = "48"
        self.assertEqual(validate("administrative", child)["admin_id"], "adm:20410")

    def test_bad_edge_cannot_expose_parent_facts_and_is_not_silently_repaired(self):
        child = dict(self.child, parent_admin_id="adm:91")
        graph = linked_graph(child, *self.parents)
        bridge = DataCoreBridge(lambda: None)
        bridge.load_active = lambda: graph
        via_bridge = bridge.enrich_journey({"places": [{"name": "Hội An", "province_code": "48"}]})
        for result in (via_bridge["data_context"], resolve_context(graph, destination_id="dst:qa")):
            self.assertEqual([a["admin_id"] for a in result["administrative"]], [child["admin_id"]])
            self.assertNotIn("parent_admin_id", result["administrative"][0])
            for kind in ("knowledge", "experiences", "weather_risk", "market"):
                self.assertEqual([r["_context_scope"] for r in result[kind]], ["direct_admin"])
            self.assertFalse(any(r["record_ref"].endswith(("adm:48", "adm:91"))
                                 for r in result["lineage"]))
        self.assertEqual(child["parent_admin_id"], "adm:91")
        explicit = resolve_context(graph, admin_ids=[child["admin_id"], "adm:91"])
        self.assertEqual(len(explicit["administrative"]), 2)

    def test_target_code_level_and_missing_parent(self):
        for parent in (dict(self.parents[0], code="91"), dict(self.parents[0], admin_level="commune"),
                       {"admin_id": "noncanonical", "admin_level": "province", "code": "91"}):
            with self.subTest(parent=parent):
                graph = linked_graph(dict(self.child, parent_admin_id=parent["admin_id"]), parent)
                self.assertEqual(graph_integrity_report(graph)["broken_references"], 1)
        graph = linked_graph(self.child)
        issues = graph_integrity_report(graph)["issues"]
        self.assertEqual([i["type"] for i in issues], ["BROKEN_REFERENCE"])

    def test_historical_district_is_not_the_province(self):
        district = {"admin_id": "adm:district:001:qa", "code": "001", "admin_level": "district",
                    "province_code": "48"}
        child = validate("administrative", dict(self.child, parent_admin_id=district["admin_id"],
                         parent_code="001", effective_from="1990-01-01"))
        graph = linked_graph(child, district)
        self.assertTrue(graph_integrity_report(graph)["ok"])
        result = resolve_context(graph, admin_id=child["admin_id"])
        self.assertEqual([r["admin_id"] for r in result["administrative"]],
                         [district["admin_id"], child["admin_id"]])
        district["province_code"] = "91"
        self.assertEqual(graph_integrity_report(graph)["broken_references"], 1)

    def test_sibling_and_self_are_not_parents(self):
        for target in ("adm:30673", self.child["admin_id"]):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "parent_admin_id"):
                validate("administrative", dict(self.child, parent_admin_id=target))

    def test_missing_target_cannot_supply_orphaned_parent_facts(self):
        graph = linked_graph(self.child, self.parents[0])
        graph["administrative"].pop()
        context = resolve_context(graph, admin_id=self.child["admin_id"])
        self.assertEqual([r["_context_scope"] for r in context["knowledge"]], ["direct_admin"])
