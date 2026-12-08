from datetime import date
from journey_operations import supplied_tour, resolve_departure, review_schedule, DAY

# Compact excerpts transcribed from user-supplied operational programmes.
LYSON = """Thời gian: 04 ngày 03 đêm | 26/02 – 01/03/2027
Ngày 1 Hà Nội – Chu Lai – Sa Kỳ – Đảo Lý Sơn
04h15: Hà Nội - Nội Bài.
07h10 – 08h40: Bay Hà Nội – Chu Lai, chuyến VN1641.
13h00 – 13h45: Tàu cao tốc Sa Kỳ – Lý Sơn.
Chiều: Hải đội Hoàng Sa, Chùa Hang, Hang Câu,Cổng Tò Vò.
Ngày 2 Đảo Bé – Đảo Lớn – Đà Nẵng
Sáng: Ăn sáng, cano đi đảo Bé
10h30: out phòng, ăn trưa.
14h00 – 14h45: Tàu cao tốc Lý Sơn – Sa Kỳ.
Ngày 3 Khám phá Đà Nẵng – Phố cổ Hội An
Sáng: Ăn sáng lựa chọn: Bà Nà hoặc Tắm Khoáng Thần Tài, ăn trưa.
Ngày 4 Đà Nẵng – Hà Nội
Sáng: Ăn sáng, Citytour
Chiều: Bay Đà Nẵng – Nội Bài, xe đón về HN."""
NHATRANG = """NGÀY 1: SÂN BAY CAM RANH
08:00 – 11:30: Xe đón đoàn tại sân bay Cam Ranh
12:30 – 14:00: Nhận phòng khách sạn.
NGÀY 2: VINWONDERS
08:15 – 08:45: Cáp treo (hoặc cano) sang Hòn Tre.
NGÀY 03: TRẢI NGHIỆM 3 ĐẢO VIP
15:00 – 15:30: Cano đưa Quý khách về lại cảng. Xe đón đoàn khởi hành đi Đà Lạt qua đèo Khánh Lê.
20:00: Nhận phòng Khách sạn 3 sao trung tâm Đà Lạt.
NGÀY 4: ĐÀ LẠT
16:15 – 17:00: Dinh I / Dinh III.
19:00 – 21:00 (Lựa chọn chọn thêm): Giao lưu Văn hóa Cồng chiêng (chi phí tự túc).
NGÀY 5: VƯỜN HOA
08:15 – 10:30: Tham quan Vườn hoa Thành phố Đà Lạt.
10:00 – 11:00: Đoàn ghé thăm cơ sở đặc sản địa phương.
11:00 – 11:30: Trả phòng.
13:00 trở đi: Xe đưa đoàn về Nha Trang (hoặc tiễn sân bay Liên Khương / Cam Ranh)."""

def parsed(raw):
    marks=list(DAY.finditer(raw))
    return [{"day":int(m[1]),"text":raw[m.end():marks[i+1].start() if i+1<len(marks) else len(raw)],"places":[]} for i,m in enumerate(marks)]

def test_lyson_source_and_transport():
    assert supplied_tour(LYSON)
    assert resolve_departure(LYSON)=="2027-02-26"
    o=review_schedule(LYSON,parsed(LYSON),"2027-02-26")
    assert len(o["days"])==4
    assert o["days"][0]["events"][1]["start"]=="07:10"
    assert "SEA" in o["days"][0]["modes"]
    assert any(i["day"]==3 and i["code"]=="CHOICE_CONFIRM" for i in o["issues"])
    assert o["days"][3]["date"]=="2027-03-01"
    assert all(d["route_status"]=="SEGMENTS_REQUIRED" for d in o["days"])

def test_nhatrang_conflicts_and_missing_information():
    assert supplied_tour(NHATRANG)
    o=review_schedule(NHATRANG,parsed(NHATRANG),"2026-12-10")
    assert len(o["days"])==5
    assert any(i["day"]==5 and i["code"]=="TIME_OVERLAP" and "30 phút" in i["message"] for i in o["issues"])
    assert any(i["day"]==3 and i["code"]=="CHECKOUT_CONFIRM" for i in o["issues"])
    assert any(i["day"]==3 and i["code"]=="PASS_CONFIRM" for i in o["issues"])
    assert any(i["day"]==4 and i["code"]=="EXTRA_SERVICE" for i in o["issues"])
    assert any(i["day"]==5 and i["code"]=="RETURN_CONFIRM" for i in o["issues"])

