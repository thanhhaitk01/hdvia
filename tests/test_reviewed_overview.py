"""Optional context may improve a partial overview, never certify it."""
import os
from unittest import TestCase
from unittest.mock import patch

from knowledge_cognition import BY_ID, _synthesize_facets
from reviewed_overview import enrich_overview

ENTITY = {"name": "Huế", "entity_id": "dst:hue", "is_geographic": True}
TOPICS = ["overview", "topic:09", "topic:18", "topic:27", "topic:26", "topic:36"]
PLAN = {"rich_overview": True, "answer_depth": "BALANCED", "action": "LOOKUP",
        "scope_mode": "SHARED", "duration_minutes": None, "topics": TOPICS,
        "jobs": [{"entity": ENTITY, "facet": topic, "strict": False, "label": BY_ID[topic][1]}
                 for topic in TOPICS]}


def fixture(topic, value, domain="HERITAGE"):
    url = "https://whc.unesco.org/en/list/678"
    return dict(knowledge_id="qa:" + topic, revision=2, entity="Huế", entity_id="dst:hue",
                topic_id=topic, domain=domain, value=value, status="VERIFIED",
                publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                sources=[url], provenance=[dict(url=url, source="UNESCO", status="VERIFIED",
                    locator="QA fixture", revision=2, topic_id=topic, entity_id="dst:hue",
                    accessed_at="2026-12-22")])


class ReviewedOverviewTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0",
                                                  "HDVIA_TASK_CHECKPOINT_BACKEND": "file"}))
        self.intro = fixture("overview", "Đoạn mở đầu đã duyệt.", "DESTINATION")
        self.extra = fixture("topic:16", "Một câu chuyện về di tích.")
        self.index = {("dst:hue", "overview"): [self.intro], ("dst:hue", "topic:16"): [self.extra]}
        self.base = _synthesize_facets(PLAN, self.index, allow_catalog=False)
        self.assertEqual(self.base["data_status"], "PARTIAL")

    def enrich(self, plan=PLAN):
        return enrich_overview(plan, self.base, self.index, _synthesize_facets, BY_ID)

    def test_exact_entity_extra_keeps_scope_gaps_and_grade(self):
        got = self.enrich()
        self.assertIn(self.extra["value"], got["answer"])
        self.assertIn(self.base["answer"].splitlines()[-1], got["answer"])
        self.assertEqual(got["data_status"], "PARTIAL")
        self.assertEqual(got["knowledge_evidence"][-1]["claim_revisions"],
                         [{"knowledge_id": "qa:topic:16", "revision": 2}])
        for field in ("coverage", "topics", "complete", "total", "fulfilled"):
            self.assertEqual(got["cognition"][field], self.base["cognition"][field])
        self.assertEqual(len(self.base["knowledge_evidence"]), 1)

    def test_rejects_conflict_scope_mismatch_withdrawal_and_repetition(self):
        for bad in [{"entity_id": "adm:46"}, {"entity": "Khác"}, {"publication_authorized": False},
                    {"status": "REVOKED"}, {"related_entity_id": "dst:other"},
                    {"value": self.intro["value"]}, {"provenance": []}]:
            self.index["dst:hue", "topic:16"] = [{**self.extra, **bad}]
            self.assertIs(self.enrich(), self.base)
        self.index["dst:hue", "topic:16"] = [self.extra, {**self.extra, "value": "Xung đột."}]
        self.assertIs(self.enrich(), self.base)

    def test_stop_rejection_and_non_overview_scopes_do_not_change_answer(self):
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1"}):
            self.assertIs(self.enrich(), self.base)
        with patch("knowledge_sync_engine.confirm_cognition_selection", return_value=False):
            self.assertIs(self.enrich(), self.base)
        for delta in [{"action": "GUIDE_SCRIPT"}, {"year": 1993}, {"excluded_topics": ["topic:16"]},
                      {"rich_overview": False}, {"time_unresolved": True}]:
            self.assertIs(self.enrich({**PLAN, **delta}), self.base)

    def test_native_synthesis_is_bounded_and_requires_shared_authority(self):
        from knowledge_cognition import synthesize
        self.index["dst:hue", "topic:01"] = [fixture("topic:01", "Vị trí.", "GEOGRAPHY")]
        self.index["dst:hue", "topic:12"] = [fixture("topic:12", "Một mốc.", "HISTORY")]
        with patch("knowledge_cognition._typed_index", return_value=(None, self.index)), \
                patch("knowledge_cognition.shared_knowledge_authority", return_value=True) as shared:
            got = synthesize(PLAN)
            self.assertEqual(got["cognition"]["additional_context_topics"], ["topic:01", "topic:16"])
            self.assertEqual(got["data_status"], "PARTIAL")
            with patch.dict(os.environ, {"HDVIA_ANSWER_RECOVERY": "0"}):
                self.assertEqual(synthesize(PLAN), self.base)
            shared.return_value = False
            self.assertEqual(synthesize(PLAN), self.base)

    def test_missing_or_unstable_rows_preserve_base(self):
        citation = self.extra["provenance"][0]
        for invalid in [None, {}, {**self.extra, "revision": True}, {**self.extra, "synthetic": True},
                        {**self.extra, "provenance": [{**citation, "reference_only": True}]},
                        {**self.extra, "provenance": [{**citation, "revision": 1}]},
                        {**self.extra, "valid_to": "2021-01-01"},
                        {**self.extra, "valid_from": "2999-01-01"},
                        {**self.extra, "rights_status": "REVIEW_REQUIRED"},
                        {k: v for k, v in self.extra.items() if k != "knowledge_id"}]:
            self.index["dst:hue", "topic:16"] = [invalid]
            self.assertIs(self.enrich(), self.base)

    def test_full_native_answer_retains_source_urls_and_partial_scope(self):
        from qa.adaptive_training import Manifest, isolated_engine
        from provider_budget import provider_budget
        url = "https://whc.unesco.org/en/list/678/documents/"
        intro = {**self.intro, "question": "Giới thiệu về Huế"}
        extra = {**self.extra, "question": "Huế có di tích nào?", "sources": [url],
                 "provenance": [{**self.extra["provenance"][0], "url": url}]}
        with isolated_engine(Manifest([intro, extra], "a"*40)) as engine, provider_budget(.05):
            with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0"}):
                enriched = engine.answer(intro["question"], allow_inline_research=False)
            standard = engine.answer(intro["question"], allow_inline_research=False)
        self.assertEqual(enriched["data_status"], "PARTIAL")
        self.assertEqual(enriched["cognition"]["coverage"], standard["cognition"]["coverage"])
        self.assertIn(extra["value"], enriched["answer"])
        self.assertNotIn(extra["value"], standard["answer"])
        self.assertEqual(enriched["sources"], ["HDVIA Verified Knowledge Warehouse"])
        self.assertEqual([e["source_urls"] for e in enriched["knowledge_evidence"]],
                         [intro["sources"], extra["sources"]])

    def property_rows(self):
        name, eid = "Phố cổ Hội An", "rec:a88e364283ff0feb5bd6"
        url = "https://whc.unesco.org/en/list/948"
        intro = {**self.intro, "question": "Giới thiệu về Phố cổ Hội An"}
        extra = fixture("topic:16/inscription",
                        "Phố cổ Hội An được UNESCO ghi danh Di sản thế giới năm 1999.",
                        "HERITAGE_INSCRIPTION")
        extra.update(question="Phố cổ Hội An được UNESCO ghi danh năm nào?",
                     knowledge_id="whc:unesco-948:inscription", heritage_subject=name)
        for row in (intro, extra):
            row.update(entity=name, entity_id=eid, sources=[url])
            row["provenance"][0].update(entity_id=eid, url=url)
        return intro, extra

    def test_inscription_keeps_both_spellings_partial_with_exact_public_evidence(self):
        from qa.adaptive_training import Manifest, isolated_engine
        from provider_budget import provider_budget
        intro, extra = self.property_rows()
        with isolated_engine(Manifest([intro, extra], "7"*40)) as engine:
            for query in (intro["question"], "Gioi thieu ve Pho co Hoi An"):
                with self.subTest(query=query), provider_budget(.05):
                    standard = engine.answer(query, allow_inline_research=False)
                    with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0"}):
                        got = engine.answer(query, allow_inline_research=False)
                    self.assertNotIn(extra["value"], standard["answer"])
                    self.assertIn(extra["value"], got["answer"])
                    self.assertEqual(got["data_status"], "PARTIAL")
                    self.assertEqual(got["answer"].splitlines()[-1], standard["answer"].splitlines()[-1])
                    for key in ("topics", "coverage", "complete", "total", "fulfilled"):
                        self.assertEqual(got["cognition"][key], standard["cognition"][key])
                    added = got["knowledge_evidence"][-1]
                    self.assertEqual(added["claim_slot"], "inscription")
                    self.assertEqual(added["source_urls"], extra["sources"])
                    self.assertEqual(added["claim_revisions"],
                                     [{"knowledge_id": extra["knowledge_id"], "revision": 2}])

    def test_inscription_rejects_conflict_negative_wrong_source_and_stale_revision(self):
        intro, extra = self.property_rows()
        eid = intro["entity_id"]
        entity = {**ENTITY, "name": intro["entity"], "entity_id": eid}
        plan = {**PLAN, "jobs": [{**job, "entity": entity} for job in PLAN["jobs"]]}
        self.index = {(eid, "overview"): [intro], (eid, extra["topic_id"]): [extra]}
        self.base = _synthesize_facets(plan, self.index, allow_catalog=False)
        self.assertIn(extra["value"], self.enrich(plan)["answer"])
        with patch("knowledge_sync_engine.confirm_cognition_selection", return_value=False):
            self.assertIs(self.enrich(plan), self.base)
        bad_url = "https://whc.unesco.org/en/list/678"
        for bad in ({"knowledge_id": "whc:unesco-678:inscription"}, {"status": "REVOKED"},
                    {"sources": [bad_url], "provenance": [{**extra["provenance"][0], "url": bad_url}]},
                    {"value": extra["value"].replace("được", "chưa được")},
                    {"value": extra["value"].replace("Phố cổ Hội An", "Huế")},
                    {"revision": 3}):
            self.index[eid, extra["topic_id"]] = [{**extra, **bad}]
            self.assertIs(self.enrich(plan), self.base)
        self.index[eid, extra["topic_id"]] = [extra, {**extra, "value": "Xung đột."}]
        self.assertIs(self.enrich(plan), self.base)

    def test_optional_inscription_does_not_override_existing_context(self):
        intro, extra = self.property_rows()
        eid = intro["entity_id"]
        entity = {**ENTITY, "name": intro["entity"], "entity_id": eid}
        plan = {**PLAN, "jobs": [{**job, "entity": entity} for job in PLAN["jobs"]]}
        heritage = {**intro, "knowledge_id": "qa:site", "topic_id": "topic:16", "domain": "HERITAGE",
                    "provenance": [{**intro["provenance"][0], "topic_id": "topic:16"}],
                    "value": "Bối cảnh về di tích."}
        self.index = {(eid, "overview"): [intro], (eid, "topic:16"): [heritage]}
        self.base = _synthesize_facets(plan, self.index, allow_catalog=False)
        standard = self.enrich(plan)
        self.assertIn(heritage["value"], standard["answer"])
        for invalid in (None, {**extra, "revision": True}):
            self.index[eid, extra["topic_id"]] = [invalid]
            self.assertEqual(self.enrich(plan), standard)
        self.index[eid, extra["topic_id"]] = [extra]
        heritage["value"] = "UNESCO đã ghi danh Phố cổ Hội An năm 1999."
        got = self.enrich(plan)
        self.assertIn(heritage["value"], got["answer"])
        self.assertNotIn(extra["value"], got["answer"])

    def test_city_overview_never_inherits_a_monument_inscription(self):
        row = fixture("topic:16/inscription",
                      "Quần thể di tích Cố đô Huế được UNESCO ghi danh Di sản thế giới năm 1993.",
                      "HERITAGE_INSCRIPTION")
        row.update(knowledge_id="whc:unesco-678:inscription", heritage_subject="Quần thể di tích Cố đô Huế")
        del self.index["dst:hue", "topic:16"]
        self.index["dst:hue", row["topic_id"]] = [row]
        self.assertIs(self.enrich(), self.base)
