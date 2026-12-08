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
