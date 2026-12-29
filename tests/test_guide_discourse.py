"""Evidence-only transformations and runtime reconstruction contracts."""
import unittest
from copy import deepcopy
from hashlib import sha256
from guide_discourse import render_vivid_clause, explicit_century_anchor, order_explicit_centuries
from guide_structure import guide_delivery_review
from test_phase2_narration import answer, subject, claim


class GuideDiscourseTests(unittest.TestCase):
    def test_period_actor_and_format(self):
        text="Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực."
        self.assertEqual(render_vivid_clause(text,"topic:09",None),
            ("VIVID_EXPLICIT_PERIOD_FRONT","Từ thế kỷ XV đến XIX, Bến Mẫu là thương cảng hoạt động mạnh. Bến Mẫu giao lưu với nhiều khu vực."))
        self.assertEqual(render_vivid_clause(text,"topic:09",None,output_format="ARTICLE")[1],
            "Từ thế kỷ XV đến XIX, Bến Mẫu là thương cảng hoạt động mạnh; giao lưu với nhiều khu vực.")

    def test_explicit_clause_and_attribution(self):
        self.assertEqual(render_vivid_clause(
            "Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại.","topic:27",None),
            ("VIVID_EXPLICIT_CLAUSE_SPLIT","Nhà phố có kết cấu gỗ và mái ngói. Đây là những chi tiết được ghi lại."))
        self.assertEqual(render_vivid_clause(
            "Bài nghiên cứu của đơn vị bảo tồn mô tả mắt cửa có mô típ trang trí.","topic:20",None),
            ("VIVID_ATTRIBUTION_FRONT","Theo bài nghiên cứu của đơn vị bảo tồn, mắt cửa có mô típ trang trí."))

    def test_ambiguity_qualifiers_and_folklore_stay_raw(self):
        for text in (
            "Bến Mẫu có thể là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực.",
            "Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực (mốc chưa rõ).",
            "Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; hoặc giao lưu với nhiều khu vực.",
            "Nhà phố có kết cấu gỗ và mái ngói; nếu được phép, nhà phố có thể sửa.",
            "Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại!"):
            with self.subTest(text=text):
                self.assertIsNone(render_vivid_clause(text,"topic:27",None))
        text="Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại."
        for facet,year in [("topic:24",None),("topic:27",1900),("topic:31",None)]:
            self.assertIsNone(render_vivid_clause(text,facet,year))

    def test_cause_requires_reviewed_role_and_unambiguous_clause(self):
        text="Vai trò của bến mẫu suy giảm vì luồng tàu bị bồi lắng nhiều năm."
        self.assertIsNone(render_vivid_clause(text,"topic:09",None))
        self.assertEqual(render_vivid_clause(text,"topic:09",None,reviewed_aspects=["CAUSE"]),
            ("VIVID_REVIEWED_CAUSE_QA","Vì sao vai trò của bến mẫu suy giảm? Vì luồng tàu bị bồi lắng nhiều năm."))
        self.assertIsNone(render_vivid_clause(text,"topic:09",None,output_format="ARTICLE",reviewed_aspects=["CAUSE"]))
        self.assertIsNone(render_vivid_clause(text.replace("suy giảm","có thể suy giảm"),"topic:09",None,reviewed_aspects=["CAUSE"]))
        self.assertIsNone(render_vivid_clause(text,"topic:09",None,reviewed_aspects=None))

    def test_runtime_reconstructs_and_rejects_mutated_source(self):
        place=subject("discourse","Bến Mẫu")
        time=claim(place,"time","topic:09","Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực.",claim_slot="time")
        cause_text="Vai trò của bến mẫu suy giảm vì luồng tàu bị bồi lắng nhiều năm."
        cause=claim(place,"cause","topic:09",cause_text,claim_slot="cause",
                    explanation_annotations=[{"aspect":"CAUSE","target_key":"decline",
                        "request_keys":["suy giảm"],"excerpt":cause_text,
                        "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}])
        arch=claim(place,"arch","topic:27","Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại.")
        unreviewed=claim(place,"bad","topic:09","Dữ kiện chờ duyệt.",status="CANDIDATE",publication_status="REVIEW_REQUIRED")
        q="Soạn lời thuyết minh sinh động tại điểm về lịch sử và kiến trúc Bến Mẫu"
        result,report=answer(q,[place],[time,cause,arch,unreviewed],via_conversation=True)
        self.assertEqual(report["fact_count"],3)
        self.assertEqual(report["discourse_profile"]["explicit_reconstructions"],3)
        self.assertEqual(report["discourse_profile"]["reviewed_role_counts"]["CAUSE"],1)
        self.assertIn("Vì sao vai trò của bến mẫu suy giảm?",result["answer"])
        self.assertNotIn(unreviewed["value"],result["answer"])
        self.assertFalse(report["accepted"])
        audit=guide_delivery_review(q,["script"],result)
        self.assertFalse(any("MISMATCH" in gap for gap in audit["gaps"]),audit)
        tampered=deepcopy(result)
        trace=tampered["cognition"]["guide_quality"]["rendered_claims"]
        target=next(t for t in trace if t["composition_operation"]=="VIVID_REVIEWED_CAUSE_QA")
        lines=tampered["answer"].splitlines()
        i=target["answer_line_index"];lines[i]=lines[i].replace("bồi lắng","không bồi lắng")
        target["paragraph_sha256"]=sha256(lines[i].encode()).hexdigest()
        tampered["answer"]="\n".join(lines)
        self.assertIn("SYNTHESIS_RECONSTRUCTION_MISMATCH",guide_delivery_review(q,["script"],tampered)["gaps"])
        tampered=deepcopy(result)
        tampered["cognition"]["guide_quality"]["discourse_profile"]["explicit_reconstructions"]=999
        self.assertIn("DISCOURSE_PROFILE_MISMATCH",guide_delivery_review(q,["script"],tampered)["gaps"])

    def test_century_order_preserves_unanchored_slots_and_scope(self):
        def row(text,facet="topic:09",year=None):
            return facet,"Lịch sử",{"value":text,"event_year":year},None
        late=row("Vai trò bến suy giảm cuối thế kỷ XIX.")
        early=row("Bến hoạt động từ thế kỷ XV đến XIX.")
        middle=row("Bến phát triển cuối thế kỷ XVI.")
        unknown=row("Tư liệu mẫu mô tả hoạt động giao thương.")
        different=row("Nhà gỗ được mô tả từ thế kỷ XVII.","topic:27")
        dated=row("Mốc năm 1899.",year=1899)
        self.assertEqual(order_explicit_centuries([dated,late,unknown,middle,early,different]),
                         [dated,early,unknown,middle,late,different])
        self.assertIsNone(explicit_century_anchor("Tương truyền bến hình thành thế kỷ XV."))
        self.assertIsNone(explicit_century_anchor("Thế kỷ II trước Công nguyên."))
        self.assertIsNone(explicit_century_anchor("Dưới thời các chúa Nguyễn."))
        self.assertEqual(explicit_century_anchor("Cuối thế kỷ XVI."),(16,2))

    def test_vivid_runtime_historical_order(self):
        place=subject("century","Bến Mẫu")
        rows=[claim(place,"late","topic:09","Vai trò bến suy giảm cuối thế kỷ XIX.",claim_slot="a"),
              claim(place,"unknown","topic:09","Tư liệu mẫu mô tả hoạt động giao thương.",claim_slot="b"),
              claim(place,"peak","topic:09","Bến phát triển cuối thế kỷ XVI.",claim_slot="c"),
              claim(place,"start","topic:09","Bến hoạt động từ thế kỷ XV đến XIX.",claim_slot="d")]
        q="Soạn lời thuyết minh sinh động về lịch sử Bến Mẫu"
        r,p=answer(q,[place],rows,via_conversation=True)
        text=r["answer"]
        self.assertLess(text.index(rows[3]["value"]),text.index(rows[2]["value"]))
        self.assertLess(text.index(rows[2]["value"]),text.index(rows[0]["value"]))
        self.assertFalse(any("MISMATCH" in gap for gap in guide_delivery_review(q,["script"],r)["gaps"]))

    def test_default_style_and_unreviewed_roles_not_enriched(self):
        place=subject("ordinary","Bến Mẫu")
        text="Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại."
        q="Soạn thuyết minh về kiến trúc Bến Mẫu"
        r,p=answer(q,[place],[claim(place,"a","topic:27",text)],via_conversation=True)
        self.assertIn(text,r["answer"])
        self.assertEqual(p["discourse_profile"]["explicit_reconstructions"],0)


if __name__=="__main__":
    unittest.main()
