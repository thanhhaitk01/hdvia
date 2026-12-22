import unittest
from datetime import date,timedelta
from unittest.mock import patch
from hdvia_free_weather import convert,fetch

class Forecast(unittest.TestCase):
    def setUp(self):
        self.day=date(2026,12,22)
        self.data=dict(latitude=16.05,longitude=108.2,tzoffset=7,timezone="Asia/Ho_Chi_Minh",
            days=[dict(datetime=(self.day+timedelta(days=i)).isoformat(),icon="rain",tempmax=28,
                tempmin=22,precipprob=40,precip=5,windspeed=18) for i in range(7)])

    def test_complete_and_attributed(self):
        r=convert(self.data,16.05,108.2,7,self.day)
        self.assertEqual(r["provider"],"visual_crossing")
        self.assertEqual(r["data"]["daily"]["precipitation_sum"],[5]*7)
        self.assertEqual(r["data"]["daily"]["precipitation_probability_max"],[40]*7)

    def test_missing_or_invalid(self):
        for k,v in (("precipprob",None),("datetime","2026-12-30"),("icon","unknown"),
                    ("tempmax",12),("windspeed",-2),("precip",float("nan"))):
            with self.subTest(k=k):
                d={**self.data,"days":[{**self.data["days"][0],k:v}]+self.data["days"][1:]}
                with self.assertRaises(ValueError):convert(d,16.05,108.2,7,self.day)
        with self.assertRaises(ValueError):convert(self.data,18,108.2,7,self.day)

    def test_no_paid_or_redirect_fallback(self):
        from urllib.error import HTTPError
        with patch("hdvia_free_weather.build_opener") as client:
            req=client.return_value.open
            req.side_effect=HTTPError("https://weather.visualcrossing.com",429,"",{},None)
            self.assertEqual(fetch(16.05,108.2,7)["status_code"],429)
            self.assertEqual(req.call_count,1)
            self.assertNotIn("key=",req.call_args.args[0].full_url)

    def test_compressed_anonymous_forecast(self):
        import gzip,json
        from datetime import datetime
        from weather_shared import LOCAL
        data=self.data
        for i,row in enumerate(data["days"]):
            row["datetime"]=(datetime.now(LOCAL).date()+timedelta(days=i)).isoformat()
        with patch("hdvia_free_weather.build_opener") as client:
            req=client.return_value.open
            resp=req.return_value.__enter__.return_value
            resp.status=200
            resp.geturl.side_effect=lambda:req.call_args.args[0].full_url
            resp.headers={"Content-Encoding":"gzip"}
            resp.read.return_value=gzip.compress(json.dumps(data).encode())
            self.assertTrue(fetch(16.05,108.2,7)["ok"])
            self.assertEqual(req.call_args.args[0].get_header("Accept-encoding"),"gzip")
            resp.read.return_value=gzip.compress(b" "*100001+b"{}")
            self.assertFalse(fetch(16.05,108.2,7)["ok"])

    def test_equivalent_local_days(self):
        for zone in ("Asia/Bangkok","Asia/Saigon","Asia/Ho_Chi_Minh"):
            r=convert({**self.data,"timezone":zone},16.05,108.2,7,self.day)
            self.assertEqual(r["data"]["timezone"],"Asia/Ho_Chi_Minh")
        for zone in ("Asia/Shanghai","Europe/Paris",None,"unknown"):
            with self.assertRaises(ValueError):
                convert({**self.data,"timezone":zone},16.05,108.2,7,self.day)
