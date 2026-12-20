"""Offline intent regression; sample labels, not full release QA."""
import unittest
from unittest.mock import patch
import unified_destination_search as search

CASES = [('Tour Huế 3 ngày giá bao nhiêu', 'PLACE'),
 ('Tour 2N1Đ có bao gồm ăn sáng không', 'PLACE'),
 ('Không cần lập lịch trình, giới thiệu Huế', 'PLACE'),
 ('Lịch trình lễ hội kéo dài 3 ngày là gì', 'PLACE'),
 ('Tôi muốn đi Huế rồi Hội An, giúp lên kế hoạch', 'ITINERARY'),
 ('Đà Nẵng - Hội An - Huế', 'ITINERARY'),
 ('Giá vé Đại Nội Huế hôm nay', 'PLACE'),
 ('Từ Huế đến Đà Nẵng bao xa', 'PLACE'),
 ('Đền thờ Nguyễn Du ở đâu', 'PLACE'),
 ('Ngày thành lập tỉnh Quảng Trị', 'PLACE'),
 ('Lịch sử Đà Nẵng - Hội An', 'PLACE'),
 ('Đà Nẵng → Hội An → Huế 4 ngày', 'ITINERARY'),
 ('Ngày 1: Huế\nNgày 2: Đà Nẵng', 'ITINERARY'),
 ('Thiết kế tour 3 ngày cho gia đình', 'ITINERARY'),
 ('Gợi ý cho mình lịch trình Đà Lạt', 'ITINERARY'),
 ('Tôi dự định đi Ninh Bình 2 ngày', 'ITINERARY'),
 ('Lập lịch trình Huế và cho biết giá vé', 'ITINERARY'),
 ('Đừng lập tour, cho biết thời tiết Hội An', 'PLACE'),
 ('Tour Huế 3 ngày khởi hành khi nào', 'PLACE'),
 ('Tour Huế 3 ngày có phù hợp người cao tuổi không', 'PLACE'),
 ('Hà Nội - Ninh Bình bao lâu', 'PLACE'),
 ('Tối ưu hành trình cho 20 khách lớn tuổi', 'ITINERARY'),
 ('Huế - Hội An 2N1Đ', 'ITINERARY'),
 ('Tôi muốn đi Huế rồi Hội An', 'ITINERARY'),
 ('Lịch trình tham quan Đại Nội mở cửa mấy giờ', 'PLACE'),
 ('Đà Nẵng - địa danh và lịch sử', 'PLACE'),
 ('Tour 4 ngày Đà Nẵng Hội An Huế', 'ITINERARY'),
 ('Lich su den Hung o Phu Tho', 'PLACE'),
 ('Lap ke hoach tham quan Hue', 'ITINERARY'),
 ('Ngày giỗ Tổ Hùng Vương là ngày nào', 'PLACE'),
 ('Lăng Khải Định', 'PLACE'),
 ('Hà Nội', 'PLACE'),
 ('Lên lịch đi Huế ngày mai', 'ITINERARY'),
 ('Không cần lập lịch trình cũ, hãy lập tour mới', 'ITINERARY'),
 ('So sánh lịch trình tour 3 ngày và tour 4 ngày', 'PLACE'),
 ('Đi từ Đà Nẵng đến Huế 2 ngày', 'ITINERARY'),
 ('Lập lịch trình Huế 2 ngày cho khách cao tuổi', 'ITINERARY'),
 ('Tour Huế 2 ngày có bắt buộc mua vé không', 'PLACE'),
 ('Đừng lập lịch trình, chỉ nói lịch sử Huế', 'PLACE'),
 ('Không muốn đi Hội An, hãy lập tour Huế', 'ITINERARY'),
 ('So sánh tour Huế 2 ngày và 3 ngày', 'PLACE'),
 ('Lịch trình lễ hội đèn lồng Hội An tối nay', 'PLACE'),
 ('Huế → Đà Nẵng bao xa', 'PLACE'),
 ('Hà Nội – Ninh Bình – Huế', 'ITINERARY'),
 ('Tôi muốn đi Hội An một mình', 'ITINERARY'),
 ('Tôi muốn đi Huế để tìm hiểu lịch sử', 'ITINERARY'),
 ('Thiết kế tour Hội An, có tính tiền vé', 'ITINERARY'),
 ('Hành trình di sản miền Trung là gì', 'PLACE'),
 ('Lên kế hoạch cho gia đình đi Phú Yên', 'ITINERARY'),
 ('Không cần lập tour mới', 'PLACE'),
 ('Hành trình 3 ngày có gì thú vị', 'ITINERARY'),
 ('Từ Hà Nội đến Huế mất mấy giờ', 'PLACE'),
 ('Lịch trình tour hiện tại có nên thay đổi không', 'PLACE'),
 ('Ngày 1: Hà Nội\nNgày 2: Ninh Bình', 'ITINERARY'),
 ('Thông tin Đà Nẵng - Quảng Nam', 'PLACE'),
 ('Tôi đi Huế rồi Hội An, tư vấn giúp', 'ITINERARY'),
 ('Thông tin về tuyến Huế - Hội An', 'PLACE'),
 ('Chùa Thiên Mụ xây dựng vào ngày nào?', 'PLACE'),
 ('Tour Huế 2N1Đ đã bao gồm khách sạn chưa?', 'PLACE'),
 ('Huế → Đà Nẵng giá xe bao nhiêu?', 'PLACE'),
 ('Lên lịch tham quan Huế và Hội An giúp tôi', 'ITINERARY'),
 ('Không lập lịch trình, chỉ hỏi giờ mở cửa Đại Nội', 'PLACE'),
 ('Không cần lên lịch Huế; hãy thiết kế tour Đà Lạt', 'ITINERARY'),
 ('Hội An - Huế', 'ITINERARY'),
 ('Đà Nẵng - thông tin lịch sử', 'PLACE'),
 ('Hà Nội - Điểm mới chưa có - Huế 2N1Đ', 'ITINERARY'),
 ('Tôi định đi Hội An với gia đình', 'ITINERARY'),
 ('Tôi muốn đi Huế, giá vé Đại Nội bao nhiêu?', 'PLACE'),
 ('Đi Huế rồi Hội An, tư vấn giúp', 'ITINERARY'),
 ('Ngày 1: Hội An\nNgày 2: Huế', 'ITINERARY'),
 ('Tôi không muốn lập tour Huế', 'PLACE'),
 ('Lịch trình diễn ra lễ hội mùa hè Huế là gì?', 'PLACE'),
 ('Có nên đi tour 3 ngày không?', 'PLACE'),
 ('Lập kế hoạch đi Huế rồi báo giá vé tham quan', 'ITINERARY'),
 ('Tour Đà Nẵng Hội An 3 ngày', 'ITINERARY'),
 ('Từ Đà Nẵng đến Hội An bằng phương tiện gì?', 'PLACE'),
 ('Tôi đã đi Hội An rồi, giờ kể lịch sử nơi đó', 'PLACE'),
 ('Hội An→Huế', 'ITINERARY'),
 ('Gợi ý chương trình du lịch 2 ngày tại Huế', 'ITINERARY'),
 ('Giới thiệu Đà Nẵng - Quảng Nam trước sáp nhập', 'PLACE')]

