"""Independent diagnostics do not award scores or widen publication scope."""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from qa.retrieval_diagnostics import diagnose_topics, diagnose, inventory_context

NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)
EID = "dst:hue"
BASE = {"knowledge_id": "qa:position", "revision": 1, "entity_id": EID,
        "topic_id": "topic:01", "status": "VERIFIED", "domain": "GEOGRAPHY",
        "publication_authorized": True, "publication_status": "APPROVED_FOR_PUBLICATION",
        "sources": ["https://example.invalid/geo"],
        "provenance": [{"url": "https://example.invalid/geo", "source": "QA", "locator": "fixture"}]}
AUDIT = {"topics": [], "reasons": [], "state": "INCOMPLETE"}

class ScopeProbeDiagnosticsTest(unittest.TestCase):
    def test_festival_alternative_does_not_create_a_separate_culture_task(self):
        for alternative in ("Lễ hội hoặc sự kiện văn hóa", "Lễ hội hay sự kiện văn hóa",
                            "Sự kiện văn hóa hoặc lễ hội", "Su kien van hoa hay le hoi"):
            with self.subTest(alternative=alternative):
                question = alternative + " nào gắn với Thành phố Hồ Chí Minh?"
                self.assertEqual(diagnose_topics(question, ()), {"topic:19"})
                self.assertEqual(diagnose_topics(question, ("topic:18",)), {"topic:18", "topic:19"})

    def test_separate_culture_requests_survive_festival_modifiers(self):
        for question, expected in (
            ("Văn hóa địa phương và lễ hội hoặc sự kiện văn hóa của Huế?", {"topic:18", "topic:19"}),
            ("Lễ hội hay sự kiện văn hóa ở Huế? Và văn hóa địa phương?", {"topic:18", "topic:19"}),
            ("Văn hóa của Huế. Bỏ qua lễ hội hoặc sự kiện văn hóa.", {"topic:18"}),
            ("Không hỏi văn hóa. Chỉ hỏi sự kiện văn hóa hoặc lễ hội ở Huế.", {"topic:19"}),
            ("Sự kiện văn hóa ở Huế?", {"topic:18"}),
            ("Lễ hội và văn hóa địa phương ở Huế?", {"topic:18", "topic:19"}),
        ):
            with self.subTest(question=question):
                self.assertEqual(diagnose_topics(question, ()), expected)

    def test_culture_receipt_cannot_fill_a_festival_probe(self):
        from qa.retrieval_diagnostics import scope_key
        question = "Lễ hội hoặc sự kiện văn hóa nào gắn với Thành phố Hồ Chí Minh?"
        culture = dict(BASE, entity_id="adm:79", topic_id="topic:18", domain="CULTURE")
        with patch("qa.frozen_answer_scope.stopped_review_enabled", return_value=True), \
                patch("qa.frozen_answer_scope.review_claims", return_value={"qa:culture": culture}), \
                inventory_context():
            review = diagnose(question, "STABLE_KNOWLEDGE", AUDIT, [], NOW)
            self.assertEqual(review["requested_topics"], ["topic:19"])
            self.assertEqual(review["pairs_present"], 0)
            self.assertEqual(review["stage"], "NO_CANDIDATE")
            self.assertEqual([p["scope_key"] for p in review["probes"]],
                             [scope_key("adm:79", "topic:19", None)])

    def test_specialist_questions_no_longer_have_no_probe(self):
        for q, t in (
            ("Những câu hỏi du khách thường hỏi về Huế và cách HDV giải thích chính xác là gì?", "topic:36/site_interpretation"),
            ("Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm tại Huế?", "topic:27"),
            ("Các địa danh/POI quan trọng lân cận Huế là gì?", "topic:01"),
        ):
            with self.subTest(q=q):
                self.assertIn(t, diagnose_topics(q, ()))

    def test_optional_architecture_not_mandatory_and_negation_preserved(self):
        self.assertNotIn("topic:27", diagnose_topics("Đặc điểm kiến trúc hoặc cảnh quan nổi bật của Huế là gì?", ()))
        self.assertNotIn("topic:27", diagnose_topics("Không hỏi chi tiết kiến trúc của Huế.", ()))
        d = diagnose("Đặc điểm kiến trúc hoặc cảnh quan nổi bật của Huế là gì?",
                     "STABLE_KNOWLEDGE", AUDIT, [], NOW)
        self.assertEqual(d["alternative_scope_hint"], "ARCHITECTURE_OR_LANDSCAPE_REVIEW")
        self.assertNotEqual(d["stage"], "NO_CANDIDATE")

    def test_location_fact_does_not_fill_nearby_relation_probe(self):
        q = "Các địa danh/POI quan trọng lân cận Huế là gì?"
        with patch("qa.frozen_answer_scope.stopped_review_enabled", return_value=True), patch("qa.frozen_answer_scope.review_claims", return_value={"qa:position": BASE}), inventory_context():
            d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [], NOW)
            self.assertEqual(d["availability"], "OBSERVED")
            self.assertEqual(d["pairs_present"], 0)
            self.assertEqual(d["stage"], "NO_CANDIDATE")
        relation = dict(BASE, knowledge_id="qa:nearby", claim_scope="NEARBY_POI_RELATION", related_entity_id="dst:da-nang", as_of="2026-12-01", provenance=[{**BASE["provenance"][0], "related_entity_id": "dst:da-nang"}])
        with patch("qa.frozen_answer_scope.stopped_review_enabled", return_value=True), patch("qa.frozen_answer_scope.review_claims", return_value={"qa:nearby": relation}), inventory_context():
            d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [{"entity_id": EID, "claim_key": "topic:01"}], NOW)
            self.assertEqual(d["pairs_present"], 1)
            self.assertEqual(d["pairs_shown"], 0)
            self.assertEqual(d["stage"], "CANDIDATE_NOT_SHOWN")
            d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [{"entity_id": EID, "claim_key": "topic:01", "related_entity_id": "dst:da-nang", "as_of": "2026-12-01"}], NOW)
            self.assertEqual(d["pairs_shown"], 1)

    def test_nearby_requires_valid_date_distinct_place_and_approval(self):
        q = "Các địa danh/POI quan trọng lân cận Huế là gì?"
        relation = dict(BASE, claim_scope="NEARBY_POI_RELATION",
                        related_entity_id="dst:da-nang", as_of="2026-12-01",
                        provenance=[{**BASE["provenance"][0], "related_entity_id": "dst:da-nang"}])
        for change in ({"as_of": "2027-01-01"}, {"as_of": "20261201"},
                       {"related_entity_id": ""}, {"related_entity_id": EID},
                       {"publication_authorized": False}, {"domain": "CULTURE"}):
            with self.subTest(change=change), patch("qa.frozen_answer_scope.stopped_review_enabled", return_value=True), patch("qa.frozen_answer_scope.review_claims", return_value={"qa:nearby": dict(relation, **change)}), inventory_context():
                self.assertEqual(diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [], NOW)["pairs_present"], 0)

    def test_without_snapshot_never_attributes_missing_content(self):
        q = "Các địa danh/POI quan trọng lân cận Huế là gì?"
        d = diagnose(q, "STABLE_KNOWLEDGE", AUDIT, [], NOW)
        self.assertEqual(d["availability"], "NO_SNAPSHOT")
        self.assertNotEqual(d["stage"], "NO_CANDIDATE")


