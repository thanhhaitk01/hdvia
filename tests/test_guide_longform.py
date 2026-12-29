"""30/60-minute evidence-only chapter planning; synthetic fixtures."""
import unittest
from copy import deepcopy
from guide_structure import guide_delivery_profile, guide_duration_target, guide_delivery_review, speech_segment_drafts
from guide_longform import CHAPTER_IDS
from test_phase2_narration import answer, claim, subject

class LongformTests(unittest.TestCase):
    def setUp(self):
        self.place=subject("long","Bến Mẫu")
        self.q="Soạn lời thuyết minh sinh động tại điểm {minutes} phút về địa lý, lịch sử, con người, di sản, kiến trúc, văn hóa và ẩm thực Bến Mẫu"
        self.facets=("topic:01","topic:09","topic:17","topic:16","topic:27","topic:18","topic:26")
    def test_default_and_explicit(self):
        self.assertEqual(guide_delivery_profile("Soạn lời thuyết minh Bến Mẫu")["duration_minutes"],30)
        for m in (5,30,60):
            self.assertEqual(guide_delivery_profile(f"Soạn thuyết minh {m} phút")["duration_minutes"],m)
        self.assertEqual(guide_delivery_profile("Soạn thuyết minh 30–60 phút")["duration_state"],"REVIEW_REQUIRED")
        self.assertIsNone(guide_delivery_profile("Soạn lời thuyết minh ngắn gọn")["duration_minutes"])
        for seconds,min_units,max_units in ((1800,4860,5400),(3600,9720,10800)):
            for n,state in ((min_units-1,"BELOW_TARGET"),(min_units,"FIT_ESTIMATE"),(max_units,"FIT_ESTIMATE"),(max_units+1,"OVER_BUDGET")):
                self.assertEqual(guide_duration_target(seconds,n)["state"],state)
    def rows(self,n):
        return [claim(self.place,f"long-{k}-{i}",facet,
            f"Biên bản khảo sát giả lập mang ký hiệu {k}-{i} ghi nhận cấu tạo của mẫu vật riêng biệt trong cuộc khảo sát. Người lập hồ sơ mô tả hình dạng, bố cục và các dấu hiệu phân biệt của mẫu đó trong mục đối chiếu.",
            claim_slot=f"detail_{k}_{i}")
            for k,facet in enumerate(self.facets) for i in range(n)]
    def test_insufficient_no_padding_and_trace_tamper(self):
        result,r=answer(self.q.format(minutes=30),[self.place],self.rows(1),via_conversation=True)
        self.assertEqual(r["fact_count"],7)
        self.assertEqual(r["duration_target"]["state"],"BELOW_TARGET")
        self.assertEqual(sum(c["claim_count"] for c in r["historical_chapters"]["chapters"]),7)
        self.assertEqual([c["role"] for c in r["historical_chapters"]["chapters"]],list(CHAPTER_IDS[:5]))
        self.assertEqual(guide_delivery_review(self.q.format(minutes=30),["script"],result)["gaps"],["DURATION_NOT_CONFIRMED"])
        for change in ("missing","units"):
            altered=deepcopy(result);report=altered["cognition"]["guide_quality"]
            if change=="missing": report.pop("historical_chapters")
            else: report["historical_chapters"]["chapters"][0]["claim_count"]+=1
            self.assertIn("HISTORICAL_CHAPTER_TRACE_MISMATCH",guide_delivery_review(self.q.format(minutes=30),["script"],altered)["gaps"])
    def test_dense_longform_30_and_60(self):
        for m,n in ((30,20),(60,40)):
            with self.subTest(minutes=m):
                q=self.q.format(minutes=m);result,r=answer(q,[self.place],self.rows(n),via_conversation=True)
                self.assertEqual(r["duration_target"]["state"],"FIT_ESTIMATE",r["duration_target"])
                self.assertLessEqual(r["spoken_units"],m*180)
                self.assertEqual(r["spoken_facets"],7)
                self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(q,["script"],result)["gaps"]))
                self.assertEqual(r["speech_preparation"]["state"],"ORDERED_SPEECH_DRAFT_REVIEW_REQUIRED")
    def test_unspecified_scope_not_expanded_when_explicit_topics(self):
        from knowledge_cognition import plan_query
        rec={"purpose":"GUIDE_SCRIPT","entities":[self.place],"mention_spans":[],"ambiguities":[],"unresolved_specific":[]}
        self.assertEqual(plan_query("Soạn lời thuyết minh 30 phút về lịch sử Bến Mẫu",rec,"GUIDE_SCRIPT")["topics"],["topic:09"])
        broad=plan_query("Soạn lời thuyết minh tại điểm 30 phút về Bến Mẫu",rec,"GUIDE_SCRIPT")
        self.assertIn("topic:31/migration",broad["topics"])
        self.assertIn("topic:25",broad["topics"])
        default=plan_query("Soạn lời thuyết minh tại điểm về Bến Mẫu",rec,"GUIDE_SCRIPT")
        self.assertEqual(default["duration_minutes"],30)
        self.assertEqual(default["guide_style"],"VIVID")
        self.assertEqual(default["topics"],broad["topics"])
    def test_long_speech_segment_order(self):
        parts=[f"Đoạn thứ {i} có văn bản nguồn riêng." for i in range(500)]
        r=speech_segment_drafts(parts)
        self.assertEqual(r["source_hash_policy"],"ORDERED_PARAGRAPHS_JSON_V1")
        import xml.etree.ElementTree as ET
        out=[p.text for c in r["segments"] for p in ET.fromstring(c["ssml"])]
        self.assertEqual(out,parts)
        self.assertFalse(r["audio_generated"])
