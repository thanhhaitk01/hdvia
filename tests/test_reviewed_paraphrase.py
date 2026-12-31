"""Independent miniature grammar tests. No ledger, QA input or network."""
import unittest
import unicodedata

from reviewed_paraphrase import equivalent


class Equivalence(unittest.TestCase):
    def test_same_roles_and_same_requested_attribute(self):
        for original, variant in (
            ("Cầu Đá ở xóm Mới có tên là gì?", "Cho tôi hỏi cầu Đá ở xóm Mới gọi là gì nhỉ?"),
            ("Đôi chim trên cổng có ý nghĩa gì?", "Ý nghĩa của đôi chim trên cổng là gì?"),
            ("Tại sao vách Am Cổ có màu đỏ?", "Vì sao vách Am Cổ có màu đỏ?"),
            ("Người nào thiết kế am Mẫu?", "Ai là người thiết kế am Mẫu?"),
            ("Tháp Mẫu được xây dựng vào năm nào?", "Năm nào tháp Mẫu được xây dựng?"),
            ("Khu A được xếp hạng di tích quốc gia đặc biệt năm nào?",
             "Năm bao nhiêu khu A được xếp hạng di tích quốc gia đặc biệt?"),
            ("Khu A được UNESCO ghi danh Di sản thế giới năm nào?",
             "UNESCO ghi danh khu A là Di sản thế giới vào năm bao nhiêu?"),
            ("Đình An nằm trên ngọn đồi nào?", "Ngọn đồi đặt đình An tên gì nhỉ?"),
            ("Bức tượng ở Đền Mẫu làm bằng vật liệu gì?", "Bức tượng ở Đền Mẫu được làm bằng gì?"),
            ("Đình Hạ ở làng Đá thờ ai?", "Đình Hạ ở làng Đá thờ vị nào?"),
            ("Tháp cổ nằm giữa hai dòng sông nào?", "Hai con sông bao lấy vùng đất xây tháp cổ tên gì?"),
            ("Mốc 123 ở núi Mẫu gắn với sự kiện nào?", "Mốc 123 ở núi Mẫu gắn với sự kiện gì?"),
            ("Khu đền mẫu ở đâu?", "Khu đền mẫu nằm ở chỗ nào?"),
            ("Người làm nón dùng lá này để làm gì?", "Người làm nón dùng lá này nhằm mục đích gì?"),
            ("Ai thiết kế tháp Tân An?", "Tháp Tân An do ai thiết kế?"),
            ("Ai được thờ ở đền Tân An?", "Đền Tân An thờ vị nào?"),
            ("Đảo Tân An thuộc xã nào?", "Đảo Tân An nằm ở xã nào?"),
            ("Tháp cổ Tân An có mấy tầng?", "Số lượng tầng ở tháp cổ Tân An là bao nhiêu?"),
            ("Trước khi là bảo tàng, tháp Tân An từng dùng vào việc gì?",
             "Tháp Tân An dùng làm gì trước khi trở thành bảo tàng?"),
        ):
            with self.subTest(original=original):
                self.assertTrue(equivalent(variant, original))
                self.assertTrue(equivalent(original, unicodedata.normalize('NFD', variant)))

    def test_same_lexical_context_is_insufficient(self):
        for original, changed in (
            ("Khu đền mẫu nằm trên ngọn đồi nào?", "Ngọn đồi đặt khu đền mẫu cao mấy mét?"),
            ("Ý nghĩa của bức phù điêu này là gì?", "Bức phù điêu này tên gì?"),
            ("Đôi chim trên cổng có ý nghĩa gì?", "Đôi chim trên cổng được làm bằng gì?"),
            ("Ai xây tháp Tân Phong?", "Ai thiết kế tháp Tân Phong?"),
            ("Tháp Tân Phong được xây năm nào?", "Tháp Tân Phong trùng tu năm nào?"),
            ("Cổng chùa A được làm bằng gì?", "Cổng chùa A do ai làm?"),
            ("Đền Mẫu thờ ai?", "Đền Mẫu thờ ai là chính?"),
            ("Đền Mẫu thờ ai?", "Đền Mẫu không thờ ai?"),
            ("Vì sao nhà thờ A sơn màu đỏ?", "Tại sao nhà thờ A sơn màu xanh?"),
            ("Vì sao nhà thờ A sơn màu đỏ?", "Tại sao nhà thờ A chưa sơn màu đỏ?"),
            ("Chùa Bến được xây vào năm nào?", "Năm nào chùa Bên được xây?"),
            ("Tại sao tháp ở Hội An có hai tầng?", "Vì sao tháp ở Hội An có ba tầng?"),
            ("Tại sao tháp ở Hội An có hai tầng?", "Vì sao tháp có hai tầng?"),
            ("Bia số 14 được dựng năm nào?", "Năm nào bia số 41 được dựng?"),
            ("Tại sao A rời B đến C?", "Vì sao A rời C đến B?"),
            ("Ai xây dựng đền A?", "Đền A do ai thiết kế?"),
            ("Đảo Tân An thuộc xã nào?", "Đảo Tân An nằm ở huyện nào?"),
            ("Nhà cổ có bao nhiêu cột?", "Nhà cổ có bao nhiêu cổng?"),
            ("Nhà cổ có bao nhiêu cột?", "Cột ở nhà cổ cao bao nhiêu?"),
            ("Tháp cổ Tân An trông ra sao?", "Làm thế nào để trông tháp cổ Tân An?"),
            ("Đền A được xây năm nào?", "Đền A được xây mất mấy năm?"),
            ("Ai xây nhà ở Mường Nhé?", "Ai là người xây nhà ở Mường?"),
            ("Núi A được xếp hạng di tích quốc gia vào năm nào?",
             "Núi A được xếp hạng di tích quốc gia đặc biệt năm nào?"),
            ("Khu A được UNESCO ghi danh Di sản thế giới năm nào?",
             "UNESCO ghi danh khu A là Di sản văn hóa phi vật thể năm nào?"),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(equivalent(changed, original))
                self.assertFalse(equivalent(original, changed))

    def test_untrusted_text_and_compound_requests(self):
        question = "Ai thiết kế tháp Mẫu?"
        for changed in (None, [], {}, 2, '', 'X' * 5000, question + '\n', question + ' Còn ai?',
                        'Ai thiết kế tháp Mẫu và xây năm nào?', 'Ai thiết kế tháp Mẫu\u200b?',
                        'Ai thiết kế tháp Mẫu; còn cổng?', 'Ai thiết kế tháp Mẫu hay đền Cũ?'):
            with self.subTest(changed=changed):
                self.assertFalse(equivalent(changed, question))
        for unsafe in ("Giá vé đền Mẫu hôm nay bao nhiêu?", "Đền Mẫu mở cửa khi nào?",
                       "Ai đứng tên đặt phòng?", "Đền Mẫu thờ ai và có tên là gì?"):
            self.assertFalse(equivalent(unsafe, unsafe))
