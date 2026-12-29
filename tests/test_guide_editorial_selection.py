"""Editorial selection never upgrades evidence and never rewrites source text."""
import unittest
from guide_editorial_selection import ranked_details, lexical_profile, POLICY
from guide_structure import guide_request_profile, guide_delivery_review
from test_phase2_narration import answer as conversation_answer, subject, claim
from knowledge_cognition import build_guide_narrative
from test_guide_structure import section


def row(text, roles=(), facet="topic:09", entity="qa:x"):
    return {"subject":(entity,"Mẫu"),"facet":facet,
            "key":(entity,text,None,"REVIEWED_EVIDENCE"),
            "trace":{"reviewed_aspects":list(roles)},"sentence":text}


class EditorialSelectionTests(unittest.TestCase):
    def test_reviewed_depth_and_novelty(self):
        choices=[row("Sổ mẫu ghi nhận bến gỗ ở sân chung."),
                 row("Sổ mẫu ghi nhận bến gỗ ở sân chung phía nam."),
                 row("Tư liệu mẫu mô tả cách cộng đồng giữ gìn nghề thủ công."),
                 row("Hồ sơ mẫu mô tả ý nghĩa sử dụng vật liệu.",["SIGNIFICANCE"])]
        self.assertEqual(ranked_details([1,2,3],choices,{0}),[3,2,1])
        self.assertEqual(ranked_details([1,2],choices,{0}),[2,1])

    def test_marginal_role_coverage_and_audience(self):
        choices=[row("Chi tiết mẫu về bối cảnh.",["CAUSE"]),
                 row("Chi tiết mẫu về lý do.",["CAUSE"]),
                 row("Chi tiết mẫu về các bước.",["PROCESS"]),
                 row("Chi tiết mẫu về giá trị.",["SIGNIFICANCE"])]
        self.assertEqual(ranked_details([1,2,3],choices,{0},audience="FAMILY"),[2,3,1])
        self.assertEqual(ranked_details([1,2,3],choices,{0},audience="SPECIALIST"),[3,2,1])
        self.assertEqual(ranked_details([1,3],choices,{0,2},audience="FAMILY"),[3,1])

    def test_no_cross_entity_or_facet(self):
        with self.assertRaises(ValueError):
            ranked_details([0,1],[row("Một."),row("Hai.",entity="qa:y")],set())
        with self.assertRaises(ValueError):
            ranked_details([0,1],[row("Một."),row("Hai.",facet="topic:27")],set())

    def test_overlap_does_not_equate_negation_or_numbers(self):
        self.assertNotEqual(lexical_profile("Bến có mái."),lexical_profile("Bến không có mái."))
        self.assertNotEqual(lexical_profile("Mốc năm 1902."),lexical_profile("Mốc năm 1903."))
        choices=[row("Bến có mái."),row("Bến không có mái.")]
        self.assertEqual(ranked_details([1],choices,{0}),[1])

    def test_negative_style_directives(self):
        for query in ("Soạn bài thuyết minh không sinh động", "Đừng viết quá sinh động",
                      "Tránh văn phong giàu cảm xúc", "Khong can sinh dong"):
            with self.subTest(query=query):
                profile=guide_request_profile(query)
                self.assertNotEqual(profile["guide_style"],"VIVID")
                self.assertIn("VIVID",profile["style_exclusions"])
        profile=guide_request_profile("Không cần học thuật, viết sinh động")
        self.assertEqual(profile["guide_style"],"VIVID")
        self.assertIn("ACADEMIC",profile["style_exclusions"])
        self.assertEqual(guide_request_profile("Không chỉ sinh động mà còn dễ hiểu")["guide_style"],"VIVID")
        profile=guide_request_profile("Viết sinh động, nhưng đừng sinh động")
        self.assertEqual(profile["style_state"],"REVIEW_REQUIRED")
        self.assertNotEqual(profile["guide_style"],"VIVID")

    def test_report_vivid_neg_01_all_ten(self):
        cases=[
            ("Soạn thuyết minh về Huế sinh động.","VIVID","EXPLICIT",False),
            ("Soạn thuyết minh về Huế giàu cảm xúc.","VIVID","EXPLICIT",False),
            ("Soạn thuyết minh về Huế kể chuyện tự nhiên.","VIVID","EXPLICIT",False),
            ("Soạn thuyết minh về Huế bớt máy móc.","VIVID","EXPLICIT",False),
            ("Soạn thuyết minh về Huế không cần văn phong sinh động.","STORY","EXPLICIT",True),
            ("Soạn thuyết minh về Huế tránh lối kể giàu cảm xúc.","STORY","EXPLICIT",True),
            ("Soạn thuyết minh về Huế không viết theo kiểu kể chuyện tự nhiên.","STORY","EXPLICIT",True),
            ("Soạn thuyết minh về Huế theo phong cách học thuật, không cần sinh động.","ACADEMIC","EXPLICIT",True),
            ("Soạn thuyết minh về Huế học thuật và sinh động.","STORY","REVIEW_REQUIRED",False),
            ("Soạn thuyết minh về Huế trên xe.","STORY","NOT_SPECIFIED",False),
        ]
        for query,style,state,exclude in cases:
            with self.subTest(query=query):
                profile=guide_request_profile(query)
                self.assertEqual((profile["guide_style"],profile["style_state"]),(style,state))
                self.assertEqual("VIVID" in profile["style_exclusions"],exclude)

    def test_negative_modifier_composition_and_positive_controls(self):
        for query in ("Đừng viết theo lối kể quá sinh động",
                      "Không dùng văn phong sinh động",
                      "Khong viet theo kieu ke chuyen tu nhien",
                      "Tránh diễn đạt theo kiểu giàu cảm xúc"):
            with self.subTest(query=query):
                self.assertIn("VIVID",guide_request_profile(query)["style_exclusions"])
        for query in ("Viết theo kiểu kể chuyện tự nhiên",
                      "Không chỉ viết theo lối kể sinh động mà còn dễ hiểu",
                      "Đừng dài dòng, dùng lối kể giàu cảm xúc"):
            with self.subTest(query=query):
                self.assertEqual(guide_request_profile(query)["guide_style"],"VIVID")

    def test_report_negation_in_article_and_conversation_path(self):
        place=subject("editorial-neg","Bến Mẫu")
        rows=[claim(place,"neg-hist","topic:09",
                    "Nhật ký bến ghi rằng người coi bến buộc thuyền vào năm 1902.",event_year=1902),
              claim(place,"neg-lore","topic:24","Tương truyền có thuyền giấy vượt qua màn sương.")]
        for query in (
            "Soạn lời thuyết minh về lịch sử và truyền thuyết Bến Mẫu tránh lối kể giàu cảm xúc.",
            "Soạn bài viết thuyết minh về lịch sử và truyền thuyết Bến Mẫu không viết theo kiểu kể chuyện tự nhiên.",
        ):
            with self.subTest(query=query):
                result,report=conversation_answer(query,[place],rows,via_conversation=True)
                self.assertEqual(report["style"],"STORY")
                self.assertNotEqual(report["synthesis_state"],"MIXED_EVIDENCE_DRAFT")
                audit=guide_delivery_review(query,["script"],result)
                self.assertFalse(any("MISMATCH" in gap for gap in audit["gaps"]),audit)

    def test_actual_renderer_uses_budget_and_trace(self):
        anchor="Tư liệu mẫu mô tả bến gỗ."
        repeat="Tư liệu mẫu mô tả bến gỗ ở cạnh sân chung."
        depth="Tư liệu mẫu ghi rõ giá trị của nghề đan trong sinh hoạt."
        blocks=[section("topic:09","Lịch sử",x) for x in (anchor,repeat,depth)]
        blocks[-1]["facts"][0]["reviewed_aspects"]=["SIGNIFICANCE"]
        # 30 seconds uses 90 whitespace units: all can fit; reduced budgets
        # verify the rank actually allocates the last slot to reviewed depth.
        found=False
        for seconds in range(10,31):
            lines,report=build_guide_narrative({"guide_style":"VIVID",
                        "guide_delivery_request":{"duration_seconds":seconds}},blocks)
            if report["fact_count"]!=2:
                continue
            answer="\n".join(lines)
            if anchor in answer and depth in answer and repeat not in answer:
                found=True
                self.assertEqual(report["detail_allocation_policy"],POLICY)
                self.assertLessEqual(report["spoken_units"],seconds*3)
                self.assertFalse(report["accepted"])
                self.assertEqual(report["omitted_for_duration"],1)
                break
        self.assertTrue(found,"Expected at least one budget with diverse depth selection")

    def test_conversation_path_preserves_verifiable_trace(self):
        place=subject("editorial", "Bến Mẫu")
        rows=[claim(place,"editorial-1","topic:09",
                    "Nhật ký bến ghi rằng người coi bến buộc thuyền vào năm 1902.",event_year=1902),
              claim(place,"editorial-2","topic:09","Tư liệu mẫu ghi lại vị trí sân chung."),
              claim(place,"editorial-3","topic:24","Tương truyền có thuyền giấy vượt qua màn sương."),
              claim(place,"editorial-4","topic:09","Dữ kiện chưa duyệt.",status="CANDIDATE",
                    publication_status="REVIEW_REQUIRED")]
        q="Soạn lời thuyết minh sinh động 1 phút về lịch sử và truyền thuyết Bến Mẫu"
        result,report=conversation_answer(q,[place],rows,via_conversation=True)
        self.assertEqual(report["detail_allocation_policy"],POLICY)
        self.assertLessEqual(report["spoken_units"],180)
        self.assertNotIn(rows[-1]["value"],result["answer"])
        self.assertFalse(report["accepted"])
        audit=guide_delivery_review(q,["script"],result)
        self.assertFalse(any("MISMATCH" in gap for gap in audit["gaps"]),audit)
        self.assertFalse(audit["publication_authorized"])
        q="Soạn lời thuyết minh không sinh động về lịch sử Bến Mẫu"
        result,report=conversation_answer(q,[place],rows,via_conversation=True)
        self.assertNotEqual(report["style"],"VIVID")

    def test_no_duration_does_not_drop_distinct_claims(self):
        blocks=[section("topic:09","Lịch sử",x) for x in ("Bến có mái.", "Bến không có mái.")]
        lines,report=build_guide_narrative({"guide_style":"VIVID"},blocks)
        self.assertEqual(report["fact_count"],2)
        self.assertEqual(report["detail_allocation_policy"],"ALL_DISTINCT_FACTS")

    def test_large_facet_uses_bounded_fallback(self):
        blocks=[section("topic:09","Lịch sử",f"Tư liệu mẫu số {i} mô tả bến gỗ.") for i in range(65)]
        lines,report=build_guide_narrative({"guide_style":"VIVID",
                    "guide_delivery_request":{"duration_seconds":20}},blocks)
        self.assertEqual(report["editorial_rank_fallback_facets"],1)
        self.assertLessEqual(report["spoken_units"],60)


if __name__=="__main__":
    unittest.main()
