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