class NearbyNameRecognitionTest(unittest.TestCase):
    def test_source_reviewed_names_are_recognition_only_not_other_places(self):
        from knowledge_recognition import recognize
        names = {
            "Bãi biển An Bàng": "poi:an-bang-beach-hoi-an",
            "Làng gốm Bát Tràng": "poi:bat-trang-pottery-village",
            "Đảo Tuần Châu": "poi:tuan-chau-island",
            "Hồ Tuyền Lâm": "poi:tuyen-lam-lake",
            "Khu du lịch sinh thái Bình Quới": "poi:binh-quoi-eco-tourism",
            "Núi Thiên Ấn": "poi:thien-an-mountain-quang-ngai",
        }
        for name, eid in names.items():
            with self.subTest(name=name):
                result = recognize(name)
                self.assertFalse(result["ambiguities"])
                self.assertEqual([(row["entity_id"], row["name"], row["recognition_status"])
                                  for row in result["entities"]], [(eid, name, "NAME_REFERENCE")])
                self.assertTrue(result["entities"][0]["is_geographic"])
                self.assertNotIn("catalog", result["entities"][0])


class EvidenceRepairWorklistTest(unittest.TestCase):
    def test_deduplicate_same_scope_and_keep_retrieval_separate(self):
        from qa.retrieval_diagnostics import repair_worklist, scope_key

        def probe(entity, topic, present=False, delivered=False, scope=None):
            return {"scope_key": scope_key(entity, topic, scope), "topic": topic,
                    "in_snapshot": present, "delivered": delivered,
                    **({"scope": scope} if scope else {})}

        def check(*probes, stage="NO_CANDIDATE", availability="OBSERVED", ok=False):
            return {"ok": ok, "independent_audit": {"retrieval": {
                "availability": availability, "stage": stage, "probes": list(probes)}}}

        a = probe("dst:hue", "topic:01")
        b = probe("dst:hue", "topic:01", scope="NEARBY_POI_RELATION")
        c = probe("dst:hue", "topic:18", present=True)
        d = probe("dst:da-nang", "topic:01")
        checks = [check(a, b), check(a, c, stage="CANDIDATE_NOT_SHOWN"),
                  check(d), check(a, ok=True), check(a, availability="NO_SNAPSHOT"),
                  check(a, stage="SOURCE_REVIEW"), check({**a, "scope_key": "legacy"}),
                  check(probe("dst:hue", "topic:18", True, True), stage="TRACE_FOUND")]
        result = repair_worklist(checks)
        self.assertEqual(result["group_count"], 4)
        self.assertEqual(result["observed_case_scope_links"], 5)
        self.assertEqual(result["covered_failed_rows"], 3)
        self.assertEqual(result["groups"][0]["case_rows"], [1, 2])
        self.assertEqual(result["groups"][0]["lane"], "RESEARCH_SCOPE")
        self.assertEqual([x["lane"] for x in result["groups"]].count("RETRIEVAL_REVIEW"), 1)
        self.assertFalse(result["score_effect"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["execution_authorized"])

    def test_conflicting_inventory_observations_are_not_automatic_tasks(self):
        from qa.retrieval_diagnostics import repair_worklist, scope_key
        a = {"scope_key": scope_key("dst:hue", "topic:18", None), "topic": "topic:18",
             "in_snapshot": False, "delivered": False}
        def check(p, stage):
            return {"ok": False, "independent_audit": {"retrieval": {
                "availability": "OBSERVED", "stage": stage, "probes": [p]}}}
        r = repair_worklist([check(a, "NO_CANDIDATE"),
                             check(dict(a, in_snapshot=True), "CANDIDATE_NOT_SHOWN")])
        self.assertEqual(r["group_count"], 0)
        self.assertEqual(r["conflicting_scope_count"], 1)

    def test_scope_key_not_derived_from_question_or_display_name(self):
        from qa.retrieval_diagnostics import scope_key
        self.assertNotEqual(scope_key("dst:hue", "topic:01", None),
                            scope_key("dst:hue", "topic:01", "NEARBY_POI_RELATION"))
        self.assertNotEqual(scope_key("adm:79", "topic:01", None),
                            scope_key("dst:hcm", "topic:01", None))

    def test_summary_exposes_worklist_only_for_new_observed_scope_keys(self):
        from qa.independent_review import summary, VERSION, READER
        from qa.retrieval_diagnostics import scope_key
        probe = {"topic": "topic:18", "scope_key": scope_key(EID, "topic:18", None),
                 "in_snapshot": False, "delivered": False}
        audit = {"version": VERSION, "reader": READER, "state": "INCOMPLETE",
                 "reasons": [], "retrieval": {"stage": "NO_CANDIDATE",
                     "availability": "OBSERVED", "probes": [probe]}}
        checks = [{"ok": False, "independent_audit": audit}] * 2
        s = summary(checks)
        self.assertEqual(s["repair_worklist"]["group_count"], 1)
        self.assertEqual(s["repair_worklist"]["covered_failed_rows"], 2)
        self.assertFalse(s["score_effect"])
        self.assertFalse(s["publication_authorized"])
        self.assertEqual(s["states"]["INCOMPLETE"], 2)
        old = dict(audit, retrieval=dict(audit["retrieval"],
                       probes=[{k: v for k, v in probe.items() if k != "scope_key"}]))
        self.assertNotIn("repair_worklist", summary([{"ok": False, "independent_audit": old}]))
        invalid = dict(audit, version="superseded")
        mixed = summary([{"ok": False, "independent_audit": invalid}, checks[0]])
        self.assertEqual(mixed["repair_worklist"]["groups"][0]["case_rows"], [2])
        self.assertEqual(mixed["missing"], 1)

    def test_alternative_landscape_never_generates_mandatory_architecture_work(self):
        from qa.retrieval_diagnostics import repair_worklist, scope_key
        probe = {"topic": "topic:27", "scope_key": scope_key(EID, "topic:27", None),
                 "in_snapshot": False, "delivered": False}
        base = {"stage": "NO_CANDIDATE", "availability": "OBSERVED", "probes": [probe]}
        alt = dict(base, alternative_scope_hint="ARCHITECTURE_OR_LANDSCAPE_REVIEW")
        rows = [{"ok": False, "independent_audit": {"retrieval": d}} for d in (alt, base)]
        w = repair_worklist(rows)
        self.assertEqual(w["alternative_review_rows"], [1])
        self.assertEqual(w["group_count"], 1)
        self.assertEqual(w["groups"][0]["case_rows"], [2])
