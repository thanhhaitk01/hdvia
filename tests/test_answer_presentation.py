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
