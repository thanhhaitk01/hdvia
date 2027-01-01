"""Synthetic identity checks for role and locality disambiguation."""
from unittest import TestCase

from reviewed_question_support import additional_domain, contextual_subject
from test_reviewed_context import CITY, record


def recognize(*entities, unknown=()):
    return {"purpose": "LOOKUP", "entities": list(entities), "unresolved_specific": list(unknown)}


def subject(row, question, answer):
    return contextual_subject(question, row, lambda text: answer)


def tagged(row, domain, topic):
    return {**row, "domain": domain, "topic_id": topic,
            "provenance": [{**p, "topic_id": topic} for p in row["provenance"]]}


class ReviewedSubjectsTest(TestCase):
    def test_qualified_title_requires_complete_name(self):
        row = record("Bảo tàng Hoa Mai Huế có gì?", "Bảo tàng Hoa Mai tại Huế có gốm.",
                     "Bảo tàng Hoa Mai")
        place = recognize(CITY, unknown=["bảo tàng"])
        self.assertTrue(subject(row, place, place))
        for wrong in ("Bảo tàng Hoa tại Huế", "Bảo tàng Hoa Mài tại Huế",
                      "Bảo tàng Hoa Mai Tây tại Huế", "Bảo tàng Hoa Mai ở Quế"):
            self.assertFalse(subject({**row, "value": wrong}, place, place))
        self.assertFalse(subject(record("Ở Huế, chùa An có gì?", "Chùa An Lạc ở Huế có cây."),
                                 recognize(CITY, unknown=["chùa"]), place))

    def test_town_must_be_identified_by_its_own_province(self):
        town = dict(CITY, name="Thuận Hòa", entity_id="poi:small-town", admin_code="03")
        parent = dict(CITY, admin_code="03")
        row = record("Nhà thờ Hoa Thuận Hòa có gì?", "Nhà thờ Hoa ở Thuận Hòa, Huế có đá.",
                     "Nhà thờ Hoa Thuận Hòa")
        question = recognize(town, unknown=["nhà thờ"])
        self.assertTrue(subject(row, question, recognize(town, parent)))
        linked = "Nhà thờ Hoa ở Thuận Hòa thuộc thành phố Huế có đá."
        self.assertTrue(subject({**row, "value": linked}, question, recognize(town, parent)))
        self.assertFalse(subject({**row, "value": linked.replace("thuộc", "và")},
                                 question, recognize(town, parent)))
        for override in ({"admin_code": "04"}, {"province": "Tỉnh khác"}, {"entity_id": "dst:other"},
                         {"recognition_status": "PENDING_OFFICIAL_RECONCILIATION"}):
            self.assertFalse(subject(row, question, recognize(town, {**parent, **override})))
        self.assertFalse(subject({**row, "scope": "Nhà thờ khác"}, question, recognize(town, parent)))

    def test_historical_route_and_visit_have_disjoint_roles(self):
        town = dict(CITY, name="Thuận Hòa", entity_id="poi:small-town", admin_code="03")
        parent = dict(CITY, admin_code="03")
        start = dict(CITY, name="Mỹ Bình", entity_id="dst:begin")
        end = dict(CITY, name="Hạ Giang", entity_id="dst:end")
        row = tagged(record("Họa sĩ Vũ Minh Sơn đến Thuận Hòa khi nào?",
                            "Năm 1912, khi đi trên tuyến tàu Mỹ Bình – Hạ Giang, "
                            "họa sĩ Vũ Minh Sơn đến Thuận Hòa, Huế và vẽ tranh.",
                            "Chuyến đến Thuận Hòa của họa sĩ Sơn"), "HISTORY", "topic:12")
        row["event_year"] = 1912
        def identify(text):
            if text.startswith("Năm"):
                return recognize(start, end, town, parent)
            if text == "Mỹ Bình – Hạ Giang":
                return recognize(start, end)
            return recognize(town, parent)
        self.assertTrue(contextual_subject(recognize(town), row, identify))
        for wrong in ("1911", "2120"):
            self.assertFalse(contextual_subject(recognize(town), {**row, "event_year": int(wrong)}, identify))
        for old, new in (("Vũ", "Lê"), ("đến", "không đến"), ("Mỹ Bình", "Thuận Hòa"),
                         ("trên tuyến tàu", "ở"), ("Thuận Hòa, Huế", "Thuận Hòa, Quảng Nam")):
            changed = {**row, "value": row["value"].replace(old, new)}
            self.assertFalse(contextual_subject(recognize(town), changed, identify))

    def test_titles_do_not_authorize_two_place_questions(self):
        other = dict(CITY, name="Sông Xanh", entity_id="poi:river")
        mentions = recognize(CITY, other)
        row = tagged(record("Ở Huế, đồi Cát Vàng gắn với chiến dịch Sông Xanh thế nào?",
                            "Đồi Cát Vàng ở Huế gắn với chiến dịch Sông Xanh.", "Đồi Cát Vàng"),
                     "HISTORY", "topic:12")
        self.assertTrue(subject(row, mentions, mentions))
        for invalid in (dict(question=row["question"].replace("chiến dịch", "tỉnh")),
                        dict(value=row["value"].replace("chiến dịch", "thành phố")),
                        dict(scope="Huế"), dict(value=row["value"] + " Ở Sông Xanh.")):
            self.assertFalse(subject({**row, **invalid}, mentions, mentions))
        self.assertFalse(subject(row, mentions, recognize(CITY, dict(other, entity_id="other"))))

    def test_gallery_name_requires_same_museum(self):
        other = dict(CITY, name="Châu Hà", entity_id="dst:chau-ha")
        pair = recognize(CITY, other, unknown=["bảo tàng"])
        row = record("Vì sao Bảo tàng Ngọc ở Huế có phòng mang tên Châu Hà?",
                     "Bảo tàng Ngọc ở Huế có phòng Châu Hà do nơi sưu tầm.", "Phòng trưng bày")
        self.assertTrue(subject(row, pair, pair))
        for wrong in ("Bảo tàng Mộc ở Huế có phòng Châu Hà.", "Ở Huế, Bảo tàng Ngọc thuộc Châu Hà."):
            self.assertFalse(subject({**row, "value": wrong}, pair, pair))

    def test_bound_craft_order(self):
        row = tagged(record("Thợ gốm làng Sen tạo dáng trước hay tráng men trước?",
                            "Thợ gốm làng Sen ở Huế tạo dáng rồi mới tráng men.", "Làm gốm Sen"),
                     "PEOPLE", "topic:17")
        self.assertTrue(additional_domain(row))
        self.assertTrue(subject(row, recognize(), recognize(CITY)))
        for wrong in ("Thợ gốm làng Sen ở Huế tạo dáng.", "Thợ gốm làng Mai ở Huế tạo dáng rồi mới tráng men.",
                      "Thợ gốm làng Sen ở Huế có thể tạo dáng rồi mới tráng men."):
            self.assertFalse(additional_domain({**row, "value": wrong}))

    def test_publisher_needs_same_code_and_cannot_recur_as_place(self):
        city = dict(CITY, name="Nam Phú", admin_code="04")
        paper = dict(CITY, entity_id="dst:paper", name="Thanh Hoa", admin_code="04")
        row = tagged(record("Sữa chua ở Nam Phú có gì?", "Báo Thanh Hoa nhắc món sữa chua ở Nam Phú.", "Ẩm thực"),
                     "FOOD", "topic:26")
        row["entity"] = city["name"]
        q = recognize(city, unknown=["chua"])
        self.assertTrue(subject(row, q, recognize(city, paper)))
        self.assertFalse(subject(row, q, recognize(city, dict(paper, admin_code="12"))))
        self.assertFalse(subject({**row, "value": row["value"] + " Và ở Thanh Hoa."}, q, recognize(city, paper)))
