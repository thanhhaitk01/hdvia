import unittest
from copy import deepcopy
from hashlib import sha256
from test_phase2_narration import answer, claim, subject
from guide_structure import guide_delivery_review
from guide_story_arc import OPERATION, render_arc_pair, order_time_mentions

class StoryArcTests(unittest.TestCase):
    def setUp(self):
        self.place=subject("arc","Bến Mẫu")
        self.q="Soạn lời thuyết minh sinh động tại điểm 5 phút về lịch sử, di sản, kiến trúc, văn hóa Bến Mẫu"
        def make(k,facet,t,role=None):
            annotations=[] if not role else [{"aspect":role,"target_key":k,"request_keys":["nguyên nhân"],"excerpt":t,"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}]
            return claim(self.place,k,facet,t,claim_slot=k,explanation_annotations=annotations)
        self.cause="Vai trò thương cảng Bến Mẫu suy giảm vào cuối thế kỷ XIX vì luồng cảng bị bồi lắng nhiều năm."
        self.effect="Nhiều công trình gỗ được gìn giữ vì vai trò thương cảng Bến Mẫu suy giảm vào cuối thế kỷ XIX."
        self.rows=[
            make("a_map","topic:09","Bản đồ năm 1686 mô tả bến trong tư liệu."),
            make("b_trade","topic:09","Bến Mẫu là thương cảng hoạt động trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều vùng."),
            make("c_peak","topic:09","Giai đoạn cuối thế kỷ XVI đến đầu thế kỷ XVIII là thời kỳ thương cảng Bến Mẫu đặc biệt phát triển, đón thương nhân từ nhiều vùng."),
            make("d_decline","topic:09",self.cause,"CAUSE"),
            make("e_monument","topic:16","Tư liệu ghi lại dạng công trình trong khu bến."),
            make("f_preservation","topic:16",self.effect,"CAUSE"),
            make("g_arch","topic:27","Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại."),
            make("h_culture","topic:18","Bài nghiên cứu của đơn vị mẫu ghi nhận cộng đồng có phong tục riêng.")]
    def test_arc_question_answer_chain_and_time_mentions(self):
        result,r=answer(self.q,[self.place],self.rows,via_conversation=True)
        self.assertEqual(r["fact_count"],8)
        self.assertIn("Thưa quý khách, vì sao vai trò thương cảng Bến Mẫu suy giảm",result["answer"])
        self.assertIn("Trở lại câu hỏi ban đầu: "+self.cause,result["answer"])
        self.assertIn("Do vai trò thương cảng Bến Mẫu suy giảm vào cuối thế kỷ XIX, nhiều công trình gỗ được gìn giữ.",result["answer"])
        self.assertLess(result["answer"].index("Từ thế kỷ XV"),result["answer"].index("Bản đồ năm 1686"))
        self.assertEqual(len(r["story_arc"]["phases"]),5)
        self.assertEqual(sum(p["units"] for p in r["story_arc"]["phases"]),r["spoken_units"])
        self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(self.q,["script"],result)["gaps"]))
    def test_tampered_opening_or_payoff_or_phase_rejected(self):
        result,r=answer(self.q,[self.place],self.rows,via_conversation=True)
        for change in ("question","payoff","profile","remove_metadata"):
            altered=deepcopy(result)
            report=altered["cognition"]["guide_quality"]
            lines=altered["answer"].splitlines()
            if change=="question":
                lines[2]=lines[2].replace("XIX","XVIII")
            elif change=="payoff":
                trace=next(t for t in report["rendered_claims"] if t.get("composition_operation")==OPERATION)
                idx=trace["answer_line_index"]
                lines[idx]=lines[idx].replace("bồi lắng","không bồi lắng")
                trace["paragraph_sha256"]=sha256(lines[idx].encode()).hexdigest()
            elif change=="profile":
                report["story_arc"]["phases"][0]["units"]+=1
            else:
                report.pop("story_arc")
                trace=next(t for t in report["rendered_claims"] if t.get("composition_operation")==OPERATION)
                trace.pop("composition_operation")
            altered["answer"]="\n".join(lines)
            gaps=guide_delivery_review(self.q,["script"],altered)["gaps"]
            expected="STORY_ARC_MISMATCH" if change in {"profile","remove_metadata"} else "SYNTHESIS_RECONSTRUCTION_MISMATCH"
            self.assertIn(expected,gaps,(change,gaps))
    def test_no_unreviewed_or_unrequested_style_arc(self):
        rows=deepcopy(self.rows)
        for row in rows:
            row["explanation_annotations"]=[]
        _,r=answer(self.q,[self.place],rows,via_conversation=True)
        self.assertNotIn("story_arc",r)
        _,r=answer(self.q.replace("sinh động","ngắn gọn").replace("5 phút","1 phút"),[self.place],self.rows,via_conversation=True)
        self.assertNotIn("story_arc",r)
    def test_time_mentions_do_not_move_nonhistorical_or_reviewed_event_rows(self):
        def row(subject_name,facet,text,year=None):
            return {"subject":subject_name,"facet":facet,"key":("",text),
                    "trace":{"event_year":year}}
        rows=[row("a","topic:09","Năm 1900 có ghi nhận."),
              row("a","topic:09","Tư liệu không đề cập thời gian."),
              row("a","topic:09","Từ thế kỷ XV có ghi nhận."),
              row("a","topic:09","Năm 1500 có ghi nhận.",1500),
              row("b","topic:09","Từ thế kỷ XIII có ghi nhận."),
              row("a","topic:20","Năm 1200 có ghi nhận.")]
        self.assertEqual(order_time_mentions(rows,list(range(6)),set(range(6))),[2,1,0,3,4,5])
