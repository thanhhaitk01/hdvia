import unittest
from answer_presentation import polish_answer_lines

class AnswerPresentationTests(unittest.TestCase):
    def test_internal_record_suffix(self):
        self.assertEqual(polish_answer_lines(['• Văn hóa – Đà Nẵng – hồ sơ điểm đến: Có mì Quảng.']), ['• Văn hóa – Đà Nẵng: Có mì Quảng.'])
    def test_preserve_scope(self):
        self.assertEqual(polish_answer_lines(['• Văn hóa – Thành phố Hồ Chí Minh – TP. Hồ Chí Minh – hồ sơ điểm đến: Dữ kiện 2025.']), ['• Văn hóa – Thành phố Hồ Chí Minh – TP. Hồ Chí Minh: Dữ kiện 2025.'])
    def test_title_body_preserved(self):
        line='• Lịch sử – Hội An – thương cảng thế kỷ XVII: Một dữ kiện.'
        self.assertEqual(polish_answer_lines([line]), [line])
    def test_body_mentions_record(self):
        line='• Văn hóa – Huế: Đây là hồ sơ điểm đến: nội dung.'
        self.assertEqual(polish_answer_lines([line]), [line])
    def test_route_estimate(self):
        self.assertEqual(polish_answer_lines(['Đà Nẵng → Hội An: khoảng cách địa lý 24 km; đây không phải số km đường bộ LIVE vì chưa lấy được tuyến đường bộ.']), ['Đà Nẵng → Hội An: khoảng cách địa lý 24 km; đây không phải khoảng cách đường bộ. Chưa có dữ liệu định tuyến để xác định thời gian di chuyển.'])
    def test_unmatched_live(self):
        line='LIVE show diễn lúc 20 giờ.'
        self.assertEqual(polish_answer_lines([line]),[line])
    def test_notice(self):
        self.assertEqual(polish_answer_lines(['Hệ thống không dùng mô tả điểm đến hoặc nội dung của chủ đề khác để thay thế dữ liệu còn thiếu.']), ['Thông tin chung về điểm đến không đủ để trả lời câu hỏi này.'])
    def test_no_new_fact_or_removed_line(self):
        lines=['Huế:', '• Lịch sử: 1802–1945.', '', 'Chưa đủ thông tin.']
        self.assertEqual(polish_answer_lines(lines),lines)
    def test_idempotent(self):
        lines=['• Văn hóa – Huế – hồ sơ điểm đến: Dữ kiện.', 'Đà Nẵng → Hội An: khoảng cách địa lý 24 km; đây không phải số km đường bộ LIVE vì chưa lấy được tuyến đường bộ.']
        a=polish_answer_lines(lines)
        self.assertEqual(polish_answer_lines(a),a)

if __name__=='__main__': unittest.main()


class UnifiedPresentationContractTests(unittest.TestCase):
    def test_keeps_all_details_and_evidence(self):
        from answer_presentation import present_answer
        text="Lịch sử:\n"+"\n".join("Dữ kiện thứ "+str(i)+": Năm 1901, có thể chưa đủ căn cứ." for i in range(180))
        source={"answer":text,"intent":"HISTORY","data_status":"PARTIAL",
                "knowledge_evidence":[{"claim_id":"fixture"}],"answer_scope_gaps":["mốc còn thiếu"]}
        out=present_answer(source,"Phân tích chi tiết lịch sử")
        self.assertEqual(out["answer"],text)
        self.assertEqual(out["knowledge_evidence"],source["knowledge_evidence"])
        self.assertEqual(out["answer_scope_gaps"],source["answer_scope_gaps"])
        self.assertEqual(out["data_status"],"PARTIAL")
        self.assertEqual(out["response_editorial_contract"]["depth"],"DEEP")
        self.assertEqual(out["response_editorial_contract"]["length_policy"],"SCOPE_DRIVEN_NO_FIXED_CEILING")
        self.assertEqual(present_answer(out,"Phân tích chi tiết lịch sử"),out)
        self.assertFalse(out["response_editorial_contract"]["semantic_verified"])

    def test_repetition_is_review_not_deletion(self):
        from answer_presentation import present_answer
        line="Một câu có đủ nhiều từ để kiểm tra trùng lặp."
        text=line+"\n"+line
        out=present_answer({"answer":text,"intent":"HISTORY"},"Lịch sử?")
        self.assertEqual(out["answer"],text)
        self.assertIn("REVIEW_EXACT_REPETITION",out["response_editorial_contract"]["flags"])

    def test_common_editorial_policy_in_actual_answer_and_selfqa(self):
        from conversation_engine import ConversationIntelligenceEngine
        from self_qa_loop import evaluate_case
        from selfqa_feedback_loop import offline
        with offline():
            result=ConversationIntelligenceEngine().answer("Di sản là gì?",allow_inline_research=False)
        report=evaluate_case("Di sản là gì?","GENERAL_QA",result)
        self.assertEqual(result["response_editorial_contract"]["length_policy"],
                         report["quality_feedback"]["editorial"]["length_policy"])
        self.assertFalse(report["quality_feedback"]["editorial"]["grammar_verified"])
