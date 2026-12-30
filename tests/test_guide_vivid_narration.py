"""Evidence-preserving editorial voice and mixed narration drafts."""
import unittest
from copy import deepcopy
from hashlib import sha256

from guide_structure import guide_delivery_review, guide_request_profile
from knowledge_cognition import build_guide_narrative
from test_phase2_narration import answer, claim, subject


class VividNarrationTests(unittest.TestCase):
    def setUp(self):
        self.place = subject("vivid", "Bến Mẫu")
        self.history = claim(self.place, "history", "topic:09",
            "Nhật ký bến ghi rằng người coi bến không buộc thuyền vào năm 1902.",
            event_year=1902)
        self.lore = claim(self.place, "lore", "topic:24",
            "Tương truyền có thuyền giấy vượt qua màn sương.")
        self.unreviewed = claim(self.place, "candidate", "topic:24",
            "Chuyện chưa duyệt.", status="CANDIDATE", publication_status="REVIEW_REQUIRED")

    def test_explicit_vivid_and_style_ambiguity(self):
        for words in ("sinh động", "giàu cảm xúc", "kể chuyện tự nhiên", "bớt máy móc"):
            self.assertEqual(guide_request_profile("Soạn thuyết minh "+words)["guide_style"], "VIVID")
        self.assertEqual(guide_request_profile("Thuyết minh học thuật, sinh động")["style_state"], "REVIEW_REQUIRED")

    def test_mixed_draft_recovers_reviewed_breadth_without_new_facts(self):
        q="Soạn lời thuyết minh sinh động tại điểm về lịch sử và truyền thuyết Bến Mẫu"
        result, report = answer(q,[self.place],[self.history,self.lore,self.unreviewed],via_conversation=True)
        self.assertEqual(report["style"],"VIVID")
        self.assertEqual(report["synthesis_state"],"MIXED_EVIDENCE_DRAFT")
        self.assertEqual(report["fact_count"],2)
        self.assertEqual(report["synthesized_claim_count"],1)
        self.assertEqual(report["source_reference_trace"],[])
        self.assertTrue(report["story_opening_applied"])
        self.assertTrue(report["story_lens_included"])
        self.assertTrue(report["reflection_prompt_included"])
        self.assertFalse(report["accepted"])
        self.assertEqual(result["data_status"],"PARTIAL")
        self.assertIn("người coi bến không buộc thuyền",result["answer"])
        trace=report["rendered_claims"][1]
        line=result["answer"].splitlines()[trace["answer_line_index"]]
        self.assertIn("truyền thuyết hoặc giai thoại",line)
        self.assertIn(self.lore["value"],line)
        self.assertEqual(result["answer"].count(self.lore["value"]),1)
        self.assertNotIn(self.unreviewed["value"],result["answer"])
        audit=guide_delivery_review(q,["script"],result)
        self.assertFalse(audit["publication_authorized"])
        self.assertFalse(audit["truth_verified"])
        self.assertFalse(any("MISMATCH" in gap for gap in audit["gaps"]),audit)
        tampered=deepcopy(result)
        lines=tampered["answer"].splitlines()
        idx=trace["answer_line_index"]
        lines[idx]=lines[idx].replace("thuyền giấy","cây cầu đá")
        tampered["cognition"]["guide_quality"]["rendered_claims"][1]["paragraph_sha256"]=sha256(lines[idx].encode()).hexdigest()
        tampered["answer"]="\n".join(lines)
        self.assertIn("RENDER_SOURCE_TEXT_MISMATCH",guide_delivery_review(q,["script"],tampered)["gaps"])

    def test_vivid_article_is_written_not_spoken(self):
        q="Soạn bài viết thuyết minh sinh động về lịch sử và truyền thuyết Bến Mẫu"
        result,report=answer(q,[self.place],[self.history,self.lore])
        self.assertEqual(report["format"],"ARTICLE")
        self.assertEqual(report["synthesis_state"],"MIXED_EVIDENCE_DRAFT")
        self.assertIn("Bến Mẫu. Bài viết",result["answer"])
        self.assertNotIn("Thưa quý khách",result["answer"])
        self.assertNotIn("Cảm ơn",result["answer"])
        self.assertFalse(report["reflection_prompt_included"])
        self.assertFalse(report["story_lens_included"])
        self.assertFalse(any("MISMATCH" in gap for gap in guide_delivery_review(q,["script"],result)["gaps"]))

    def test_legacy_reviewed_clause_path_preserved(self):
        q="Soạn lời thuyết minh tại điểm về lịch sử và truyền thuyết Bến Mẫu"
        result, report=answer(q,[self.place],[self.history,self.lore])
        self.assertEqual(report["synthesis_state"],"CONTROLLED_NARRATIVE")
        self.assertEqual(report["fact_count"],1)
        self.assertEqual(len(report["source_reference_trace"]),1)
        self.assertNotIn("Bản nháp giữ nguyên",result["answer"])

    def test_short_script_does_not_trade_facts_for_style(self):
        rows=[{"entity_id":"qa:duration","subject":"Điểm Mẫu","facet":"topic:09","label":"Lịch sử",
               "facts":[{"value":"Tư liệu ghi lại hình dáng bến.","event_year":None,
                         "claim_ids":["qa:short"],"source":"HDVIA Verified Knowledge Warehouse",
                         "source_urls":["https://example.invalid/qa"]}]}]
        lines, report=build_guide_narrative({"guide_style":"VIVID","guide_audience":"FAMILY",
                  "guide_delivery_request":{"duration_seconds":10}},rows)
        self.assertEqual(report["fact_count"],1)
        self.assertLessEqual(report["spoken_units"],30)
        self.assertFalse(report["story_opening_applied"])
        self.assertFalse(report["story_lens_included"])
        self.assertFalse(report["reflection_prompt_included"])

    def test_no_reviewed_facts_no_story(self):
        q="Soạn thuyết minh sinh động về truyền thuyết Bến Mẫu"
        result,report=answer(q,[self.place],[self.unreviewed])
        self.assertEqual(report["synthesis_state"],"NO_EVIDENCE")
        self.assertNotIn(self.unreviewed["value"],result["answer"])
        self.assertEqual(report["fact_count"],0)
        self.assertFalse(report["accepted"])

    def test_missing_facet_not_promised_in_lead(self):
        q="Soạn lời thuyết minh sinh động về lịch sử và kiến trúc Bến Mẫu"
        result,report=answer(q,[self.place],[self.history])
        lead=result["answer"].splitlines()[2]
        self.assertNotIn("kiến trúc",lead)
        self.assertEqual(report["theme_sequence"][0]["facet"],"topic:09")
        self.assertGreater(report["unrendered_facets"],0)


if __name__=="__main__":
    unittest.main()