def test_explicit_scenario_and_unknown_date():
    assert resolve_departure("Khởi hành ngày mai\n"+LYSON, date(2026,12,9))=="2026-12-10"
    assert resolve_departure(NHATRANG) is None
    assert not supplied_tour("Lịch sử Nha Trang")
    assert not supplied_tour("Ngày 1: Huế\nNgày 2: Đà Nẵng")


def test_missing_calendar_date_never_uses_another_forecast_day():
    from journey_engine.engine import JourneyIntelligenceEngine
    e = JourneyIntelligenceEngine()
    weather = {"Lý Sơn":[{"date":"2026-12-10","rain":80}]}
    assert e._forecast_for_day("Lý Sơn",1,weather,{"Lý Sơn":{1:None}})==[]
    assert e._forecast_for_day("Lý Sơn",1,weather,None)==weather["Lý Sơn"]
    assert resolve_departure(NHATRANG+"\nNếu ngày mai khởi hành",date(2026,12,9))=="2026-12-10"


# Synthetic QA fixtures: not sold itineraries, live schedules or route estimates.
import unittest

MULTI_ROUTE_CASES = [
    ("Hà Nội – Hạ Long – Ninh Bình", """Ngày 1: Hà Nội
08:00 – 10:00: Xe đón đoàn.
Ngày 2: Hạ Long
09:00 – 12:00: Tàu biển tham quan vịnh.
Ngày 3: Ninh Bình
Sáng: Đi thuyền tham quan Tràng An.""", 3, {"MARINE_CONFIRM","INLAND_WATER_CONFIRM"}),
    ("Tây Bắc", """Ngày 1: Hà Nội – Sa Pa
08h00 – 14h00: Xe đi Sa Pa.
Ngày 2: Sa Pa
Sáng: Cáp treo hoặc tham quan bản.
Ngày 3: Hà Giang
08:00 – 17:00: Xe qua đèo.""", 3, {"CABLE_CONFIRM","CHOICE_CONFIRM","PASS_CONFIRM"}),
    ("Huế – Đà Nẵng – Hội An", """Ngày 1: Huế
Sáng: Tham quan Đại Nội.
Chiều: Tham quan lăng tẩm.
Ngày 2: Đà Nẵng – Hội An
08:00 – 11:00: Xe qua đèo Hải Vân.
18:00 – 20:00: Tham quan phố cổ.""", 2, {"PASS_CONFIRM"}),
    ("Quảng Bình – Quảng Trị", """Ngày 1: Phong Nha
08:00 – 12:00: Đi thuyền tham quan động.
Ngày 2: Quảng Trị
09:00 – 11:00: Tham quan di tích.
10:30 – 12:00: Ăn trưa.""", 2, {"INLAND_WATER_CONFIRM","TIME_OVERLAP"}),
    ("Tây Nguyên", """Ngày 1: Buôn Ma Thuột
Sáng: Tham quan bảo tàng.
Chiều: Nhận phòng.
Ngày 2: Pleiku
08:00 – 12:00: Xe đi Pleiku.
14:00: Nhận phòng khách sạn.""", 2, {"CHECKOUT_CONFIRM"}),
    ("Đồng bằng sông Cửu Long", """Ngày 1: Mỹ Tho
08:00 – 11:00: Đi xuồng và ghe tham quan.
Ngày 2: Cần Thơ
Sáng: Đi thuyền tham quan chợ nổi.
Chiều: Tham quan làng nghề.""", 2, {"INLAND_WATER_CONFIRM"}),
    ("Phú Quốc – Côn Đảo", """Ngày 1: Phú Quốc
08:00 – 12:00: Cano tham quan đảo.
Ngày 2: Chuyển tuyến
Sáng: Chuyến bay nối chuyến.
Chiều: Tiễn sân bay.""", 2, {"MARINE_CONFIRM","AIR_CONFIRM","RETURN_CONFIRM"}),
    ("Xuyên Việt", """Ngày 1: Hà Nội
Sáng: Đón khách.
Ngày 2: Ninh Bình
08:00 – 11:00: Xe tham quan.
Ngày 3: Vinh
08:00 – 12:00: Xe di chuyển.
Ngày 4: Huế
Sáng: Tàu hỏa.
Ngày 5: Đà Nẵng
Sáng: Tham quan.
Ngày 6: Quy Nhơn
08:00 – 13:00: Xe di chuyển.
Ngày 7: Nha Trang
Sáng: Tham quan.
Ngày 8: TP.HCM
Chiều: Chuyến bay về.""", 8, {"RAIL_CONFIRM","AIR_CONFIRM","RETURN_CONFIRM"}),
    ("Hành hương", """Ngày 1: Ninh Bình
08:00 – 10:00: Tham quan chùa.
10:00 – 11:00: Nghỉ ngơi.
Ngày 2: Hà Nam
Sáng: Tham quan chùa.
Chiều: Xe tiễn đoàn.""", 2, set()),
    ("MICE một ngày", """Ngày 1: Hội nghị Đà Nẵng
08:00 – 12:00: Hội nghị.
13:00 – 15:00: Hội thảo lựa chọn.
18:00 – 20:00: Gala.""", 1, {"CHOICE_CONFIRM"}),
    ("Nghỉ dưỡng", """Ngày 1: Hồ Tràm
08:00 – 11:00: Xe đón đoàn.
Chiều: Nhận phòng.
Ngày 2: Nghỉ dưỡng
Sáng: Tự do nghỉ ngơi.
Chiều: Dịch vụ spa tự túc.""", 2, {"EXTRA_SERVICE"}),
]

