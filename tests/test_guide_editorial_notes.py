"""No historical fixtures, live network, or current private contents."""
from copy import deepcopy
import os
from unittest import TestCase
from unittest.mock import patch

import guide_editorial_notes as notes
from guide_structure import guide_duration_target, speech_segment_drafts


def _row(n, key, eid, topic):
    url = f"https://example.org/test/{n}"
    return {"knowledge_id": f"qa:reading:{n}", "revision": 1, "entity_id": eid, "topic_id": topic,
            "sources": [url], "domain": "HISTORY", "entity": "Nơi thử",
            "value": "Bản ghi giả lập trong phép thử.",
            "status": "VERIFIED", "publication_status": "APPROVED_FOR_PUBLICATION",
            "publication_authorized": True, "provenance": [{"url": url, "entity_id": eid,
                "source": "Test", "locator": "Fixture", "revision": 1, "topic_id": topic, "status": "VERIFIED"}]}


class ReadingTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0", "HDVIA_ANSWER_RECOVERY": "1"}))
        self.shared = self.enterContext(patch("knowledge_layer.shared_knowledge_authority", return_value=True))
        self.confirm = self.enterContext(patch("knowledge_sync_engine.confirm_cognition_selection", return_value=True))
        self.index, self.anchors, bindings = {}, {}, []
        for n, (key, eid, topic, _) in enumerate(notes._BINDINGS):
            row = _row(n, key, eid, topic)
            self.index[eid, topic] = [row]
            fingerprint = notes._fingerprint(row)
            bindings.append((key, eid, topic, fingerprint))
            self.anchors[key] = dict(knowledge_id=row["knowledge_id"], entity_id=eid, revision=1,
                                     topic=topic, url=row["sources"][0], record_sha256=fingerprint)
        self.assertIsNone(notes._active_bindings(self.index, []))
        self.enterContext(patch.object(notes, "_BINDINGS", bindings))
        self.enterContext(patch.object(notes, "_ANCHOR_SET", notes._fingerprint(self.anchors)))
        self.plan = dict(jobs=[{"entity": {"entity_id": notes._CITY}, "long_topic": True}],
                         action="GUIDE_SCRIPT", scope_mode="SHARED", duration_minutes=30, guide_format="SPOKEN",
                         guide_audience="GENERAL", guide_mode="GENERAL", guide_style="VIVID")
        self.evidence = [dict(entity_id=notes._CITY, claim_key="topic:12", status="VERIFIED",
                              claim_ids=["qa:reading:1"], source_urls=["https://example.org/test/1"],
                              claim_revisions=[{"knowledge_id": "qa:reading:1", "revision": 1}])]

    def test_only_live_exact_revisions_and_unqualified_vietnamese_speech(self):
        self.assertEqual(notes.reading_scope(self.plan, self.index, self.evidence), self.anchors)
        for k in self.index:
            for change in (dict(revision=2), dict(publication_authorized=False), dict(status="REVOKED"),
                           dict(value="Changed"), dict(provenance=[]), dict(answer_scope="REVIEWED_QUESTION_ONLY")):
                changed = deepcopy(self.index)
                changed[k][0].update(change)
                self.assertIsNone(notes.reading_scope(self.plan, changed, self.evidence))
            for count in (0, 2):
                self.assertIsNone(notes.reading_scope(self.plan, {**self.index, k: self.index[k]*count}, self.evidence))
        for change in (dict(duration_minutes=5), dict(guide_format="ARTICLE"), dict(action="LOOKUP"),
                       dict(guide_delivery_request={"output_languages": ["en"]}),
                       dict(jobs=[{"entity": {"entity_id": "dst:other"}, "long_topic": True}]),
                       dict(guide_audience="FAMILY"), dict(guide_mode="ON_ROUTE"), dict(year="1700")):
            self.assertIsNone(notes.reading_scope({**self.plan, **change}, self.index, self.evidence))
        self.assertIsNone(notes.reading_scope(self.plan, self.index, []))
        self.confirm.return_value = False
        self.assertIsNone(notes.reading_scope(self.plan, self.index, self.evidence))
        self.confirm.return_value = True
        self.shared.return_value = False
        self.assertIsNone(notes.reading_scope(self.plan, self.index, self.evidence))

    def test_intro_is_not_a_ticket_or_single_event_request(self):
        self.assertTrue(notes.long_topic("Thuyết minh lịch sử zzsubjectboundaryzz 30 phút"))
        for q in ("Thuyết minh giá vé zzsubjectboundaryzz", "Thuyết minh về zzsubjectboundaryzz năm 1719",
                  "Thuyết minh 30 phút về ẩm thực zzsubjectboundaryzz", "Lịch sử zzsubjectboundaryzz",
                  "Thuyết minh 30 phút về zzsubjectboundaryzz và zzsubjectboundaryzz"):
            self.assertFalse(notes.long_topic(q))

    def test_both_editions_fit_distinct_ordered_paragraphs_without_extra_ledger_claims(self):
        for minutes in (30, 60):
            for between in (False, True):
                traces = [{"claim_ids": [r["knowledge_id"]], "answer_line_index": 4 + 2*i}
                          for i, r in enumerate(self.anchors.values())]
                report = dict(rendered_claims=traces, audience="GENERAL", format="SPOKEN",
                              duration_target={"target_seconds": 60*minutes})
                original = ["Mở", "Đoạn một", "Đoạn hai", "Đoạn ba", "Kết"]
                spoken = notes.weave(self.anchors, report, original, 180*minutes, between)
                self.assertEqual(len(traces), 3)
                self.assertEqual(len(spoken), len(set(spoken)))
                speech = speech_segment_drafts(spoken)
                self.assertFalse(speech["audio_generated"])
                target = guide_duration_target(60*minutes, len(" ".join(spoken).split()))
                self.assertEqual(target["state"], "FIT_ESTIMATE")
                lines = ["Bản nháp thuyết minh · Ví dụ", ""] + [t for p in spoken for t in (p, "")]
                self.assertTrue(notes.reading_matches(lines, report))
                r = report["editorial_reading"]
                for segment in r["segments"]:
                    self.assertTrue(set(segment["readings"]) <= set(r["references"]) | set(self.anchors))
                altered = deepcopy(report)
                altered["editorial_reading"]["anchors"]["world"]["url"] = "https://example.org/changed"
                self.assertFalse(notes.reading_matches(lines, altered))
                lines[r["segments"][10]["answer_line_index"]] += " Changed"
                self.assertFalse(notes.reading_matches(lines, report))
