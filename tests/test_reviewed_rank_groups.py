"""Fictional sites and orders for disambiguating a reviewed pair of rankings."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock, patch

from learning_recheck import traceable
from reviewed_question_recovery import recover, _plain_key
from test_reviewed_context import CITY
from test_reviewed_static_fields import pair
from test_reviewed_question_recovery import UNKNOWN


class RankGroups(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"1"}))
        self.row = pair(
            "Đình An Hạ tại Bình Minh và cụm đình, đền ở huyện An Hạ được xếp hạng khi nào?",
            "Ở Huế có hai di tích mang tên An Hạ được xếp hạng vào hai thời điểm. "
            "Đình ở Bình Minh được xếp hạng di tích quốc gia đặc biệt ngày 02/01/2011 theo Quyết định 321/QĐ-TTg. "
            "Cụm đình và đền ở huyện An Hạ được xếp cùng hạng trong đợt 8 theo Quyết định 455/QĐ-TTg ngày 03/05/2019.",
            domain="HERITAGE",topic="topic:16",scope="Hai di tích khác nhau, địa danh tại ngày quyết định")
        self.row.pop("heritage_subject", None)
        self.row.pop("subject", None)
        self.row["sources"] = ["https://vanban.chinhphu.vn/ex-1", "https://datafiles.chinhphu.vn/ex-2",
                               "https://example.org/records"]
        self.row["provenance"] = [
            {**self.row["provenance"][0],"source":"Thủ tướng Chính phủ","url":url,
             "locator":f"Quyết định {ref}/QĐ-TTg, đợt {batch}, mục {item}", "date_issued":date}
            for url,ref,date,batch,item in zip(self.row["sources"],["321","455"],
                ["2011-01-02","2019-05-03"], [3,8],[1,2])]
        self.row["provenance"].append({**self.row["provenance"][0], "source":"Danh mục",
           "url":self.row["sources"][2], "locator":"Đợt 3, mục 1 và đợt 8, mục 2"})
        self.row["provenance"][-1].pop("date_issued")
        self.rec = {"purpose":"LOOKUP", "entities":[], "unresolved_specific":["đình"]}

    def response(self, row=None, *, plain=False, delta=None, target=CITY, confirm=True, base=UNKNOWN, active=True):
        row = row or self.row
        def recognize(text):
            if text == row["value"]:
                return {"purpose":"LOOKUP", "entities":[target]}
            return {**self.rec, **(delta or {})}
        self.confirm = Mock(return_value=confirm)
        query = _plain_key(row["question"]) if plain else row["question"]
        return recover(query,base,[row],Mock(return_value=UNKNOWN),recognize=recognize,
                       active=active,confirm=self.confirm)

    def test_two_issued_decisions_same_reviewed_revision(self):
        for plain in (False, True):
            self.assertTrue(traceable(self.response(plain=plain), self.row))
            self.confirm.assert_called_once()
            self.assertIsNone(self.response(plain=plain,confirm=False))
            self.assertIsNone(self.response(plain=plain,active=False))

    def test_do_not_exchange_places_decisions_dates_or_scope(self):
        for old,new in (("Bình Minh","Bình Minh Đông"),("huyện An Hạ", "huyện An Hạ Tây"),
                        ("tên An Hạ","tên An Hà"), ("Cụm đình và đền","Cụm đình và chùa"),
                        ("huyện","quận"),("321/QĐ","123/QĐ"), ("455/QĐ","321/QĐ"),
                        ("02/01/2011","01/02/2011"), ("03/05/2019","31/02/2019"),
                        ("đợt 8","đợt 7"),("được xếp cùng","chưa được xếp cùng")):
            with self.subTest(change=new):
                self.assertIsNone(self.response({**self.row,"value":self.row["value"].replace(old,new)}))
        self.assertIsNone(self.response({**self.row,"scope":""}))
        self.assertIsNone(self.response({**self.row,"conflict_count":1}))
        self.assertIsNone(self.response(base={**UNKNOWN,"answer_scope_gaps":["ngày"]}))

    def test_no_missing_or_wrong_provenance(self):
        for changes in ({"date_issued":None},{"date_issued":"2011-02-01"},{"status":"REVOKED"},
                        {"revision":1},{"locator":"Quyết định 123/QĐ-TTg"},{"conflicts":["ngày"]},
                        {"source":"Tổng hợp"},{"publication_authorized":False}):
            row = deepcopy(self.row)
            row["provenance"][0].update(changes)
            self.assertIsNone(self.response(row))
        row=deepcopy(self.row)
        row["provenance"].pop()
        self.assertIsNone(self.response(row))
        for delta in ({"ambiguities":["huyện"]},{"unresolved_geographic_mentions":["thị trấn"]},
                      {"unresolved_specific":["miếu"]},{"purpose":"COMPARE"}):
            self.assertIsNone(self.response(delta=delta))
        self.assertIsNone(self.response(target={**CITY,"entity_id":"other"}))

    def test_missing_index_or_inconsistent_orders_remain_unanswered(self):
        for changes in ({"locator":"Đợt 3, mục 2 và đợt 8, mục 2"},
                        {"locator":"Đợt 8, mục 2 và đợt 3, mục 1"},
                        {"locator":"Đợt 3, mục 1 và đợt 8, mục 2", "revision":False}):
            row=deepcopy(self.row)
            row["provenance"][2].update(changes)
            self.assertIsNone(self.response(row))
        row=deepcopy(self.row)
        row["sources"][0] = row["provenance"][0]["url"] = "https://example.org/another"
        self.assertIsNone(self.response(row))
        with patch.dict("os.environ",{"HDVIA_ANSWER_RECOVERY":"0"}):
            self.assertIsNone(self.response(plain=True))
        self.assertIsNone(self.response({**self.row,"decision_date":"2019-05-03"}))
