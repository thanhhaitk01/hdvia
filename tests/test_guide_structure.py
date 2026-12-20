"""Regression cases for actual narration renderer, not an LLM quality score."""
import unittest
from knowledge_cognition import build_guide_narrative
from guide_structure import guide_output_format, guide_topic_rank, guide_topic_order, guide_default_facets, guide_transition
from guide_narration_engine import build_narration_prompt, generate_guide_narration

def section(facet, label, text, *, year=None, verified=True, eid="qa:sample", subject="Địa danh mẫu"):
    return {"entity_id": eid, "subject": subject, "facet": facet, "label": label,
            "facts": [{"value": text, "event_year": year,
                       "source": "HDVIA Verified Knowledge Warehouse",
                       "source_urls": ["https://example.invalid/qa"] if verified else [],
                       "claim_ids": [f"qa:{eid}:{facet}:{text}"] if verified else []}]}

def sample():
    return [section("topic:27","Kiến trúc","Kiến trúc mẫu."),
            section("topic:26","Ẩm thực","Ẩm thực mẫu."),
            section("topic:01","Địa lý","Địa lý mẫu."),
            section("topic:09","Lịch sử","Lịch sử mẫu.",year=1901)]

def render(**plan):
    lines, report = build_guide_narrative(plan,sample())
    return "\n".join(lines), report

class GuideStructureTests(unittest.TestCase):
    def test_explicit_article(self):
        self.assertEqual(guide_output_format("Soạn bài viết thuyết minh về Huế"),"ARTICLE")
        self.assertEqual(guide_output_format("Viết bài thuyết minh về Huế"),"SPOKEN")
        self.assertEqual(guide_output_format("Thuyết minh theo văn phong viết"),"ARTICLE")

    def test_coach_order(self):
        a,r=render(guide_mode="ON_COACH")
        self.assertLess(a.index("Địa lý mẫu."),a.index("Lịch sử mẫu."))
        self.assertLess(a.index("Ẩm thực mẫu."),a.index("Kiến trúc mẫu."))
        self.assertIn("Chưa xác minh thứ tự tuyến",a)
        self.assertFalse(r["route_verified"])

    def test_site_order(self):
        a,r=render(guide_mode="ON_SITE")
        self.assertLess(a.index("Lịch sử mẫu."),a.index("Kiến trúc mẫu."))
        self.assertLess(a.index("Kiến trúc mẫu."),a.index("Địa lý mẫu."))
        self.assertIn("Sau bối cảnh lịch sử, hãy cùng tìm hiểu những nét kiến trúc.",a)

    def test_article_has_no_spoken_address(self):
        a,r=render(guide_mode="ON_SITE",guide_format="ARTICLE",guide_audience="STUDENTS")
        self.assertIn("Bài viết thuyết minh",a)
        for text in ("Kính thưa","Xin mời","Cảm ơn","Các em thân mến"):
            self.assertNotIn(text,a)
        self.assertEqual(r["format"],"ARTICLE")

    def test_modes_keep_selected_facts(self):
        for mode in ("ON_COACH","ON_SITE","GENERAL"):
            for form in ("ARTICLE","SPOKEN"):
                a,r=render(guide_mode=mode,guide_format=form)
                for s in sample():
                    self.assertEqual(a.count(s["facts"][0]["value"]),1)
                self.assertIn("1901",a)
                self.assertEqual(r["fact_count"],4)
                self.assertFalse(r["accepted"])

    def test_legend_is_explicitly_distinguished(self):
        a,r=build_guide_narrative({"guide_mode":"ON_SITE"},[section("topic:24","Giai thoại","Giai thoại mẫu.")])
        self.assertIn("phân biệt với sự kiện lịch sử","\n".join(a))

    def test_unverified_claim_excluded(self):
        a,r=build_guide_narrative({"guide_mode":"ON_COACH"},sample()+[section("topic:09","Lịch sử","Dữ kiện chưa duyệt.",verified=False)])
        self.assertNotIn("Dữ kiện chưa duyệt.","\n".join(a))
        self.assertEqual(r["fact_count"],4)

    def test_no_padding_for_requested_duration(self):
        a,r=render(guide_mode="ON_SITE",duration_minutes=45)
        self.assertFalse(r["duration_fit"])
        self.assertLess(r["estimated_minutes"],45)

    def test_deep_facet_order(self):
        order=guide_topic_order("ON_COACH",())
        self.assertEqual(guide_topic_rank("topic:26/origin",order),guide_topic_rank("topic:26",order))

    def test_broad_coach_and_site_have_distinct_topic_plans(self):
        coach=guide_default_facets("ON_COACH")
        site=guide_default_facets("ON_SITE")
        self.assertIn("topic:28",coach)
        self.assertNotIn("topic:28",site)
        self.assertIn("topic:27",site)
        self.assertIn("topic:17",coach)

    def test_transitions_do_not_presuppose_missing_prior_topic(self):
        h=guide_transition("topic:09","Lịch sử","ON_COACH","SPOKEN",{})
        f=guide_transition("topic:26","Ẩm thực","ON_COACH","SPOKEN",{})
        self.assertNotIn("Từ góc nhìn địa lý",h)
        self.assertNotIn("Từ văn hóa",f)

    def test_prompt_is_mode_specific_and_provider_stays_blocked(self):
        p=build_narration_prompt({"name":"Điểm mẫu"},mode="ON_COACH",output_format="ARTICLE")
        self.assertIn("Giới thiệu khái quát",p)
        self.assertIn("văn phong bài viết",p)
        self.assertIn("Không tự tạo ngày tháng",p)
        self.assertEqual(generate_guide_narration(None,{"name":"Điểm mẫu"},mode="ON_COACH")["status"],"NOT_CONFIGURED")

if __name__=="__main__":
    unittest.main()