CATALOG_CASES = [('Phong Nha – Kẻ Bàng', 'PLACE'),
 ('Bà Rịa - Vũng Tàu', 'PLACE'),
 ('Măng Đen - Quy Nhơn', 'ITINERARY'),
 ('Pác Bó - Bản Giốc', 'ITINERARY'),
 ('Cát Bà - Hạ Long', 'ITINERARY'),
 ('Bà Nà Hills - Mỹ Sơn', 'ITINERARY'),
 ('Bà Rịa - Vũng Tàu - Phú Quốc', 'ITINERARY'),
 ('Phong Nha – Kẻ Bàng - Huế', 'ITINERARY'),
 ('Tôi không cần bạn lập lịch trình Huế', 'PLACE'),
 ('Ai lập lịch trình tour Huế 3 ngày?', 'PLACE'),
 ('Có thể lập tour Huế 3 ngày không?', 'ITINERARY'),
 ('Hãy lập lịch trình Hội An không đi Bà Nà', 'ITINERARY'),
 ('Không cần gợi ý lịch trình, hãy kể về Mỹ Sơn', 'PLACE'),
 ('Giới thiệu lịch sử Măng Đen - Quy Nhơn', 'PLACE'),
 ('Hà Nội - địa điểm không rõ - Huế', 'ITINERARY'),
 ('Đà Nẵng - Hội An - Huế 3 ngày', 'ITINERARY'),
 ('Lịch sử Pác Bó', 'PLACE'),
 ('Chợ nổi Cái Răng mở cửa lúc nào?', 'PLACE'),
 ('Từ Phú Quốc đến Cần Thơ có bao nhiêu km?', 'PLACE'),
 ('Không lập lịch trình Huế nhưng hãy lập tour Hội An', 'ITINERARY'),
 ('Tour 3 ngày có giá vé bao nhiêu?', 'PLACE'),
 ('Bà Nà Hills → Hội An', 'ITINERARY'),
 ('Tôi muốn đi Mỹ Sơn, giờ mở cửa thế nào?', 'PLACE'),
 ('Bản Giốc - Pác Bó - Đồng Văn', 'ITINERARY'),
 ('Ai có thể lập lịch trình Huế giúp mình?', 'ITINERARY'),
 ('AI lập lịch trình Huế giúp tôi được không?', 'ITINERARY'),
 ('Bạn có thể lập cho tôi tour Huế không?', 'ITINERARY'),
 ('Tôi không cần bạn phải lập tour Huế', 'PLACE'),
 ('Tôi chỉ hỏi giá tour Huế 3 ngày chứ không lập lịch trình', 'PLACE'),
 ('Tôi muốn lập tour Đà Nẵng nhưng không lập lịch trình Hội An', 'ITINERARY'),
 ('Tôi không muốn lập tour Huế mà hãy lên lịch trình Hội An', 'ITINERARY'),
 ('Ngày 1: Huế\nNgày 2: Hội An\nNgày 3: Đà Nẵng', 'ITINERARY'),
 ('Măng Đen - Quy Nhơn có bao nhiêu km', 'PLACE'),
 ('Tour Huế 3 ngày có những điểm nào?', 'PLACE'),
 ('Hà Nội – Ninh Bình 2 ngày cho gia đình', 'ITINERARY')]

