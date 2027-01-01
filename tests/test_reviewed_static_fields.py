"""Adversarial controls for matching a dated assertion to a complete request."""
from unittest import TestCase
from unittest.mock import Mock, patch

from learning_recheck import reviewed_answer, traceable
from reviewed_question_recovery import recover
from reviewed_static_fields import static_relation, eligible_misroute
from test_reviewed_context import CITY, record
from test_reviewed_question_recovery import UNKNOWN


def pair(question, value, domain="HISTORY", topic="topic:12", scope="Đề mục lịch sử"):
    row = record(question, value, scope)
    row.update(domain=domain, topic_id=topic)
    for citation in row["provenance"]:
        citation["topic_id"] = topic
    return row


class ReviewedStaticTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"1"}))
        self.recognize = Mock(return_value={"purpose":"LOOKUP", "entities":[CITY]})
        self.event = pair("Ở Huế, cột mốc 82 gắn với sự kiện gì?",
                          "Ngày 02/03/1921, một cuộc gặp diễn ra bên cột mốc 82 ở Huế.")

    def lookup(self, row, active=True, confirm=True, **extra):
        return recover(row["question"], {**UNKNOWN, "intent":"FESTIVAL", **extra}, [row],
                       Mock(side_effect=AssertionError("No replay on an exact static event")),
                       recognize=self.recognize, active=active, confirm=Mock(return_value=confirm))

    def test_event_time_and_full_title_must_match(self):
        self.assertTrue(traceable(self.lookup(self.event),self.event))
        for diff in ({"event_date":"1921-03-03"}, {"event_year":1920}, {"conflict_count":1},
                     {"conflicts":["date"]}, {"publication_authorized":False},
                     {"value":"Ngày 02/03/1921, cột mốc 83 ở Huế được dựng."},
                     {"value":"Ngày 31/02/1921, cột mốc 82 ở Huế được dựng."},
                     {"value":"Ngày 02/03/1921, chuông 82 ở Huế được đúc."}):
            with self.subTest(diff=diff):
                self.assertIsNone(self.lookup({**self.event,**diff}))
        self.assertIsNone(self.lookup(self.event,active=False))
        self.assertIsNone(self.lookup(self.event,confirm=False))
        for diff in ({"intent":"WEATHER"},{"intent":"SAFETY"},{"operational_evidence":[{}]},
                     {"cognition":{"synthesis":{"conflicts":1}}},{"answer_scope_gaps":["ghi danh"]},
                     {"scope_incomplete":True},{"knowledge_evidence":[{}]}):
            self.assertIsNone(self.lookup(self.event,**diff))

    def test_wrong_site_same_city(self):
        for row in [
            pair("Ở Huế, cầu Hoa gắn với sự kiện gì?", "Ngày 02/03/1921, nhà hát Mai ở Huế khai trương."),
            pair("Ở Huế, đài Hoa có liên hệ gì với chiến dịch Cánh Én?",
                 "Ở Huế, chiến dịch Bông Mai bắt đầu sau lễ hội Cánh Én."),
            pair("Ở Huế, dấu vết nào còn gợi cầu Hoa xưa?",
                 "Ở Huế, nền gạch là dấu tích của nhà ga cũ.","HERITAGE","topic:16"),
            pair("Ngoài người lính, trên Tượng đài Hoa ở Huế còn có hình ảnh ai?",
                 "Tượng đài Cúc ở Huế thể hiện một cô gái.","HERITAGE","topic:16","Huế"),
            pair("Vì sao tranh Hoa trưng bày tại nhà Mai ở Huế có màu xanh?",
                 "Tranh Hoa có màu xanh do dùng màu ở Huế.","CULTURE","topic:25")]:
            with self.subTest(question=row['question']):
                self.assertIsNone(static_relation(row))

    def test_worship_cannot_be_inferred_from_a_date(self):
        row = pair("Tòa Hoa ở Huế thờ ai và được xây dựng xong vào năm nào?",
                   "Tòa Hoa ở Huế thờ Lê Thanh. Công trình được xây xong vào năm 1870.",
                   "HERITAGE","topic:16")
        self.assertEqual(static_relation(row), {"thời điểm xây dựng"})
        for replacement in ("Không rõ", "một người", "Lê Thanh hoặc An Mai"):
            self.assertIsNone(static_relation({**row,"value":row["value"].replace("Lê Thanh",replacement)}))
        self.assertIsNone(static_relation({**row, "event_date":"1998-01-01"}))

    def test_national_designation_cannot_use_a_nearby_date(self):
        row=pair("Tháp Bạc ở Huế được xếp hạng di tích quốc gia khi nào?",
                 "Ngày 20/09/1981, Bộ Văn hóa – Thông tin xếp hạng tháp Bạc ở Huế là di tích quốc gia.")
        self.assertEqual(static_relation(row), {"năm xếp hạng di tích quốc gia"})
        for value in (row["value"].replace("Bạc", "Vàng"), row["value"].replace("20/09", "31/09"),
                      row["value"].replace("xếp hạng", "chưa xếp hạng"), row["value"]+" Nguồn năm 1991."):
            self.assertIsNone(static_relation({**row, "value":value}))
        self.assertIsNone(static_relation({**row, "event_year":1995}))

    def test_stale_or_malformed_answer_remains_unmodified(self):
        for override in ({"knowledge_evidence":[None]}, {"cognition":{"coverage":[None]}},
                         {"cognition":{"coverage":True}}, {"cognition":{"synthesis":"invalid"}}):
            self.assertFalse(eligible_misroute({**UNKNOWN, "intent":"CULTURE", "data_status":"REFERENCE", **override}))

    def test_equivalent_question_requires_confirmation_and_unchanged_scope(self):
        row = record("Vì sao gốm ở Huế có màu xanh?", "Gốm ở Huế có màu xanh nhờ men.", "Màu men")
        query="Tại sao gốm ở Huế có màu xanh?"
        result = {**UNKNOWN, **reviewed_answer(row)}
        def route(rows, confirm=True, **changes):
            return recover(query, UNKNOWN, rows, Mock(return_value={**result, **changes}),
                           recognize=self.recognize, active=True, confirm=Mock(return_value=confirm))
        self.assertTrue(traceable(route([row]),row))
        for got in (route([row],False), route([row],scope_incomplete=True),
                    route([row],answer_scope_gaps=["người làm"]), route([row],data_status="PARTIAL"),
                    route([row, {**row,"publication_authorized":False}])):
            self.assertFalse(traceable(got,row))

    def test_no_publication_after_a_conflict_or_name_collision(self):
        row = record("Gốm ở Huế có màu gì?", "Gốm ở Huế có màu xanh.", "Màu men")
        self.assertIsNone(self.lookup({**row,"conflict_count":1},intent="CULTURE"))

    def test_legacy_village_reply_requires_a_full_native_replay(self):
        row = pair("Giới thiệu về làng nghề ở Huế", "Ở Huế có làng làm giấy.", "CULTURE","topic:25")
        for key in ("scope", "identity_resolution_status", "rights_status", "curator_approved_for_publication"):
            row.pop(key)
        rec = {"purpose":"LOOKUP", "entities":[{**CITY, "admin_code":"46"}],
               "unresolved_specific":["làng"]}
        query = "Gioi thieu ve lang nghe o Hue"
        result = {**UNKNOWN, **reviewed_answer(row)}
        def route(recognize, native):
            return recover(query, UNKNOWN, [row], native, recognize=recognize,
                           active=True, confirm=Mock(return_value=True))
        native = Mock(return_value=result)
        self.assertTrue(traceable(route(Mock(return_value=rec),native),row))
        native.assert_called_once_with(row["question"])
        for extra in ({"data_status":"PARTIAL"},{"answer_scope_gaps":["xuất xứ"]},
                      {"scope_incomplete":True},{"knowledge_evidence":[]}):
            self.assertIsNone(route(Mock(return_value=rec),Mock(return_value={**result,**extra})))
        unsafe = Mock(side_effect=AssertionError("Mismatched entities must not be retried"))
        for bad in ({"ambiguities":["another"]},{"unresolved_specific":["đền"]},
                    {"entities":[{**CITY,"admin_code":"48"}]}):
            self.assertIsNone(route(lambda text: {**rec,**bad} if text == query else rec,unsafe))