class OperationalRouteMatrix(unittest.TestCase):
    # unittest discovery is the existing CI gate; do not depend solely on pytest collection.
    def test_original_examples(self):
        test_lyson_source_and_transport()
        test_nhatrang_conflicts_and_missing_information()
        test_explicit_scenario_and_unknown_date()

    def test_calendar_forecast_boundary(self):
        test_missing_calendar_date_never_uses_another_forecast_day()

    def test_multi_route_matrix(self):
        for name, raw, count, expected in MULTI_ROUTE_CASES:
            with self.subTest(route=name):
                self.assertTrue(supplied_tour(raw))
                source_days = parsed(raw)
                result = review_schedule(raw, source_days, "2027-01-01")
                self.assertEqual(len(result["days"]), count)
                self.assertEqual([d["source_text"] for d in result["days"]], [d["text"] for d in source_days])
                self.assertTrue(expected <= {i["code"] for i in result["issues"]})
                self.assertTrue(all(d["route_status"]=="SEGMENTS_REQUIRED" for d in result["days"]))
                self.assertEqual(result["status"], "REVIEW_REQUIRED")
                if "Đồng bằng" in name:
                    self.assertNotIn("MARINE_CONFIRM", {i["code"] for i in result["issues"]})
                if name=="Hành hương":
                    self.assertNotIn("TIME_OVERLAP", {i["code"] for i in result["issues"]})

    def test_missing_or_unprocessed_days(self):
        raw = "Ngày 1: Huế\nSáng: Tham quan.\nNgày 3: Hội An\nChiều: Tham quan."
        result = review_schedule(raw, parsed(raw)[:1], None)
        self.assertTrue({"DAY_COVERAGE_REVIEW","DAY_SEQUENCE_REVIEW","DEPARTURE_REQUIRED"} <= {i["code"] for i in result["issues"]})

    def test_knowledge_questions_not_itineraries(self):
        for raw in ["Lịch sử Hà Nội", "Địa lý Tây Nguyên", "Hội An có gì?", "Lập tour Huế – Đà Nẵng 3 ngày 2 đêm"]:
            self.assertFalse(supplied_tour(raw))


