"""Fictional provenance-bound context. Partial or unrelated material must stay out."""
from copy import deepcopy
import os
from unittest import TestCase
from unittest.mock import Mock, patch

from knowledge_recognition import recognize
from reviewed_field_decomposition import parse_field, paired_field_text
from site_event_detail import site_detail_plan, site_field_projection, unique_site_question
from temporal_reasoning import temporal_plan, synthesize_temporal
from test_site_event_detail import example_row


def bundle(q, text, count, scope, history=False):
    row = example_row((q, text, "topic:12" if history else "topic:16",
                       "HISTORY" if history else "HERITAGE", "dst:hue", "Huế"))
    row.update(scope=scope, origin_candidate_ids=list(range(11, 11+count)))
    row['sources'].append("https://example.org/reference")
    row['provenance'].append(dict(row['provenance'][0], url=row['sources'][1],
                                  locator="Vị trí các bản sao. Giai đoạn mở rộng."))
    return row


class HeritageContextTests(TestCase):
    question = "Bài khắc trên bia Mẫu Sen ở Huế có bao nhiêu chữ và viết bằng chữ gì?"
    count = "Bài khắc trên bia Mẫu Sen ở Huế có 201 chữ Nôm."
    move = "Bia Mẫu Sen ở Huế được tách khỏi vách núi để tránh bị ngập khi hồ Mây Trắng tích nước."
    copies = ("Bản sao bia Mẫu Sen ở Huế đã được đặt tại bảo tàng Mẫu ở Đà Nẵng "
              "và di tích Mẫu Đỏ ở Hội An.")
    places = "Bản sao bia Mẫu Sen ở Huế được đặt ở đâu?"

    def setUp(self):
        self.detail = parse_field(self.question)
        self.row = bundle(self.question, " ".join([self.count, self.move, self.copies]), 3,
                          "Văn tự trên bia Mẫu Sen · Di dời bia Mẫu Sen · Các bản sao bia Mẫu Sen")

    def test_same_revision_preserves_original_and_replica_distinction(self):
        row = deepcopy(self.row)
        self.assertEqual(paired_field_text(row, self.detail, [row]), self.move+" "+self.copies)
        self.assertEqual(row, self.row)

    def test_ask_for_replicas_independently_of_original_location(self):
        for query in [self.places, "Các bản sao bia Mẫu Sen tại Huế được đặt tại những đâu?"]:
            plan = site_detail_plan(query, recognize(query))
            self.assertIsNotNone(plan)
            job, = plan['jobs']
            self.assertEqual(site_field_projection(self.row, job), self.copies)
            other = {**self.row, "question":"Địa chỉ khác?", "value":self.copies.replace("Mẫu Đỏ","Mẫu Xanh")}
            self.assertFalse(unique_site_question([self.row, other], job))

    def test_unrelated_places_and_restricted_material_are_not_context(self):
        for tail in [self.copies.replace("ở Huế","ở Hội An"), self.copies.replace("Sen","Sơn"),
                     self.copies.replace("Bản sao","Bản gốc"), self.copies+" Giá vé 2 đồng.",
                     self.copies.replace("đã được","chưa được"), self.copies.replace("Hội An","nơi khác"),
                     self.copies.replace("ở Đà Nẵng","ở Huế, nay chuyển đi"), self.copies+" "+self.copies,
                     self.copies.replace("và di tích","hoặc di tích"), self.copies.replace("đã được","sẽ được")]:
            r = dict(self.row,value=" ".join([self.count,self.move,tail]))
            self.assertIsNone(paired_field_text(r,self.detail,[r]),tail)

    def test_needs_full_history_of_both_context_fields(self):
        for delta in [dict(origin_candidate_ids=[1,2]),dict(origin_candidate_ids=[1,2,2]),
                      dict(scope="Văn tự trên bia Mẫu Sen"),dict(scope=self.row["scope"].replace("sao bia Mẫu Sen","sao bia Mẫu Đỏ")),
                      dict(sources=self.row["sources"][:1]),dict(provenance=self.row["provenance"][:1])]:
            r={**self.row,**delta}
            self.assertIsNone(paired_field_text(r,self.detail,[r]))
        self.assertIsNone(paired_field_text(self.row,self.detail,[self.row,deepcopy(self.row)]))

    def test_unknown_or_extra_request_is_not_a_replica_lookup(self):
        for q in ["Bia Mẫu Sen ở Huế đặt ở đâu?", self.places+" Còn bản gốc?",
                  self.places.replace("được","chưa được"),self.places.replace("ở đâu","năm nào")]:
            self.assertIsNone(parse_field(q))