class UnifiedIntentRoutingTests(unittest.TestCase):
    def test_actual_catalog_names_and_context(self):
        for query, expected in CATALOG_CASES:
            with self.subTest(query=query):
                self.assertEqual(search.classify_query(query), expected)

    def test_binary_intent_examples(self):
        catalog = [{"name": name} for name in (
            "Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Ninh Bình", "Đà Lạt", "Phú Yên", "Quảng Nam"
        )]
        with patch.object(search, "DESTINATIONS", catalog), patch.object(search, "PROVINCES_CURRENT", []):
            for query, expected in CASES:
                with self.subTest(query=query):
                    self.assertEqual(search.classify_query(query), expected)

    def test_poi_route_recognition_uses_real_index(self):
        self.assertEqual(search.classify_query("Phố cổ Hội An – Mỹ Sơn"), "ITINERARY")
        self.assertEqual(search.classify_query("Phố cổ Hội An – Mỹ Sơn có bao nhiêu km?"), "PLACE")
        self.assertEqual(search.classify_query("Văn Miếu – Quốc Tử Giám"), "PLACE")
        self.assertEqual(search.classify_query("Văn Miếu – Quốc Tử Giám - Huế"), "ITINERARY")

    def test_route_index_contract_without_resolving_identity(self):
        from knowledge_recognition import normalize
        index = {False: {}, True: {}}
        fixtures = {
            "Điểm A": {"poi:a": {"is_geographic": True}},
            "Điểm B": {"poi:b1": {"is_geographic": True}, "poi:b2": {"is_geographic": True}},
            "Tên trùng mẫu": {"poi:c": {"is_geographic": True}, "person:c": {"is_geographic": False}},
            "Điểm A – Điểm B": {"poi:compound": {"is_geographic": True}},
            "Nhân vật mẫu": {"person:d": {"is_geographic": False}},
            "Điểm C": {"poi:e": {"is_geographic": True}},
        }
        for alias, rows in fixtures.items():
            for fold in (False, True):
                index[fold][normalize(alias, fold=fold)] = rows
        with patch("knowledge_recognition.build_index", return_value=(index, {})),              patch.object(search, "DESTINATIONS", []), patch.object(search, "PROVINCES_CURRENT", []):
            for query, expected in (
                ("Điểm A – Điểm B", "PLACE"),
                ("Điểm A – Điểm B - Điểm C", "ITINERARY"),
                ("Điểm A – Điểm C", "ITINERARY"),
                ("Điểm B – Điểm C", "ITINERARY"),
                ("Diem A – Diem C", "ITINERARY"),
                ("Điểm A – Tên trùng mẫu", "PLACE"),
                ("Điểm A – Nhân vật mẫu", "PLACE"),
                ("Điểm A – Điểm C bao xa?", "PLACE"),
            ):
                with self.subTest(query=query):
                    self.assertEqual(search.classify_query(query), expected)

    def test_unified_search_contract(self):
        catalog = [{"name": "Huế", "highlights": ["Lăng Khải Định"]}, {"name": "Hội An"}]
        with patch.object(search, "DESTINATIONS", catalog), patch.object(search, "PROVINCES_CURRENT", []), patch.object(search, "search_knowledge", return_value=[]):
            result = search.unified_search("Lăng Khải Định")
            self.assertEqual(result["intent"], "PLACE")
            self.assertEqual(result["context"]["primary_destination"]["name"], "Huế")
            self.assertEqual(search.unified_search("Huế - Hội An")["intent"], "ITINERARY")
            self.assertEqual(search.unified_search("")["intent"], "EMPTY")

if __name__ == "__main__":
    unittest.main()
