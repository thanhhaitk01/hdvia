import unittest
from datetime import datetime,timedelta,timezone
from official_hazard_alerts import active_alerts, apply_to_risk, research_policy

class OfficialHazardAlertsTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,12,4,tzinfo=timezone.utc)
        self.place={"entity_id":"qa:area","name":"Khu vực mẫu"}
        self.row={"bulletin_id":"fixture-1","revision":1,"publisher_id":"nchmf",
                  "source_url":"https://nchmf.gov.vn/fixture","issued_at":"2026-12-12T03:00:00+00:00",
                  "valid_from":"2026-12-12T03:00:00+00:00","valid_to":"2026-12-12T08:00:00+00:00",
                  "exact_affected_entity_ids":["qa:area"],"hazard_type":"mưa lớn",
                  "official_risk_level":2,"advice":"Kiểm tra hướng dẫn địa phương.",
                  "review_status":"REVIEWED_OFFICIAL_BULLETIN","status":"ACTIVE"}
        self.doc={"schema_version":1,"checked_at":self.now.isoformat(),"records":[self.row]}
    def read(self,**kwargs):
        return active_alerts(self.place,now=self.now,snapshot=self.doc,**kwargs)
    def test_active_notice_overrides_low_weather_risk(self):
        out=self.read()
        self.assertEqual(out["status"],"MATCHING_OFFICIAL_BULLETIN")
        risk=apply_to_risk({"level":"LOW","reason":"Dự báo thông thường"},out)
        self.assertEqual(risk["level"],"HIGH")
        self.assertEqual(risk["official_alerts"]["alerts"][0]["official_risk_level"],2)
        self.assertFalse(out["safety_clearance"])
    def test_stale_expired_wrong_place_and_wrong_date_are_not_alerts(self):
        self.assertEqual(self.read(dates=["2026-12-13"])["alerts"],[])
        self.doc["checked_at"]=(self.now-timedelta(minutes=16)).isoformat()
        self.assertEqual(self.read()["alerts"],[])
        self.doc["checked_at"]=self.now.isoformat()
        self.row["exact_affected_entity_ids"]=["qa:other"]
        self.assertEqual(self.read()["alerts"],[])
        self.row["exact_affected_entity_ids"]=["qa:area"]
        self.row["valid_to"]="2026-12-12T03:30:00+00:00"
        self.assertEqual(self.read()["alerts"],[])
        self.assertFalse(self.read()["safety_clearance"])
    def test_cancellation_does_not_resurrect_old_notice(self):
        self.doc["records"].append({**self.row,"revision":2,"status":"CANCELLED"})
        self.assertEqual(self.read()["alerts"],[])
    def test_pending_revision_preserves_precaution_without_claiming_current_status(self):
        pending={**self.row,"revision":2,"review_status":"PENDING_REVIEW","status":"CANCELLED"}
        for records in ([self.row,pending],[pending,self.row]):
            self.doc["records"]=records
            result=self.read()
            self.assertEqual(result["status"],"MATCHING_OFFICIAL_BULLETIN_UPDATE_PENDING")
            self.assertTrue(result["alerts"][0]["newer_revision_unconfirmed"])
            self.assertIn("chưa xác nhận bản tin trước còn là bản hiện hành"," ".join(result["messages"]))
            self.assertFalse(result["safety_clearance"])
            self.assertEqual(apply_to_risk({"level":"LOW","reason":""},result)["level"],"HIGH")
        self.doc["records"]=[self.row,{**pending,"source_url":"https://example.invalid/fake"}]
        self.assertEqual(self.read()["status"],"MATCHING_OFFICIAL_BULLETIN")
        self.doc["records"]=[self.row,{**pending,"review_status":"REVIEWED_OFFICIAL_BULLETIN"}]
        self.assertEqual(self.read()["alerts"],[])
        self.assertFalse(self.read()["safety_clearance"])

    def test_explicit_cross_bulletin_cancellation(self):
        cancellation={**self.row,"bulletin_id":"fixture-2","issued_at":"2026-12-12T03:30:00+00:00",
                      "status":"CANCELLED","supersedes_or_cancels":["fixture-1"]}
        self.doc["records"].append(cancellation)
        self.assertEqual(self.read()["alerts"],[])
        self.assertFalse(self.read()["safety_clearance"])
        cancellation["publisher_id"]="landslide"
        cancellation["source_url"]="https://luquetsatlo.nchmf.gov.vn/fixture"
        self.assertEqual(len(self.read()["alerts"]),1)
        cancellation["publisher_id"]="nchmf"
        cancellation["source_url"]="https://nchmf.gov.vn/fixture"
        cancellation["issued_at"]="2026-12-12T02:30:00+00:00"
        self.assertEqual(len(self.read()["alerts"]),1)
        cancellation["issued_at"]="2026-12-12T03:30:00+00:00"
        cancellation["supersedes_or_cancels"]=["fixture-1",True]
        self.assertEqual(len(self.read()["alerts"]),1)
    def test_pending_revision_of_cross_bulletin_cancellation_keeps_precaution(self):
        cancellation={**self.row,"bulletin_id":"fixture-2","issued_at":"2026-12-12T03:30:00+00:00",
                      "status":"CANCELLED","supersedes_or_cancels":["fixture-1"]}
        pending={**cancellation,"revision":2,"review_status":"PENDING_REVIEW"}
        for records in ([self.row,cancellation,pending],[pending,cancellation,self.row]):
            self.doc["records"]=records
            result=self.read()
            self.assertEqual(result["status"],"MATCHING_OFFICIAL_BULLETIN_UPDATE_PENDING")
            self.assertEqual(len(result["alerts"]),1)
            self.assertEqual(result["alerts"][0]["bulletin_id"],"fixture-1")
            self.assertTrue(result["alerts"][0]["newer_revision_unconfirmed"])
            self.assertEqual(apply_to_risk({"level":"LOW","reason":""},result)["level"],"HIGH")
            self.assertFalse(result["safety_clearance"])
        self.doc["records"]=[self.row,cancellation,{**pending,"review_status":"REVIEWED_OFFICIAL_BULLETIN"}]
        self.assertEqual(self.read()["alerts"],[])
        self.assertFalse(self.read()["safety_clearance"])
        self.doc["records"]=[self.row,cancellation,{**pending,"source_url":"https://example.invalid/fake"}]
        self.assertEqual(self.read()["alerts"],[])

    def test_future_validity_and_past_dates(self):
        self.row["valid_from"]="2026-12-11T23:00:00+00:00"
        self.assertEqual(self.read(dates=["2026-12-10"])["alerts"],[])
        self.row["valid_from"]="2026-12-12T06:00:00+00:00"
        result=self.read()
        self.assertEqual(result["alerts"][0]["valid_from"],self.row["valid_from"])
        self.assertIn("13:00 12/12/2026",result["messages"][0])
        self.assertFalse(result["safety_clearance"])
    def test_discovery_is_not_live_authorization(self):
        policy=research_policy()
        self.assertEqual(len(policy["source_leads"]),5)
        self.assertFalse(policy["automatic_collection_authorized"])
        self.row["source_url"]="https://nchmf.gov.vn.example.invalid/fixture"
        self.assertEqual(self.read()["alerts"],[])

if __name__=="__main__":
    unittest.main()