class TemporalContextTests(TestCase):
    q = "Vì sao lịch sử Nhà hát Mẫu Huế có cả mốc 1903 lẫn 1909?"
    direct = "Nhà hát Mẫu ở Huế khởi công xây dựng năm 1903 và khánh thành năm 1909."
    next_event = "Giữa thập niên 1940, Nhà hát Mẫu ở Huế mở rộng để có thêm chỗ ngồi cho khán giả."

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP":"0","HDVIA_ANSWER_RECOVERY":"1"}))
        self.row = bundle(self.q,self.direct+" "+self.next_event,2,
                          "Khởi công Nhà hát Mẫu · Mở rộng Nhà hát Mẫu",True)
        self.confirm = Mock(return_value=True)

    def ask(self, rows=None, q=None):
        plan=temporal_plan(q or self.q,recognize)
        self.assertIsNotNone(plan)
        return synthesize_temporal(plan,rows or [self.row],self.confirm)

    def test_short_reviewed_history_preserves_direct_events(self):
        r=self.ask()
        self.assertEqual(r["answer"],self.row["value"])
        self.assertEqual(r["temporal_reasoning"]["events"],[{"role":"START","year":1903},{"role":"OPEN","year":1909}])
        self.assertEqual(r["knowledge_evidence"][0]["fact"],self.direct)
        self.assertEqual(r["reviewed_presentation"]["context"],self.next_event)
        self.assertEqual(r["reviewed_presentation"]["claim_revisions"],r["knowledge_evidence"][0]["claim_revisions"])
        self.assertFalse(r['temporal_reasoning']['inferred_cause'])

    def test_just_years_difference_or_reason_still_get_only_the_requested_fact(self):
        for q in ["Nhà hát Mẫu Huế khởi công và khánh thành năm nào?",
                  "Từ năm khởi công đến năm khánh thành Nhà hát Mẫu Huế cách nhau bao nhiêu năm?"]:
            self.assertNotIn(self.next_event,self.ask(q=q)["answer"])
        self.assertEqual(self.ask(q="Vì sao Nhà hát Mẫu Huế được mở rộng vào giữa thập niên 1940?")["answer"], self.next_event)

    def test_no_other_site_negation_different_period_or_arbitrary_suffix(self):
        for extra in [self.next_event.replace("Huế","Đà Nẵng"),self.next_event.replace("Mẫu","Khác"),
                      self.next_event.replace("1940","1900"),self.next_event.replace("1940","2990"),
                      self.next_event.replace("1940","1941"),self.next_event+" Có bán vé.",
                      self.next_event.replace("mở rộng","chưa mở rộng"),self.next_event.replace("khán giả","khán giả, giá vé 20 đồng"),
                      self.next_event.replace("để có","để không có"),self.next_event.replace("để có","để có thể có")]:
            r=self.ask([dict(self.row,value=self.direct+" "+extra)])
            self.assertEqual(r["answer"],self.direct,extra)
            self.assertNotIn("reviewed_presentation",r)

    def test_keep_only_original_answer_if_unconfirmed_context(self):
        for delta in [dict(origin_candidate_ids=[1]),dict(origin_candidate_ids=[2,2]),
                      dict(scope="Khởi công Nhà hát Mẫu"),dict(provenance=[{**x,"locator":"Năm xây dựng"} for x in self.row['provenance']])]:
            self.assertEqual(self.ask([{**self.row,**delta}])['answer'],self.direct)
        rival=dict(self.row,knowledge_id='mock:rival',publication_authorized=False,
                   value=self.next_event.replace("1940","1950"))
        self.assertEqual(self.ask([self.row,rival])["answer"],self.direct)
        self.confirm.return_value=False
        self.assertIsNone(self.ask())

    def test_disabled_or_stopped(self):
        for disabled in [{"HDVIA_AUTOMATION_STOP":"1"},{"HDVIA_ANSWER_RECOVERY":"0"}]:
            with patch.dict(os.environ,disabled):
                self.assertEqual(self.ask()["answer"],self.direct)
