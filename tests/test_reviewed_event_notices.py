import unittest
from datetime import date, datetime, timedelta, timezone

from reviewed_event_notices import (
    _DATED_PLAN_END,
    _DATED_PLAN_SOURCE,
    _DATED_PLAN_START,
    _DATED_PLAN_TITLE,
    answer_upcoming,
    dated_official_plan,
    upcoming_reference_leads,
)
from tests.event_leads_fixture import synthetic_event_leads

class ReviewedEventNoticeTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,12,3,tzinfo=timezone.utc)
        self.place={"name":"Địa điểm mẫu","entity_id":"qa:place"}
        self.q="Tại Địa điểm mẫu, thời gian, địa điểm và hoạt động của các sự kiện sắp tới là gì?"
        self.row={"event_edition_id":"qa:event:2026","revision":1,"place_entity_id":"qa:place",
                  "review_status":"REVIEWED_FULL_OFFICIAL_NOTICE","source_access_reviewed":True,
                  "source_url":"https://vietnamtourism.gov.vn/post/fixture","issued_at":"2026-12-11T03:00:00+00:00",
                  "checked_at":self.now.isoformat(),"status":"ANNOUNCED","start":"2026-12-20","end":"2026-12-20",
                  "edition_year":2026,"title":"Lễ hội mẫu","venue":"Quảng trường mẫu","organizer":"Ban tổ chức mẫu",
                  "activity":"Chương trình văn hóa","reviewed_document_sha256":"a"*64}
        self.doc={"schema_version":1,"records":[self.row]}
    def answer(self,q=None,place=None):
        return answer_upcoming(q or self.q,place or self.place,now=self.now,snapshot=self.doc)
    def test_new_revision_and_cancellation(self):
        self.assertIn("20/12/2026",self.answer()["answer"])
        self.doc["records"].append({**self.row,"revision":2,"start":"2026-12-21","end":"2026-12-21"})
        r=self.answer()
        self.assertIn("21/12/2026",r["answer"])
        self.assertNotIn("20/12/2026",r["answer"])
        self.assertEqual(r["data_status"],"PARTIAL")
        self.doc["records"].append({**self.row,"revision":3,"status":"CANCELLED"})
        self.assertIsNone(self.answer())
    def test_stale_wrong_scope_snippet_and_historical_questions(self):
        self.assertIsNone(self.answer(place={"name":"Địa điểm khác","entity_id":"qa:other"}))
        self.assertIsNone(self.answer(q="Lịch sử lễ hội sắp tới"))
        self.row["checked_at"]=(self.now-timedelta(hours=25)).isoformat()
        self.assertIsNone(self.answer())
        self.row["checked_at"]=self.now.isoformat();self.row["review_status"]="SEARCH_SNIPPET_ONLY"
        self.assertIsNone(self.answer())
    def test_pending_or_invalid_newer_revision_does_not_revive_old_notice(self):
        for change in (
            {"review_status":"SEARCH_SNIPPET_ONLY"},
            {"source_access_reviewed":False},
            {"source_url":"https://example.com/unreviewed"},
            {"issued_at":"invalid"},
            {"issued_at":(self.now+timedelta(days=1)).isoformat()},
            {"checked_at":(self.now-timedelta(hours=25)).isoformat()},
        ):
            with self.subTest(change=change):
                newer={**self.row,"revision":2,**change}
                for records in ([self.row,newer],[newer,self.row]):
                    self.doc["records"]=records
                    self.assertIsNone(self.answer())
        self.doc["records"]=[self.row,{**self.row,"revision":2,
            "review_status":"SEARCH_SNIPPET_ONLY"},
            {**self.row,"revision":3,"start":"2026-12-22","end":"2026-12-22"}]
        self.assertIn("22/12/2026",self.answer()["answer"])

    def test_pending_revision_does_not_hide_unrelated_event(self):
        self.doc["records"]=[self.row,{**self.row,"revision":2,
            "review_status":"SEARCH_SNIPPET_ONLY"},
            {**self.row,"event_edition_id":"qa:other-event","title":"Sự kiện khác"}]
        answer=self.answer()["answer"]
        self.assertIn("Sự kiện khác",answer)
        self.assertNotIn("Lễ hội mẫu",answer)

    def test_dated_official_plan_is_scoped_not_current_confirmation(self):
        self.enterContext(synthetic_event_leads())
        q="Tại Đà Nẵng, thời gian, địa điểm và hoạt động của các sự kiện sắp tới là gì?"
        p={"name":"Đà Nẵng","entity_id":"dst:da-nang"}
        today=date(2026,12,15)
        candidate, = upcoming_reference_leads(q, p, today=today)
        self.assertIsNone(dated_official_plan(q, p, [candidate], today=today))
        # Match the exact selector of the built-in rule in memory. The
        # temporary file always contains synthetic records and URLs.
        leads = [{
            **candidate,
            "title": _DATED_PLAN_TITLE,
            "start": _DATED_PLAN_START,
            "end": _DATED_PLAN_END,
            "source_urls": [_DATED_PLAN_SOURCE],
            "publisher_page_review": {
                **candidate["publisher_page_review"],
                "source_url": _DATED_PLAN_SOURCE,
            },
        }]
        r=dated_official_plan(q,p,leads,today=today)
        self.assertIsNotNone(r)
        self.assertIn("30/12/2026"," ".join(r["messages"]))
        self.assertIn("561/KH-UBND"," ".join(r["messages"]))
        self.assertFalse(r["claim_verified"])
        self.assertFalse(r["live_confirmed"])
        self.assertFalse(r["publication_authorized"])
        self.assertIsNone(dated_official_plan(q,p,leads,today=date(2026,12,17)))
        self.assertIsNone(dated_official_plan(q,{"entity_id":"dst:hoi-an"},leads,today=today))
        self.assertIsNone(dated_official_plan(q,p,[{**leads[0],"schedule_conflict":True}],today=today))
        self.assertIsNone(dated_official_plan(q,p,[],today=today))

    def test_cross_year_edition_uses_announced_dates(self):
        self.row.update(title="Lễ hội Chào năm mới mẫu 2027",
                        start="2026-12-30",end="2027-01-03",edition_year=2027)
        answer=self.answer()
        self.assertIn("30/12/2026",answer["answer"])
        self.assertIn("03/01/2027",answer["answer"])
        self.assertEqual(answer["data_status"],"PARTIAL")
        for year in (2025,2028,True,"2027"):
            self.row["edition_year"]=year
            self.assertIsNone(self.answer())
        self.row["edition_year"]=2027
        self.row["status"]="CANCELLED"
        self.assertIsNone(self.answer())
    def test_relocated_latest_revision_blocks_old_venue(self):
        self.doc["records"].append({**self.row,"revision":2,"place_entity_id":"qa:new-place"})
        self.assertIsNone(self.answer())
    def test_actual_candidate_links_are_not_reviewed_notices(self):
        self.enterContext(synthetic_event_leads())
        leads=upcoming_reference_leads("Tại Đà Lạt, các sự kiện sắp tới là gì?",
              {"name":"Đà Lạt","entity_id":"dst:da-lat"},today=date(2026,12,12))
        self.assertTrue(leads)
        self.assertTrue(all(not r["verified"] and not r["publication_authorized"] for r in leads))
        self.assertIsNone(answer_upcoming("Tại Đà Lạt, các sự kiện sắp tới là gì?",
              {"name":"Đà Lạt","entity_id":"dst:da-lat"},now=self.now,snapshot={"schema_version":1,"records":leads}))

if __name__=="__main__":
    unittest.main()