class TransferSegmentTests(unittest.TestCase):
    def test_modes_and_explicit_road_endpoints(self):
        from journey_operations import events, transfer_segments
        places=[{"name":"Huế","lat":16.46,"lon":107.59},{"name":"Đà Nẵng","lat":16.05,"lon":108.2},
                {"name":"Hội An","lat":15.88,"lon":108.33}]
        calls=[]
        def route(coords):
            calls.append(coords)
            return {"ok":True,"freshness":{"state":"LIVE"},"data":{"routes":[{"distance":97000,"duration":7200}]}}
        rows=events("08:00 – 11:00: Xe từ Huế đến Đà Nẵng.\n13:00 – 14:00: Xe hoặc tàu biển Đà Nẵng – Hội An.\n15:00: Cano đi đảo.\n16:00: Xe đón đoàn tại sân bay Đà Nẵng – Hội An.")
        legs=transfer_segments(rows,places,route)
        self.assertEqual(len(calls),1)
        self.assertEqual(legs[0]["origin"],"Huế")
        self.assertEqual(legs[0]["destination"],"Đà Nẵng")
        self.assertEqual(legs[0]["distance_km"],97)
        self.assertEqual(legs[0]["duration_minutes"],120)
        self.assertEqual(legs[1]["status"],"CHOICE_OR_MODE_REQUIRED")
        self.assertIsNone(legs[2]["duration_minutes"])
        self.assertIsNone(legs[3]["origin"])

    def test_provider_budget_and_no_fabricated_distance(self):
        from journey_operations import events, transfer_segments
        places=[{"name":name,"lat":10+i,"lon":105+i} for i,name in enumerate(["Aaa","Bbb","Ccc","Ddd","Eee","Fff"])]
        calls=[]
        def route(coords):
            calls.append(coords)
            return {"ok":False}
        rows=events("\n".join(f"08:00: Xe {a['name']} – {b['name']}." for a,b in zip(places,places[1:])))
        legs=transfer_segments(rows,places,route)
        self.assertEqual(len(calls),4)
        self.assertTrue(all(x["distance_km"] is None for x in legs))

    def test_no_road_routing_for_rail_sea_air(self):
        from journey_operations import events, transfer_segments
        places=[{"name":"Huế","lat":16.46,"lon":107.59},{"name":"Đà Nẵng","lat":16.05,"lon":108.2}]
        rows=events("08:00: Tàu hỏa Huế – Đà Nẵng.\n09:00: Tàu biển Huế – Đà Nẵng.\n10:00: Chuyến bay Huế – Đà Nẵng.")
        calls=[]
        legs=transfer_segments(rows,places,lambda x:calls.append(x))
        self.assertEqual(len(legs),3)
        self.assertFalse(calls)
        self.assertTrue(all(x["distance_km"] is None for x in legs))


class OperationalProfileTests(unittest.TestCase):
    def test_services_and_conditional_alternatives(self):
        result = review_schedule(NHATRANG, parsed(NHATRANG), None)
        first = result["days"][0]["operational_profile"]
        self.assertTrue(any(s["category"] == "Lưu trú" for s in first["services"]))
        self.assertTrue(all(s["status"] == "NEEDS_CONFIRMATION" for s in first["services"]))
        self.assertTrue(any("Ngày khởi hành" in m for m in first["missing"]))
        third = result["days"][2]["operational_profile"]
        self.assertTrue(any("đèo" in a["trigger"] for a in third["alternatives"]))
        fifth = result["days"][4]["operational_profile"]
        self.assertTrue(any("khung giờ" in a["trigger"] for a in fifth["alternatives"]))
        self.assertTrue(all(a["status"] == "CONDITIONAL_NOT_CONFIRMED"
                            for d in result["days"] for a in d["operational_profile"]["alternatives"]))

    def test_profiles_across_all_existing_route_fixtures(self):
        for raw in [LYSON, NHATRANG] + [c[1] for c in MULTI_ROUTE_CASES]:
            source = parsed(raw)
            result = review_schedule(raw, source, "2027-01-01")
            self.assertEqual([d["source_text"] for d in result["days"]],
                             [d["text"] for d in source])
            for d in result["days"]:
                p = d["operational_profile"]
                self.assertTrue(p["before"] and p["during"] and p["after"])
                self.assertTrue(all(s["status"] == "NEEDS_CONFIRMATION" for s in p["services"]))
                self.assertTrue(all(a["plan_b"] and a["plan_c"] for a in p["alternatives"]))
