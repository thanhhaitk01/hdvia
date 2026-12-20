import unittest
from datetime import date
from historical_hazard_review import historical_context
from weather_tour_analysis import daily_rows

class HistoricalHazardReviewTests(unittest.TestCase):
    def setUp(self):
        self.today=date(2026,12,12)
        self.place={"entity_id":"qa:area","name":"Khu vực mẫu"}
        self.row={"incident_id":"qa:incident","entity_id":"qa:area","area_name":"Khu vực mẫu",
                  "hazard_type":"LANDSLIDE","review_status":"VERIFIED_HISTORICAL_OBSERVATION",
                  "measurement_location":"Trạm mẫu","rainfall_scope":"REVIEWED_EXACT_AREA",
                  "incident_date":"2025-10-10","rainfall_start":"2025-10-09","rainfall_end":"2025-10-10",
                  "observed_total_mm":100,"incident_source_url":"https://example.invalid/incident",
                  "rainfall_source_url":"https://example.invalid/rainfall"}
        self.rows=[{"date":"2026-12-12","rain_mm":60},{"date":"2026-12-13","rain_mm":45}]
    def check(self,rows=None,**kwargs):
        return historical_context(self.place,self.rows if rows is None else rows,
                                  today=self.today,records=[self.row],**kwargs)
    def test_comparable_window_is_context_not_official_warning(self):
        result=self.check()
        self.assertTrue(result["matched_comparable_window"])
        self.assertFalse(result["official_warning"])
        self.assertFalse(result["safety_clearance"])
        self.assertIn("105 mm"," ".join(result["messages"]))
        self.assertIn("không phải dự báo"," ".join(result["messages"]))
    def test_probability_missing_dates_and_future_window_do_not_compare(self):
        for rows in ([{"date":"2026-12-12","rain":100},{"date":"2026-12-13","rain":100}],
                     [{"date":"2026-12-12","rain_mm":60},{"date":"2026-12-14","rain_mm":45}],
                     [{"date":"2026-12-12","rain_mm":110}]):
            self.assertFalse(self.check(rows)["matched_comparable_window"])
        self.assertFalse(self.check(ending_on="2026-12-12")["matched_comparable_window"])
    def test_unreviewed_and_wrong_area_rejected(self):
        self.row["entity_id"]="qa:other"
        self.assertEqual(self.check()["messages"],[])
        self.row["entity_id"]="qa:area";self.row["review_status"]="CANDIDATE"
        self.assertEqual(self.check()["messages"],[])
    def test_precipitation_amount_separate_from_probability(self):
        rows=daily_rows({"time":["2026-12-12"],"precipitation_probability_max":[90],
                         "precipitation_sum":[2.5]},self.today)
        self.assertEqual(rows,[{"date":"2026-12-12","rain":90,"rain_mm":2.5}])

if __name__=="__main__":
    unittest.main()
