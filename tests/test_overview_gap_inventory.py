"""Private dry-run grouping using native recognition, coverage and evidence."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from qa.adaptive_training import Manifest
from qa.overview_gap_inventory import inventory, save_private

SHA = "a" * 40


def claim(eid="dst:hue", name="Huế", topic="overview", domain="DESTINATION"):
    url = "https://whc.unesco.org/en/list/678/" + topic.replace(":", "-")
    return {"entity_id": eid, "entity": name, "topic_id": topic, "domain": domain,
            "question": ("Giới thiệu về " if topic == "overview" else "Lịch sử của ") + name,
            "knowledge_id": eid + ":" + topic, "revision": 1, "value": "PRIVATE_FINGERPRINT " + topic,
            "status": "VERIFIED", "publication_status": "APPROVED_FOR_PUBLICATION",
            "publication_authorized": True, "sources": [url], "provenance": [
                {"entity_id": eid, "topic_id": topic, "revision": 1, "url": url,
                 "source": "UNESCO", "locator": "Test", "status": "VERIFIED"}]}


class OverviewGapInventoryTests(TestCase):
    def test_exact_entity_separate_scopes_and_priority(self):
        intro = claim()
        history = claim(topic="topic:09", domain="HISTORY")
        admin = claim("adm:46", "Thành phố Huế")
        result = inventory([admin, intro, history], SHA)
        self.assertEqual(result, inventory([history, intro, admin], SHA))
        destination, province = result["entities"]
        self.assertEqual([destination["entity_id"], province["entity_id"]], ["dst:hue", "adm:46"])
        self.assertEqual([len(e["requests"]) for e in result["entities"]], [4, 5])
        self.assertEqual(result["summary"]["unresolved_slots"], 9)
        self.assertNotIn("PRIVATE_FINGERPRINT", str(result))
        self.assertNotIn(intro["question"], str(result))
        self.assertIn(history["sources"][0], str(destination))
        self.assertNotIn(history["sources"][0], str(province))
        self.assertFalse(result["publication_authorized"])
        for entity in result["entities"]:
            for request in entity["requests"]:
                self.assertEqual(request["required_claim_scopes"],
                                 [{"entity_id": entity["entity_id"], "topic_id": request["topic_id"]}])
                self.assertTrue(request["review_only"])
                for flag in ["execution_authorized", "publication_authorized", "source_read_authorized"]:
                    self.assertFalse(request[flag])

    def test_exclude_held_out_before_selection_reject_held_and_marked_data(self):
        exact = claim()
        other = next(f"qa:held:{i}" for i in range(80)
                     if Manifest.split(f"qa:held:{i}") == "acceptance")
        # Same question as development. Neither the output nor the ranking may change.
        held_out = claim(other)
        baseline = inventory([exact], SHA)
        self.assertEqual(inventory([exact, held_out], SHA), baseline)
        for delta in [{"publication_authorized": False}, {"status": "REVOKED"}, {"synthetic": True},
                      {"reference_only": True}, {"rights_status": "BLOCKED"}]:
            with self.assertRaises(ValueError):
                inventory([{**exact, **delta}], SHA)
        with self.assertRaises(ValueError):
            inventory([exact, {**exact, "revision": 2, "status": "REVOKED"}], SHA)

    def test_conflict_separate_from_missing(self):
        first = claim(topic="topic:09", domain="HISTORY")
        second = {**first, "knowledge_id": "qa:second", "question": "Sự ra đời của Huế?",
                  "value": "An incompatible statement."}
        result = inventory([first, second, claim()], SHA)
        requests = result["entities"][0]["requests"]
        conflict, = [r for r in requests if r["topic_id"] == "topic:09"]
        self.assertEqual(conflict["action"], "REVIEW_CONFLICT")
        self.assertTrue(conflict["review_only"])
        self.assertFalse(conflict["execution_authorized"])

    def test_private_export_never_overwrites_or_writes_inside_project(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "private.json"
            result = inventory([claim()], SHA)
            save_private(result, path)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), result)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                save_private(result, path)
            with self.assertRaises(ValueError):
                save_private(result, Path(__file__).with_name("private.json"))

    def test_current_tourism_fact_counts_even_when_not_an_evaluation_question(self):
        tourism = claim(topic="topic:36", domain="TOURISM")
        tourism["question"] = "Điểm đến nào ở Huế?"
        entity, = inventory([claim(), tourism], SHA)["entities"]
        self.assertIn("topic:36", entity["available_topics"])
        self.assertNotIn("topic:36", [r["topic_id"] for r in entity["requests"]])
        self.assertEqual(len(entity["requests"]), 4)

    def test_source_urls_with_secret_query_values_are_omitted(self):
        intro = claim()
        intro["sources"][0] += "?access_token=PRIVATE_VALUE"
        intro["provenance"][0]["url"] = intro["sources"][0]
        result = inventory([intro], SHA)
        self.assertNotIn("PRIVATE_VALUE", str(result))

    def test_existing_unusable_claim_goes_to_scope_review_before_new_research(self):
        narrow = claim(topic="topic:27", domain="DESTINATION")
        other = claim("adm:46", "Thành phố Huế", topic="topic:27", domain="ARCHITECTURE")
        result = inventory([claim(), narrow, other], SHA)
        req, = [q for q in result["entities"][0]["requests"] if q["topic_id"] == "topic:27"]
        self.assertEqual(req["state"], "MISSING")
        self.assertEqual(req["action"], "REVIEW_SCOPE")
        self.assertEqual(req["existing_scope"], {"records": 1, "missing_slots": 1, "domain_mismatch": 1})
        self.assertNotIn("PRIVATE_FINGERPRINT", str(req))
        self.assertFalse(req["execution_authorized"])
        self.assertFalse(req["publication_authorized"])
        self.assertTrue(req["review_only"])
        self.assertNotIn(narrow["question"], str(req))
        requests = result["entities"][0]["requests"]
        self.assertEqual(sum(q["action"] == "RESEARCH_MISSING" for q in requests), 4)

    def test_review_summary_does_not_override_a_conflict_or_disclose_claims(self):
        a = claim(topic="topic:18", domain="CULTURE")
        b = {**a, "value":"Private alternative", "knowledge_id":"qa:private", "question":"Private query"}
        res = inventory([a, b, claim()], SHA)
        cell, = [q for q in res["entities"][0]["requests"] if q["topic_id"] == "topic:18"]
        self.assertEqual(cell["action"], "REVIEW_CONFLICT")
        self.assertEqual(cell["existing_scope"], {"records": 2, "missing_slots": 2, "domain_mismatch": 0})
        self.assertNotIn("Private", str(res))
        self.assertNotIn("qa:private", str(res))

    def test_site_document_tracking_and_fragment_do_not_expand_city_scope(self):
        base = "https://csdl.vietnamtourism.gov.vn"
        for url in (base + "/dest/?item=16#map",
                    base + ":443/dest/?item=16",
                    base + "/dest/?utm_campaign=visit&item=16&utm_source=demo"):
            with self.subTest(url=url):
                row = claim("dst:da-nang", "Đà Nẵng")
                row["sources"] = [url]
                row["provenance"][0]["url"] = url
                entity, = inventory([row, claim("dst:da-nang", "Đà Nẵng", "topic:09", "HISTORY")], SHA)["entities"]
                req, = [q for q in entity["requests"] if q["topic_id"] == "overview"]
                self.assertEqual(req["action"], "REVIEW_SCOPE")
                self.assertNotIn("overview", entity["available_topics"])
                self.assertEqual(row["sources"], [url])

    def test_city_record_is_not_blocked_by_unrelated_item_selector(self):
        row = claim("dst:da-nang", "Đà Nẵng")
        url = "https://csdl.vietnamtourism.gov.vn/dest/?item=160&utm_medium=demo"
        row["sources"] = [url]
        row["provenance"][0]["url"] = url
        entity, = inventory([row, claim("dst:da-nang", "Đà Nẵng", "topic:09", "HISTORY")], SHA)["entities"]
        self.assertIn("overview", entity["available_topics"])
