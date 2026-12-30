"""Practice coverage must not close a gap before answer synthesis can use it."""
import unittest
from unittest.mock import patch
from guide_cycle import admin_report, answer_coverage, coverage, review_gaps

TARGET = ("Thành phố Đà Nẵng","adm:48")


def fixture(url="https://example.invalid/overview", **fields):
    return {"entity_id":"adm:48", "entity":TARGET[0], "domain":"DESTINATION",
            "topic_id":"overview", "knowledge_id":"qa:overview", "status":"VERIFIED",
            "value":"Dữ kiện tổng quan giả lập.", "revision":1, "sources":[url],
            "provenance":[{"source":"QA", "url":url, "locator":"1"}], **fields}


class GuideCycleEvidenceTests(unittest.TestCase):
    def test_site_does_not_fulfil_city_overview(self):
        site=fixture("https://csdl.vietnamtourism.gov.vn/dest/?item=16")
        with patch("guide_cycle.places",return_value=[TARGET]):
            report=answer_coverage([site])
            self.assertEqual(report["missing"],5)
            self.assertIn((TARGET[0],"overview"),report["next"])
            self.assertEqual(answer_coverage([site,fixture(knowledge_id="qa:city")])["missing"],4)
        first=next(review_gaps([site],[TARGET]))
        self.assertEqual((first["entity_id"],first["topic_id"],first["reason"]),
                         ("adm:48","overview","NO_ELIGIBLE_EVIDENCE"))

    def test_wrong_domain_duplicate_revision_and_conflict_keep_gap(self):
        for rows, topic, reason in (
            ([fixture(topic_id="topic:27")],"topic:27","NO_ELIGIBLE_EVIDENCE"),
            ([fixture(status="REVOKED")],"overview","NO_ELIGIBLE_EVIDENCE"),
            ([fixture(),fixture(revision=2)],"overview","UNCONFIRMED_REVISION"),
            ([fixture(),fixture(knowledge_id="qa:b",value="Mô tả khác.")],"overview","CONFLICT_OR_INCOMPLETE"),
        ):
            with self.subTest(reason=reason):
                gaps={g["topic_id"]:g["reason"] for g in review_gaps(rows,[TARGET])}
                self.assertEqual(gaps[topic],reason)

    def test_city_and_destination_remain_independent(self):
        gaps=list(review_gaps([fixture()], [TARGET,("Đà Nẵng","dst:da-nang")]))
        self.assertEqual([g["entity_id"] for g in gaps if g["topic_id"]=="overview"],["dst:da-nang"])
        self.assertTrue(all(set(g)=={"entity_id","topic_id","reason","name"} for g in gaps))

    def test_administrator_checks_evidence_even_when_inventory_key_exists(self):
        key = dict(entity_id=TARGET[1],topic_id="overview")
        with patch("guide_cycle.places", return_value=[TARGET]), patch("guide_cycle.active",return_value={}), \
             patch("knowledge_layer.knowledge_read_scope"), patch("knowledge_layer.load_typed_claims") as load:
            load.return_value = [key, key]
            self.assertEqual(coverage(load.return_value)["missing"], 4)
            self.assertEqual(admin_report()["missing"], 5)
            load.return_value = [fixture()]
            self.assertEqual(admin_report()["missing"], 4)
