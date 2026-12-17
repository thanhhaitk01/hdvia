"""Transcriptions of the two user-supplied itinerary posters, not OCR acceptance."""
from journey_operations import supplied_tour, resolve_departure, review_schedule, guide_decision_answer, normalize_tour_layout, DAY

HUE = """22/12 (Thứ Ba)
| HUẾ
• Đón sân bay Phú Bài → khách sạn tại Huế
• 14:30 Quốc Học Huế
• 15:40–17:30 Phá Tam Giang (Đầm Chuồn)
• Tối: ăn tối, cafe ngắm cầu Trường Tiền
23/12 (Thứ Tư)
| HUẾ → ĐÀ NẴNG
• 08:15–10:15 Đại Nội Huế
• 10:35–11:15 Chùa Thiên Mụ
• 12:00 ăn trưa tại Huế
• 13:50–14:20 Làng hương Thủy Xuân
• 14:40–15:40 Lăng Minh Mạng
• 15:40–18:10 di chuyển về khách sạn tại Đà Nẵng
24/12 (Thứ Năm)
| ĐÀ NẴNG
• Sáng: nghỉ ngơi / biển Mỹ Khê
• Chiều: Cầu Tình Yêu – Cá chép hóa rồng
• Tối: ăn hải sản, ngắm sông Hàn
25/12 (Thứ Sáu)
| ĐÀ NẴNG → HỘI AN
• Sáng: nghỉ ngơi
• 14:30–16:15 Rừng dừa Bảy Mẫu
• 16:45–20:00 Phố cổ Hội An, ăn tối
• Tối về lại Đà Nẵng
26/12 (Thứ Bảy)
| ĐÀ NẴNG
• Sáng: Chùa Linh Ứng – bán đảo Sơn Trà
• Chiều: nghỉ ngơi
• 21:00 xem cầu Rồng phun lửa
27/12 (Chủ Nhật)
| ĐÀ NẴNG
• Sáng: Chợ Cồn
• Trưa/chiều: ra sân bay Đà Nẵng"""

LYSON = """CHƯƠNG TRÌNH DU LỊCH LÝ SƠN – ĐÀ NẴNG
Thời gian: 04 ngày 03 đêm | 26/02 – 01/03/2027
Ngày 1 Hà Nội – Chu Lai – Sa Kỳ – Đảo Lý Sơn
04h15: Hà Nội - Nội Bài.
07h10 – 08h40: Bay Hà Nội – Chu Lai, chuyến VN1641 (Vietnam Airlines).
08h40 - 10h30: Chu Lai - cảng Sa Kỳ ăn trưa
13h00 – 13h45: Tàu cao tốc Sa Kỳ – Lý Sơn.
Chiều: Hải đội Hoàng Sa, Chùa Hang, Hang Câu,Cổng Tò Vò
Tối: Ăn tối, ngủ Lý Sơn.
Ngày 2 Đảo Bé – Đảo Lớn – Đà Nẵng
Sáng: Ăn sáng, cano đi đảo Bé
10h30: out phòng, ăn trưa.
14h00 – 14h45: Tàu cao tốc Lý Sơn – Sa Kỳ.
Chiều: Sa Kỳ - Đà Nẵng.
Tối: Ăn tối, ngủ Đà Nẵng.
Ngày 3 Khám phá Đà Nẵng – Phố cổ Hội An
Sáng: Ăn sáng lựa chọn: Bà Nà hoặc Tắm Khoáng Thần Tài, ăn trưa.
Chiều: Đà Nẵng
Ăn tối đi Hội An, ngủ Đà Nẵng.
Ngày 4 Đà Nẵng – Hà Nội
Sáng: Ăn sáng, Citytour
Trưa: out phòng, ăn trưa.
Chiều: Bay Đà Nẵng – Nội Bài, xe đón về HN."""

def parsed(raw):
    normalized=normalize_tour_layout(raw)
    marks=list(DAY.finditer(normalized))
    return [{"day":int(m[1]),"text":normalized[m.end():marks[i+1].start() if i+1<len(marks) else len(normalized)],"places":[]} for i,m in enumerate(marks)]

def test_six_calendar_days_are_preserved_without_guessing_year():
    assert supplied_tour(HUE)
    assert resolve_departure(HUE) is None
    days=parsed(HUE)
    assert [d["day"] for d in days]==list(range(1,7))
    result=review_schedule(HUE,days)
    assert len(result["days"])==6
    assert any(e["start"]=="14:30" and "Quốc Học" in e["text"] for e in result["days"][0]["events"])
    assert any(e["start"]=="15:40" and e["end"]=="17:30" for e in result["days"][0]["events"])
    assert any("Đón sân bay Phú Bài" in e["text"] for e in result["days"][0]["events"])
    assert any(e["start"]=="21:00" for e in result["days"][4]["events"])
    assert any(i["code"]=="DEPARTURE_REQUIRED" for i in result["issues"])
    assert not any(i["code"]=="DAY_COVERAGE_REVIEW" for i in result["issues"])
    assert normalize_tour_layout("Lịch sử ngày 22/12/1944")=="Lịch sử ngày 22/12/1944"

def test_four_day_island_tour_keeps_modes_choices_and_dates():
    assert supplied_tour(LYSON)
    assert resolve_departure(LYSON)=="2027-02-26"
    ops=review_schedule(LYSON,parsed(LYSON),"2027-02-26")
    assert [d["date"] for d in ops["days"]]==["2027-02-26","2027-02-27","2027-02-28","2027-03-01"]
    assert {"AIR","SEA"} <= set(ops["days"][0]["modes"])
    assert "SEA" in ops["days"][1]["modes"]
    assert any(i["day"]==3 and i["code"]=="CHOICE_CONFIRM" for i in ops["issues"])
    assert any(i["day"]==4 and i["code"]=="RETURN_CONFIRM" for i in ops["issues"])
    text=guide_decision_answer({"operations":ops,"weather_impact":[{"day":1,"forecast_dates":["2026-12-09"],"action":"QA_WRONG_DATE"}]})
    assert "QA_WRONG_DATE" not in text
    assert "Dự phòng" in text and "ngày tham quan" in text
    assert "Ngày 4" in text and "2027-03-01" in text

def test_engine_parser_keeps_calendar_days(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    engine=JourneyIntelligenceEngine()
    monkeypatch.setattr(engine,"detect_places",lambda text:[])
    rows=engine.parse_days(HUE)
    assert len(rows)==6
    assert "Đại Nội Huế" in rows[1]["text"]
    assert "Rừng dừa Bảy Mẫu" in rows[3]["text"]
    assert "Chợ Cồn" in rows[5]["text"]


def test_live_incident_preserves_named_activities_and_choice():
    for raw,names in [(HUE,["Sân bay Phú Bài","Quốc Học Huế","Đầm Chuồn","Làng hương Thủy Xuân","Biển Mỹ Khê","Rừng dừa Bảy Mẫu","Cầu Rồng","Chợ Cồn"]),
                      (LYSON,["Chu Lai","Sa Kỳ","Đảo Bé","Chùa Hang","Hang Câu","Cổng Tò Vò","Tắm Khoáng Thần Tài","Nội Bài"])]:
        ops=review_schedule(raw,parsed(raw),resolve_departure(raw))
        answer=guide_decision_answer({"operations":ops})
        mentions=[m["label"] for d in ops["days"] for ev in d["events"] for m in ev["source_mentions"]]
        for name in names:
            assert name.casefold() in answer.casefold(),name
            assert name.casefold() in [m.casefold() for m in mentions],name
        assert all(m["resolved_name"] is None for d in ops["days"] for ev in d["events"] for m in ev["source_mentions"])
    assert "Bà Nà hoặc Tắm Khoáng Thần Tài" in answer
    assert "chốt một phương án" in answer

def test_scoped_weather_never_substitutes_other_day():
    from journey_operations import scoped_tour_weather, ordered_activity_places
    from journey_workspace_view import workspace_view
    days=[{"day":1,"places":["Huế"]},{"day":2,"places":["Đà Nẵng"]}]
    weather={"Huế":[{"date":"2026-12-22","rain":20},{"date":"2026-12-23","rain":90}],
             "Đà Nẵng":[{"date":"2026-12-22","rain":90},{"date":"2026-12-23","rain":30}]}
    assert scoped_tour_weather(weather,days,None)=={}
    scoped=scoped_tour_weather(weather,days,"2026-12-22")
    assert scoped=={"Huế":[weather["Huế"][0]],"Đà Nẵng":[weather["Đà Nẵng"][1]]}
    assert workspace_view({"days":days,"weather":weather,"operations":{"kind":"SUPPLIED_TOUR","start_date":None}})["weather"]=={}
    known=[{"name":"Đà Nẵng"},{"name":"Huế"},{"name":"Đại Nội"},{"name":"Chùa Thiên Mụ"}]
    order=ordered_activity_places("Huế → Đà Nẵng\n08:15 Đại Nội\n10:35 Chùa Thiên Mụ\n15:40 di chuyển về Đà Nẵng",known)
    assert [p["name"] for p in order][:3]==["Đại Nội","Chùa Thiên Mụ","Đà Nẵng"]


def test_unpublished_catalog_label_stays_an_unresolved_mention(monkeypatch):
    import journey_operations as ops
    monkeypatch.setattr(ops,"_candidate_name_index",lambda:{"khu":{"khu tham quan mau":"Khu tham quan Mẫu"}})
    found=ops.activity_mentions("08:00 Khu tham quan Mẫu")
    assert found==[{"label":"Khu tham quan Mẫu","resolved_name":None}]
    assert ops.activity_mentions("Khu tham quan Mẫuxyz")==[]

def test_existing_dai_noi_identity_resolves_full_source_label():
    from journey_operations import activity_mentions
    result=activity_mentions("Đại Nội Huế",[{"name":"Đại Nội"}])
    assert result==[{"label":"Đại Nội Huế","resolved_name":"Đại Nội"}]


def test_ocr_header_variants_preserve_four_day_tour():
    """Synthetic OCR-text mutations; not evidence of real image OCR accuracy."""
    import re
    from journey_operations import explicit_tour_request

    for prefix in ("Ngay ", "• Ngày ", "● NGAY "):
        noisy = re.sub(r"(?m)^Ngày (?=\d)", prefix, LYSON)
        message = "Hãy phân tích chương trình tour này\n\n" + noisy
        assert supplied_tour(message), prefix
        assert explicit_tour_request(message), prefix
        days = parsed(message)
        assert [d["day"] for d in days] == [1, 2, 3, 4], prefix
        assert "VN1641" in days[0]["text"]
        assert "cano đi đảo Bé" in days[1]["text"]
        assert "Bà Nà hoặc Tắm Khoáng Thần Tài" in days[2]["text"]
        assert "Nội Bài" in days[3]["text"]
        assert resolve_departure(noisy) == "2027-02-26"


def test_ocr_normalization_does_not_turn_calendar_date_into_tour_day():
    for raw in ("Lịch sử ngày 22/12/1944", "Ngay 22/12/1944", "• Ngày 2 tháng 9 năm 1945", "● NGAY 2 thang 9 nam 1945", "Ngày 12-12-2026", "Ngay 22.12.1944"):
        assert not supplied_tour(raw)
        assert not parsed(raw)
        assert normalize_tour_layout(raw) == raw


def test_engine_ocr_day_parser_preserves_source_text(monkeypatch):
    import re
    from journey_engine.engine import JourneyIntelligenceEngine
    engine = JourneyIntelligenceEngine(geocoder=lambda _: None)
    monkeypatch.setattr(engine, "detect_places", lambda text: [])
    for prefix in ("Ngay ", "• Ngày ", "● NGAY ", "▪ ngày "):
        noisy = re.sub(r"(?m)^Ngày (?=\d)", prefix, LYSON)
        rows = engine.parse_days("Hãy phân tích tour này\n\n" + noisy)
        assert [row["day"] for row in rows] == [1, 2, 3, 4], prefix
        assert all(row["day_assignment"] == "SUPPLIED" for row in rows)
        for label, row in zip(("VN1641", "cano đi đảo Bé", "Bà Nà hoặc Tắm Khoáng Thần Tài", "Nội Bài"), rows):
            assert label in row["text"], (prefix, label)
        assert not any(issue["code"] == "DAY_COVERAGE_REVIEW"
                       for issue in review_schedule(noisy, rows, resolve_departure(noisy))["issues"])


def test_declared_duration_detects_missing_final_day():
    from journey_operations import declared_tour_days
    full = review_schedule(LYSON, parsed(LYSON), resolve_departure(LYSON))
    assert full["declared_days"] == 4
    assert not any(i["code"] == "DECLARED_DURATION_REVIEW" for i in full["issues"])
    truncated = LYSON.split("Ngày 4", 1)[0].rstrip()
    assert declared_tour_days(truncated) == 4
    ops = review_schedule(truncated, parsed(truncated), resolve_departure(truncated))
    assert [d["day"] for d in ops["days"]] == [1, 2, 3]
    assert any(i["code"] == "DECLARED_DURATION_REVIEW" and i["severity"] == "HIGH" for i in ops["issues"])
    answer = guide_decision_answer({"operations": ops})
    assert "chưa xác nhận chương trình đầy đủ" in answer
    assert "Chương trình gồm 3 ngày" not in answer
    assert "không tự bổ sung ngày thiếu" in answer
    assert declared_tour_days("Ngày 1: Huế\n08:00: Nghỉ 2 ngày\n09:00: Tham quan") is None


def test_duplicate_day_is_not_counted_as_complete_tour():
    duplicate = LYSON.replace("Ngày 4 Đà Nẵng", "Ngày 3 Đà Nẵng")
    ops = review_schedule(duplicate, parsed(duplicate), resolve_departure(duplicate))
    assert [d["day"] for d in ops["days"]] == [1, 2, 3, 3]
    assert {"DUPLICATE_DAY_REVIEW", "DECLARED_DURATION_REVIEW"} <= {i["code"] for i in ops["issues"]}
    assert "chưa xác nhận chương trình đầy đủ" in guide_decision_answer({"operations": ops})


def test_untimed_services_keep_source_and_do_not_inherit_previous_time():
    from journey_operations import events, source_day_title
    raw = """Ngày 1: Huế
08:00–09:00: Tham quan Đại Nội
  Ghi chú: mua vé tại quầy.
Ăn trưa tại nhà hàng theo chương trình.
Nhận phòng khách sạn.
14:00: Tham quan Chùa Thiên Mụ
Ăn tối tại nhà hàng.
Ngày 2: Hội An
09:00: Tham quan Phố cổ Hội An
11:30: Dùng bữa."""
    ops = review_schedule(raw, parsed(raw))
    day = ops["days"][0]
    rows = day["events"]
    assert len(rows) == 5
    assert rows[0]["start"] == "08:00" and rows[0]["end"] == "09:00"
    assert "Ghi chú: mua vé tại quầy." in rows[0]["text"]
    assert rows[1]["text"] == "Ăn trưa tại nhà hàng theo chương trình."
    assert rows[2]["text"] == "Nhận phòng khách sạn."
    assert rows[3]["start"] == "14:00"
    assert rows[4]["text"] == "Ăn tối tại nhà hàng."
    for idx in (1, 2, 4):
        assert rows[idx]["start"] is None and rows[idx]["end"] is None
    services = day["operational_profile"]["services"]
    for idx, category in ((1, "Ăn uống"), (2, "Lưu trú"), (4, "Ăn uống")):
        assert any(s["category"] == category and s["time"] is None
                   and s["source_activity"] == rows[idx]["text"]
                   and s["status"] == "NEEDS_CONFIRMATION" for s in services)
    assert source_day_title("Ăn sáng tại khách sạn\n08:00: Tham quan") == ""
    assert events("Ăn sáng tại khách sạn\n08:00: Tham quan")[0]["start"] is None
    answer = guide_decision_answer({"operations": ops})
    assert "• Ăn trưa tại nhà hàng theo chương trình." in answer
    assert "• Ăn tối tại nhà hàng." in answer
    assert "09:00: Ăn trưa" not in answer
    assert "14:00: Ăn tối" not in answer


def test_lyson_dinner_is_not_assigned_to_previous_afternoon_slot():
    ops = review_schedule(LYSON, parsed(LYSON), resolve_departure(LYSON))
    rows = ops["days"][2]["events"]
    dinner = next(r for r in rows if r["text"].startswith("Ăn tối đi Hội An"))
    assert dinner["start"] is None and dinner["part"] is None
    assert any(r["part"] == "Chiều" and "Đà Nẵng" in r["text"]
               and "Ăn tối" not in r["text"] for r in rows)


def test_supplied_tour_without_clock_times():
    raw = """Hãy phân tích chương trình tour này
Ngày 1: Huế
Tham quan Đại Nội.
Ăn tối tại nhà hàng.
Ngày 2: Hội An
Tham quan Phố cổ Hội An.
Tự do nghỉ ngơi."""
    assert supplied_tour(raw)
    ops = review_schedule(raw, parsed(raw))
    assert ops["kind"] == "SUPPLIED_TOUR"
    assert [day["day"] for day in ops["days"]] == [1, 2]
    assert all(event["start"] is None for day in ops["days"] for event in day["events"])
    assert [event["text"] for event in ops["days"][0]["events"]] == ["Tham quan Đại Nội.", "Ăn tối tại nhà hàng."]
    assert [event["text"] for event in ops["days"][1]["events"]] == ["Tham quan Phố cổ Hội An.", "Tự do nghỉ ngơi."]
    assert resolve_departure(raw) is None
    assert not supplied_tour("Ngày 1: Huế\nNgày 2: Đà Nẵng")
    assert not supplied_tour("Lập tour Huế – Đà Nẵng 3 ngày 2 đêm")
    assert not supplied_tour("Ngày 2 đi đâu?")
    assert not supplied_tour("Lịch sử ngày 22/12/1944")


def test_explicit_guest_needs_are_retained_in_daily_brief():
    from journey_engine.engine import JourneyIntelligenceEngine
    engine = JourneyIntelligenceEngine()
    raw = "Lập tour Quảng Bình – Hà Tĩnh – Nghệ An 3 ngày cho đoàn 20 người cao tuổi, đi bộ ít, nghỉ nhiều, có khách sử dụng xe lăn."
    days = [{"day": i} for i in (1, 2, 3)]
    brief = engine.build_pre_tour_brief("Tour mẫu", raw, days, [], [], [], [])
    requirements = brief["guest_requirements"]
    assert {r["code"] for r in requirements} == {"OLDER_GROUP", "GENTLE_PACE", "WHEELCHAIR_ACCESS"}
    assert all(r["source_phrase"] in raw.casefold() and r["status"] == "NEEDS_CONFIRMATION" for r in requirements)
    assert brief["status"] == "REVIEW_REQUIRED"
    assert [row["day"] for row in brief["daily_checklist"]] == [1, 2, 3]
    assert all(r["task"] in day["check"] for day in brief["daily_checklist"] for r in requirements)
    assert days == [{"day": 1}, {"day": 2}, {"day": 3}]


def test_guest_needs_are_not_inferred_from_age_nationality_or_negation():
    from journey_engine.engine import JourneyIntelligenceEngine
    extract = JourneyIntelligenceEngine.explicit_guest_requirements
    assert {r["code"] for r in extract("Đoàn khách cao tuổi")} == {"OLDER_GROUP"}
    assert extract("Khách Hàn Quốc, tour 3 ngày") == []
    assert extract("Đoàn không cần xe lăn") == []
    assert {r["code"] for r in extract("Khách không đi bộ nhiều")} == {"GENTLE_PACE"}
    assert extract("Tour Huế – Hội An") == []


def test_adaptive_tour_keeps_anchors_and_requires_confirmation():
    from copy import deepcopy
    from journey_engine.engine import JourneyIntelligenceEngine
    engine = JourneyIntelligenceEngine()
    places = [{"name": name} for name in ("Quảng Bình", "Hà Tĩnh", "Nghệ An")]
    days = [{"day": i, "places": [p]} for i, p in enumerate(places, 1)]
    original = deepcopy(days)
    raw = "Lập tour Quảng Bình – Hà Tĩnh – Nghệ An 3 ngày, đi bộ ít, nghỉ nhiều, có khách dùng xe lăn."
    plan = engine.build_tour_intelligence("Tour mẫu", raw, days, places)
    assert plan["selected"] == "ADAPTIVE_PACE"
    assert plan["status"] == "REVIEW_REQUIRED"
    chosen = next(c for c in plan["candidates"] if c["style"] == plan["selected"])
    assert chosen["status"] == "PROPOSAL"
    assert [d["anchors"] for d in chosen["daily_plan"]] == [[p["name"]] for p in places]
    assert all(d["schedule_status"] == "NEEDS_CONFIRMATION" and d["guest_checks"] for d in chosen["daily_plan"])
    assert all(d["rest_breaks"] == "PROPOSED_TIMES_NOT_SET" for d in chosen["daily_plan"])
    assert days == original
    plain = engine.build_tour_intelligence("Tour mẫu", "Đoàn khách cao tuổi", days, places)
    assert plain["selected"] != "ADAPTIVE_PACE"
    assert engine.build_tour_intelligence("Tour mẫu", "Tour 3 ngày", days, places)["status"] == "READY"

def test_guest_guidance_visible_in_tour_answer():
    from journey_engine.engine import JourneyIntelligenceEngine
    from journey_operations import guest_guidance_text, guide_decision_answer
    engine = JourneyIntelligenceEngine()
    raw = "Đoàn đi bộ ít, có khách dùng xe lăn."
    requirements = engine.explicit_guest_requirements(raw)
    result = {"pre_tour_brief": {"guest_requirements": requirements},
              "tour_intelligence": {"selected": "ADAPTIVE_PACE"}}
    text = guest_guidance_text(result)
    assert "Chuẩn bị theo nhu cầu đoàn khách" in text
    assert "chưa chốt giờ nghỉ" in text
    assert all(r["task"] in text for r in requirements)
    result["operations"] = {"days": [{"day": 1, "events": [], "source_heading": "Huế"}]}
    result["tour_intelligence"]["selected"] = "NONE"
    answer = guide_decision_answer(result)
    assert all(r["task"] in answer for r in requirements)
    assert "Chương trình gốc được giữ nguyên" in answer
    assert guest_guidance_text({}) == ""
    assert guest_guidance_text({"pre_tour_brief": {"guest_requirements": [{"status": "VERIFIED", "task": "Không phù hợp"}]}}) == ""


def test_guest_pace_review_keeps_unknown_and_partial_estimates():
    from journey_operations import guest_pace_review, guest_guidance_text
    requirements = [{"code": "GENTLE_PACE", "status": "NEEDS_CONFIRMATION", "task": "Bố trí thời gian nghỉ."}]
    route = [{"day": 1, "estimated_drive_minutes": 260, "routing_confidence": "ESTIMATE"},
             {"day": 2, "estimated_drive_minutes": 0, "routing_confidence": "UNKNOWN"},
             {"day": 3, "estimated_drive_minutes": 90, "routing_confidence": "LIVE", "interday_transfer_unknown": True}]
    rows = guest_pace_review(requirements, route)
    assert [r["road_minutes_estimate"] for r in rows] == [260, None, None]
    assert [r["long_road_day"] for r in rows] == [True, False, False]
    assert all(r["rest_schedule"] == "NEEDS_CONFIRMATION" for r in rows)
    operations = {"kind": "SUPPLIED_TOUR", "days": [
        {"day": 1, "transfer_segments": [
            {"modes": ["ROAD"], "duration_minutes": 180, "status": "ROAD_ESTIMATE_AVAILABLE"},
            {"modes": ["ROAD"], "duration_minutes": 300, "status": "CHOICE_OR_MODE_REQUIRED", "choice": True},
            {"modes": ["SEA"], "duration_minutes": None}]},
        {"day": 2, "transfer_segments": [{"modes": ["ROAD"], "duration_minutes": None}]}
    ]}
    partial = guest_pace_review(requirements, route, operations)
    assert [r["road_minutes_estimate"] for r in partial] == [180, None]
    assert partial[0]["coverage"] == "PARTIAL_ROAD_ESTIMATE"
    answer = guest_guidance_text({"pre_tour_brief": {"guest_requirements": requirements, "guest_pace_review": partial}})
    assert "180 phút ước tính" in answer and "chưa phải tổng thời gian di chuyển" in answer
    assert "chưa đủ dữ liệu thời lượng đường bộ" in answer
    assert "0 phút" not in answer.replace("180 phút", "")
    assert guest_pace_review([], route) == []
    assert guest_pace_review([{"code": "OLDER_GROUP"}], route) == []

def test_guest_accessibility_is_not_inferred_from_route_coordinates():
    from journey_operations import guest_accessibility_review, guest_guidance_text
    req = [{"code": "WHEELCHAIR_ACCESS", "status": "NEEDS_CONFIRMATION", "task": "Xác nhận lối vào."}]
    route = [{"day": 1, "places": ["Huế", "Đại Nội", "Đại Nội"], "routing_confidence": "LIVE"},
             {"day": 2, "places": []}]
    review = guest_accessibility_review(req, route)
    assert [p["label"] for p in review[0]["points"]] == ["Huế", "Đại Nội"]
    assert all(p["status"] == "ACCESS_UNCONFIRMED" for p in review[0]["points"])
    assert review[1]["points"] == []
    assert all(row["status"] == "REVIEW_REQUIRED" and len(row["checks"]) == 4 for row in review)
    operations = {"kind": "SUPPLIED_TOUR", "days": [{"day": 3, "places": ["Hội An"], "events": [
        {"source_mentions": [{"label": "Điểm chưa rõ", "resolved_name": None},
                             {"label": "Phố cổ Hội An", "resolved_name": "Phố cổ Hội An"}]}]}]}
    supplied = guest_accessibility_review(req, route, operations)
    assert supplied[0]["day"] == 3
    assert supplied[0]["points"][0] == {"label": "Điểm chưa rõ", "status": "IDENTITY_UNCONFIRMED"}
    assert supplied[0]["points"][1]["status"] == "ACCESS_UNCONFIRMED"
    assert guest_accessibility_review([{"code": "OLDER_GROUP"}], route) == []
    answer = guest_guidance_text({"pre_tour_brief": {"guest_requirements": req, "guest_accessibility_review": review}})
    assert "Ngày 1, cần kiểm tra khả năng tiếp cận: Huế, Đại Nội" in answer
    assert "Ngày 2, cần kiểm tra khả năng tiếp cận: chưa xác định điểm cụ thể" in answer
    assert "chưa có kết luận phù hợp" in answer


def test_micro_site_reference_is_dated_and_exact():
    import unicodedata
    from journey_engine.micro_site import micro_site_reference
    record = micro_site_reference(unicodedata.normalize("NFD", "  ĐẠI NỘI   HUẾ "))
    assert record["status"] == "REVIEW_REQUIRED"
    assert [r["as_of"] for r in record["references"]] == ["2019-09-12", "2020-09-09", "2025-09-21"]
    assert record["references"][0]["entry"] == ["Ngọ Môn"]
    assert record["references"][0]["exit"] == ["Hiển Nhơn"]
    assert set(record["references"][1]["exit"]) == {"Hòa Bình", "Hiển Nhơn"}
    assert record["references"][2]["entry"] == []
    assert all(r["url"].startswith("https://tuongtac.hue.gov.vn/") and r["locator"] for r in record["references"])
    assert all(record[k] is None for k in ("route", "distance_m", "duration_minutes", "opening_status", "wheelchair_access"))
    record["references"][0]["entry"].clear()
    assert micro_site_reference("Đại Nội Huế")["references"][0]["entry"] == ["Ngọ Môn"]
    for label in ("Huế", "Đại Nội Huế – Hội An", "Đại Nội Huế giả định", ""):
        unknown = micro_site_reference(label)
        assert unknown["status"] == "INSUFFICIENT_DATA"
        assert not unknown["references"] and unknown["route"] is None

def test_micro_site_answer_routes_only_explicit_internal_requests():
    from journey_engine.micro_site import micro_site_answer
    for query in ("Lập tuyến đi bộ trong Đại Nội Huế", "Tuyến tham quan bên trong Đại Nội thế nào?"):
        result = micro_site_answer(query)
        assert result["intent"] == "ROUTE"
        assert result["micro_site"]["status"] == "REVIEW_REQUIRED"
        assert "2020-09-09" in result["answer"]
        assert "Ngọ Môn" in result["answer"]
        assert "chưa đủ dữ liệu" in result["answer"].casefold()
        assert result["days"] == [] and result["places"] == []
        assert result["micro_site"]["route"] is None
    for query in ("Lịch sử Đại Nội Huế", "Tuyến từ Huế đến Hội An", "Lập tuyến đi bộ trong Đại Nội Huế và Hội An", "Ngày 2: Đại Nội Huế", "Tuyến tham quan trong khu du lịch khác"):
        assert micro_site_answer(query) is None


def test_micro_site_proposals_do_not_assert_live_route():
    from journey_engine.micro_site import micro_site_reference, micro_site_answer
    record = micro_site_reference("Đại Nội Huế")
    proposals = record["route_proposals"]
    assert [p["budget_minutes"] for p in proposals] == [[60, 60], [90, 120]]
    assert all(p["stops"][0] == "Ngọ Môn" and p["stops"][-1] == "Hiển Nhơn" for p in proposals)
    assert "Thế Miếu" not in proposals[0]["stops"] and "Thế Miếu" in proposals[1]["stops"]
    assert all(p["status"] == "EDITORIAL_REFERENCE_NOT_CONFIRMED"
               and p["budget_scope"] == "SOURCE_PROPOSAL_INCLUDES_RETURN_TO_PARKING"
               and p["distance_m"] is None and p["opening_status"] is None
               and p["wheelchair_access"] is None for p in proposals)
    assert record["route"] is None and record["duration_minutes"] is None
    answer = micro_site_answer("Lập tuyến đi bộ trong Đại Nội Huế")["answer"]
    assert "60 phút theo Vietnamdrive" in answer
    assert "90–120 phút theo Vietnamdrive" in answer
    assert "gồm thời gian trở lại bãi xe" in answer
    assert "chưa kiểm chứng lối nối" in answer
    proposals[0]["stops"].clear()
    assert micro_site_reference("Đại Nội Huế")["route_proposals"][0]["stops"]
    assert micro_site_reference("Huế")["route_proposals"] == []


def test_micro_site_budget_selects_only_full_reference_range():
    from journey_engine.micro_site import micro_site_answer, micro_site_reference
    base = "Lập tuyến đi bộ trong Đại Nội Huế"
    for suffix, minutes, preferred in (
        (" trong 30 phút", 30, None),
        (" trong 60 phút", 60, "hue-short-reference"),
        (" với 90 phút", 90, "hue-short-reference"),
        (" trong 1,5 giờ", 90, "hue-short-reference"),
        (" trong 2 tiếng", 120, "hue-extended-reference"),
    ):
        result = micro_site_answer(base + suffix)
        review = result["micro_site"]["budget_review"]
        assert review["available_minutes"] == minutes
        assert review["preferred_id"] == preferred
        assert result["micro_site"]["route"] is None
        assert result["micro_site"]["duration_minutes"] is None
        assert "chưa tự phân bổ phút" in result["answer"]
    partial = micro_site_answer(base + " trong 90 phút")["micro_site"]["budget_review"]
    assert partial["options"][1]["fit"] == "REFERENCE_RANGE_PARTIAL"
    assert micro_site_answer(base)["micro_site"]["budget_review"]["status"] == "BUDGET_NOT_STATED"
    assert micro_site_answer(base + " trong 0 phút") is None
    assert micro_site_answer(base + " trong 2 giờ và Hội An") is None
    assert all(p["source_date"] == "2025-05-04" for p in micro_site_reference("Đại Nội Huế")["route_proposals"])


def test_micro_guide_preparation_follows_selected_route():
    from journey_engine.micro_site import micro_site_answer, micro_guide_preparation
    base = "Lập tuyến đi bộ trong Đại Nội Huế"
    for minutes, expected in ((60, "hue-short-reference"), (120, "hue-extended-reference")):
        result = micro_site_answer(f"{base} trong {minutes} phút")
        record = result["micro_site"]
        selected = next(p for p in record["route_proposals"] if p["id"] == expected)
        preparation = selected["guide_preparation"]
        assert [row["stop"] for row in preparation] == selected["stops"]
        assert all(row["topics"] and row["status"] == "RESEARCH_REQUIRED" for row in preparation)
        assert all(row[key] is None for row in preparation
                   for key in ("script", "dwell_minutes", "walking_minutes", "distance_m"))
        answer = result["answer"].split("Chủ đề chuẩn bị thuyết minh theo tuyến ưu tiên")[1]
        assert ("Thế Miếu" in answer) == (minutes == 120)
        assert "Chưa có bài thuyết minh đã duyệt" in answer
    assert "Chủ đề chuẩn bị thuyết minh theo tuyến ưu tiên" not in micro_site_answer(base + " trong 30 phút")["answer"]
    unknown = micro_guide_preparation("Điểm khác", {"stops": ["Công trình mẫu"]})
    assert unknown[0]["status"] == "RESEARCH_REQUIRED" and unknown[0]["script"] is None


def test_micro_guide_reference_facts_are_scoped_to_exact_stops():
    from journey_engine.micro_site import micro_site_answer, micro_guide_preparation
    base = "Lập tuyến đi bộ trong Đại Nội Huế"
    for minutes in (60, 120):
        result = micro_site_answer(f"{base} trong {minutes} phút")
        record = result["micro_site"]
        chosen = next(p for p in record["route_proposals"] if p["id"] == record["budget_review"]["preferred_id"])
        rows = {row["stop"]: row for row in chosen["guide_preparation"]}
        assert "1833" in rows["Ngọ Môn"]["reference_facts"][0]["text"]
        assert "1805" in rows["Điện Thái Hòa"]["reference_facts"][0]["text"]
        assert ("Thế Miếu" in rows) == (minutes == 120)
        assert not rows["Hồ Thái Dịch và sân Đại Triều"]["reference_facts"]
        assert all(fact["status"] == "REVIEWED_HISTORICAL_REFERENCE" and fact["url"].startswith("https://")
                   and fact["locator"] for row in rows.values() for fact in row["reference_facts"])
        assert all(row["status"] == "RESEARCH_REQUIRED" and row["script"] is None for row in rows.values())
        assert "Tư liệu lịch sử tham khảo:" in result["answer"]
    assert not micro_guide_preparation("Điểm khác", {"stops": ["Ngọ Môn"]})[0]["reference_facts"]
    assert not micro_guide_preparation("Đại Nội Huế", {"stops": ["Ngọ Môn khác"]})[0]["reference_facts"]


def test_micro_site_budget_reserves_explicit_additional_time():
    from journey_engine.micro_site import micro_site_answer
    base = "Lập tuyến đi bộ trong Đại Nội Huế"
    for minutes, reserve, purpose, preferred, unallocated in (
        (120, 15, "nghỉ", "hue-short-reference", 45),
        (150, 20, "thuyết minh", "hue-extended-reference", 10),
        (90, 30, "tập trung đoàn", "hue-short-reference", 0),
        (60, 15, "nghỉ", None, None),
        (60, 60, "nghỉ", None, None),
    ):
        result = micro_site_answer(f"{base} trong {minutes} phút, dành thêm {reserve} phút {purpose}")
        record = result["micro_site"]
        review = record["budget_review"]
        assert review["available_minutes"] == minutes
        assert review["additional_reserve_minutes"] == reserve
        assert review["additional_reserve_purpose"] == purpose
        assert review["reference_budget_minutes"] == minutes - reserve
        assert review["preferred_id"] == preferred
        assert review["unallocated_minutes"] == unallocated
        assert record["route"] is None and record["duration_minutes"] is None
        assert f"Dành riêng thêm {reserve} phút" in result["answer"]
        if preferred:
            assert "không phải thời gian nghỉ được bảo đảm" in result["answer"]
        else:
            assert "Chưa có tuyến tham khảo nào" in result["answer"]
    assert micro_site_answer(base + " trong 60 phút, dành thêm 61 phút nghỉ") is None
    assert micro_site_answer(base + " dành thêm 15 phút nghỉ") is None
    assert micro_site_answer(base + " trong 60 phút, dành thêm 0 phút nghỉ") is None
    plain = micro_site_answer(base + " trong 2 giờ")["micro_site"]["budget_review"]
    assert plain["preferred_id"] == "hue-extended-reference"
    assert plain["additional_reserve_minutes"] == 0 and plain["unallocated_minutes"] == 0


def test_micro_amenity_review_keeps_dated_evidence_separate():
    from journey_engine.micro_site import micro_site_reference, micro_site_answer, micro_amenity_review
    record = micro_site_reference("Đại Nội Huế")
    rows = {row["kind"]: row for row in record["amenity_review"]}
    assert set(rows) == {"PARKING", "TOILET", "REST", "ACCESSIBILITY", "INTERNAL_TRANSPORT"}
    ref = rows["PARKING"]["references"][0]
    assert ref["label"] == "Eo Bầu Nam Thắng"
    assert ref["as_of"] == "2025-07-30" and ref["locator"]
    assert ref["status"] == "DATED_OPERATOR_REFERENCE"
    assert ref["current_availability"] is None and ref["distance_m"] is None
    assert ref["wheelchair_access"] is None
    assert all(row["current_availability"] is None and row["status"] == "REVIEW_REQUIRED"
               for row in rows.values())
    assert all(not row["references"] for kind, row in rows.items() if kind != "PARKING")
    assert all(not row["references"] for row in micro_amenity_review("Huế"))
    assert all(not row["references"] for row in micro_site_reference("Điểm khác")["amenity_review"])
    ref["label"] = "changed"
    assert micro_amenity_review("Đại Nội Huế")[0]["references"][0]["label"] == "Eo Bầu Nam Thắng"
    answer = micro_site_answer("Lập tuyến đi bộ trong Đại Nội Huế")["answer"]
    assert "Tiện ích cần xác nhận" in answer and "30/07/2025" in answer
    assert "chưa xác nhận tình trạng hiện hành" in answer


def test_micro_site_generic_recognition_preserves_identity():
    from journey_engine.micro_site import micro_site_answer, resolve_micro_site
    result = micro_site_answer("Lập tuyến đi bộ trong Phố cổ Hội An trong 90 phút")
    assert result is not None
    record = result["micro_site"]
    assert record["entity_id"] == "rec:a88e364283ff0feb5bd6"
    assert record["status"] == "INSUFFICIENT_DATA"
    assert record["budget_review"]["available_minutes"] == 90
    assert not record["route_proposals"] and not record["references"]
    assert record["route"] is None and record["distance_m"] is None
    assert all(not row["references"] for row in record["amenity_review"])
    assert "Chưa có hồ sơ tuyến tham quan nội điểm" in result["answer"]
    assert "Ngọ Môn" not in result["answer"] and "Eo Bầu Nam Thắng" not in result["answer"]
    assert "Hội An" in result["predicted_questions"][0]
    for query in ("Lập tuyến đi bộ trong Huế", "Lập tuyến đi bộ trong Phố cổ Hội An và Đại Nội Huế",
                  "Lập tuyến đi bộ trong Phố cổ Hội An giả định", "Lập tuyến đi bộ trong Nguyễn Du"):
        assert micro_site_answer(query) is None
    assert resolve_micro_site("Đại Nội")["name"] == "Đại Nội Huế"


def test_micro_site_generic_recognition_rejects_ambiguous_or_partial_entities(monkeypatch):
    import knowledge_recognition
    from journey_engine.micro_site import resolve_micro_site
    entity = {"name": "Điểm mẫu", "entity_id": "test:site", "entity_type": "LANDMARK",
              "is_geographic": True, "recognition_status": "NAME_REFERENCE"}
    base = {"entities": [entity], "mention_spans": [{"entity_id": "test:site", "start": 0, "end": 2}],
            "ambiguities": [], "unresolved_specific": []}
    monkeypatch.setattr(knowledge_recognition, "recognize", lambda _: base)
    assert resolve_micro_site("Điểm mẫu") == {"name": "Điểm mẫu", "entity_id": "test:site"}
    assert resolve_micro_site("Điểm mẫu khác") is None
    for overrides in ({"ambiguities": [{"mention": "Điểm mẫu"}]},
                      {"unresolved_specific": ["bảo tàng"]},
                      {"entities": [{**entity, "entity_type": "PROVINCE"}]},
                      {"entities": [{**entity, "recognition_status": "PENDING_OFFICIAL_RECONCILIATION"}]}):
        monkeypatch.setattr(knowledge_recognition, "recognize", lambda _, o=overrides: {**base, **o})
        assert resolve_micro_site("Điểm mẫu") is None


def test_micro_site_batch_review_queue_deduplicates_exact_sites_without_publication():
    from journey_engine.micro_site_review import build_review_queue, REVIEW_FIELDS
    report = build_review_queue(["Đại Nội", "Đại Nội Huế", "Phố cổ Hội An",
                                 "Phố cổ Hội An", "Huế", "Nguyễn Du"])
    assert report["site_count"] == 2
    assert report["task_count"] == 2 * len(REVIEW_FIELDS)
    assert report["unresolved_labels"] == ["Huế", "Nguyễn Du"]
    assert len({task["task_key"] for task in report["tasks"]}) == report["task_count"]
    assert all(task["status"] == task["publication_policy"] == "REVIEW_REQUIRED"
               for task in report["tasks"])
    assert all(task["preferred_sources"] and task["required_evidence"] for task in report["tasks"])
    assert all("value" not in task and "sources" not in task for task in report["tasks"])
    assert {task["entity_id"] for task in report["tasks"]} == {None, "rec:a88e364283ff0feb5bd6"}
    assert build_review_queue(["Huế"])["tasks"] == []


def test_micro_site_batch_review_queue_preserves_same_name_distinct_identity(monkeypatch):
    import journey_engine.micro_site_review as review
    identities = {
        "Điểm mẫu A": {"name": "Điểm mẫu", "entity_id": "test:a"},
        "Điểm mẫu B": {"name": "Điểm mẫu", "entity_id": "test:b"},
        "Bí danh A": {"name": "Điểm mẫu", "entity_id": "test:a"},
    }
    monkeypatch.setattr(review, "resolve_micro_site", lambda label: identities.get(label))
    report = review.build_review_queue(["Điểm mẫu A", "Điểm mẫu B", "Bí danh A", "Điểm mẫu"])
    assert report["site_count"] == 2
    assert report["task_count"] == 16
    assert report["unresolved_labels"] == ["Điểm mẫu"]
    assert {task["site_key"] for task in report["tasks"]} == {"test:a", "test:b"}
    assert len({task["task_key"] for task in report["tasks"]}) == 16


def test_multimodal_explicit_service_mentions_and_mobility_aids():
    from journey_operations import modes, events, transfer_segments
    assert modes("08:00 Khách cần xe lăn") == []
    assert modes("Tham quan đèo Hải Vân") == []
    assert modes("Đạp xe đạp tham quan") == []
    assert modes("Xe đưa khách qua đèo Hải Vân") == ["ROAD"]
    assert modes("Tàu SE3") == ["RAIL"]
    assert modes("Bay VN1641") == ["AIR"]
    assert modes("Tàu cao tốc") == ["SEA"]
    assert modes("Tàu chưa rõ loại") == []
    assert set(modes("Tàu SE3, xe đón đoàn")) == {"RAIL", "ROAD"}
    assert transfer_segments(events("08:00 Khách cần xe lăn"), []) == []
    assert transfer_segments(events("08:00 Tham quan đèo Hải Vân"), []) == []
    rows = events("07:10–08:40: Bay VN1641\n13:00–13:45: Tàu cao tốc")
    legs = transfer_segments(rows, [])
    assert [leg["modes"] for leg in legs] == [["AIR"], ["SEA"]]
    assert all(leg["duration_minutes"] is None and leg["distance_km"] is None for leg in legs)
    assert all(leg["status"] == "ENDPOINTS_REQUIRED" for leg in legs)


def test_multimodal_consecutive_clauses_keep_shared_event_window():
    from journey_operations import events, transfer_segments
    activity = "Xe từ Hà Nội đến Nội Bài, sau đó bay VN1641 từ Nội Bài đến Chu Lai, rồi tàu cao tốc từ Sa Kỳ đến Lý Sơn"
    rows = events("07:00–14:00: " + activity)
    legs = transfer_segments(rows, [])
    assert [leg["modes"] for leg in legs] == [["ROAD"], ["AIR"], ["SEA"]]
    assert [leg["segment_index"] for leg in legs] == [0, 1, 2]
    assert all(leg["event_index"] == 0 and leg["source_activity"] == activity for leg in legs)
    assert all(leg["time_scope"] == "SHARED_EVENT_WINDOW" for leg in legs)
    assert all(leg["start"] == "07:00" and leg["end"] == "14:00" for leg in legs)
    assert all(leg["duration_minutes"] is None and leg["distance_km"] is None for leg in legs)
    assert all(leg["origin"] is None and leg["destination"] is None for leg in legs)
    options = transfer_segments(events("08:00: Đi xe hoặc tàu cao tốc, sau đó tham quan"), [])
    assert len(options) == 1 and options[0]["choice"]
    assert options[0]["status"] == "CHOICE_OR_MODE_REQUIRED"
    unresolved = transfer_segments(events("08:00: Xe đón đoàn, sau đó nghỉ ngơi"), [])
    assert len(unresolved) == 1 and unresolved[0]["source_text"] == "Xe đón đoàn, sau đó nghỉ ngơi"
    single = transfer_segments(events("08:00: Tàu SE3"), [])
    assert single[0]["time_scope"] == "EVENT_WINDOW"


def test_multimodal_continuity_reviews_adjacent_endpoints():
    from journey_operations import transfer_continuity, transfer_segments, events
    places = [{"name": name} for name in ("Hà Nội", "Nội Bài", "Chu Lai", "Sa Kỳ", "Lý Sơn")]
    activity = "Xe từ Hà Nội đến Nội Bài, sau đó bay VN1641 từ Nội Bài đến Chu Lai, rồi tàu cao tốc từ Sa Kỳ đến Lý Sơn"
    legs = transfer_segments(events("07:00–14:00: " + activity), places)
    assert len(legs) == 3
    review = transfer_continuity(legs)
    assert [row["status"] for row in review] == ["ENDPOINT_LABEL_MATCH", "CONNECTION_REVIEW"]
    assert review[1]["previous_destination"] == "Chu Lai" and review[1]["next_origin"] == "Sa Kỳ"
    assert all(row["connection_mode"] is None and row["distance_km"] is None
               and row["duration_minutes"] is None for row in review)
    unknown = {**legs[1], "origin": None, "status": "ENDPOINTS_REQUIRED"}
    assert [r["status"] for r in transfer_continuity([legs[0], unknown, legs[2]])] == ["ENDPOINTS_REVIEW", "ENDPOINTS_REVIEW"]
    optional = {**legs[1], "choice": True}
    assert [r["status"] for r in transfer_continuity([legs[0], optional, legs[2]])] == ["CHOICE_REVIEW", "CHOICE_REVIEW"]
    assert transfer_continuity([]) == [] and transfer_continuity(legs[:1]) == []
    raw = "Ngày 1\n07:00–14:00: " + activity
    result = review_schedule(raw, [{"day": 1, "text": raw.split("\n", 1)[1], "places": places}])
    assert result["days"][0]["transfer_continuity"] == review
    warnings = [i["message"] for i in result["issues"] if i["code"] == "TRANSFER_CONNECTION_REVIEW"]
    assert len(warnings) == 1 and "Chu Lai" in warnings[0] and "Sa Kỳ" in warnings[0]
    assert "chưa khẳng định chương trình thiếu chặng" in warnings[0]
    assert warnings[0] in guide_decision_answer({"operations": result})


def test_multimodal_transfer_time_review_uses_only_independent_windows():
    from journey_operations import transfer_segments, transfer_time_review, events
    activity = "07:10–08:40: Bay VN1641\n13:00–13:45: Tàu cao tốc"
    legs = transfer_segments(events(activity), [])
    assert len(legs) == 2
    review = transfer_time_review(legs)[0]
    assert review["window_gap_minutes"] == 260
    assert review["status"] == "WINDOW_GAP_ONLY"
    assert review["required_transfer_minutes"] is None
    assert review["check_in_deadline"] is None and review["feasibility"] == "UNCONFIRMED"
    for next_leg, status, gap in (
        ({**legs[1], "start": "08:30"}, "OVERLAPPING_WINDOWS", -10),
        ({**legs[1], "start": "08:40"}, "NO_WINDOW_GAP", 0),
        ({**legs[1], "start": None}, "TIME_REQUIRED", None),
        ({**legs[1], "choice": True}, "CHOICE_REVIEW", None),
        ({**legs[1], "time_scope": "SHARED_EVENT_WINDOW"}, "SHARED_OR_UNCLEAR_WINDOW", None),
        ({**legs[1], "start": "23:30", "end": "01:00"}, "DATE_OR_TIME_RANGE_REVIEW", None),
        ({**legs[1], "event_index": legs[0]["event_index"]}, "SHARED_OR_UNCLEAR_WINDOW", None),
    ):
        row = transfer_time_review([legs[0], next_leg])[0]
        assert (row["status"], row["window_gap_minutes"]) == (status, gap)
        assert row["feasibility"] == "UNCONFIRMED"
    shared = transfer_segments(events("07:00–14:00: Xe đón đoàn, sau đó bay VN1641"), [])
    assert transfer_time_review(shared)[0]["window_gap_minutes"] is None
    raw = "Ngày 1\n" + activity
    result = review_schedule(raw, [{"day": 1, "text": activity, "places": []}])
    assert result["days"][0]["transfer_time_review"] == [review]
    warning = next(i["message"] for i in result["issues"] if i["code"] == "TRANSFER_TIME_REVIEW")
    assert "260 phút" in warning and "chưa kết luận kịp chuyến" in warning
    assert warning in guide_decision_answer({"operations": result})


def test_multimodal_transfer_rejects_facility_alias_and_ambiguous_endpoints():
    from journey_operations import transfer_segments, transfer_continuity, events
    city = {"name": "Đà Nẵng", "lat": 16.05, "lon": 108.2}
    other = {"name": "Hội An", "lat": 15.88, "lon": 108.33}
    calls = []
    def provider(key):
        calls.append(key)
        return {"ok": False}
    for phrase in ("Xe từ sân bay Đà Nẵng đến Hội An",
                   "Xe từ sân bay quốc tế Đà Nẵng đến Hội An",
                   "Xe từ ga đường sắt Đà Nẵng đến Hội An"):
        legs = transfer_segments(events("08:00: " + phrase), [city, other], provider)
        assert len(legs) == 1 and legs[0]["origin"] is None
        assert legs[0]["status"] == "ENDPOINTS_REQUIRED"
    for places in ([city, {**city, "lat": 16.1}, other],
                   [{**city, "resolution_status": "AMBIGUOUS"}, other]):
        leg = transfer_segments(events("08:00: Xe từ Đà Nẵng đến Hội An"), places, provider)[0]
        assert leg["status"] == "ENDPOINTS_REQUIRED"
    for flag in ({"route_ready": False}, {"resolution_status": "COORDINATES_REQUIRED"}):
        leg = transfer_segments(events("08:00: Xe từ Đà Nẵng đến Hội An"), [{**city, **flag}, other], provider)[0]
        assert leg["status"] == "COORDINATES_REQUIRED"
    assert not calls
    # Synthetic coordinates and IDs exercise the facility contract, not real-world data.
    airport = {"name": "Sân bay Đà Nẵng", "entity_id": "qa:airport",
               "lat": 16.0, "lon": 108.0, "route_ready": True}
    leg = transfer_segments(events("08:00: Xe từ Sân bay Đà Nẵng đến Hội An"),
                            [airport, city, other], provider)[0]
    assert leg["origin"] == airport["name"]
    assert leg["origin_entity_id"] == "qa:airport"
    assert calls == ["108.0,16.0;108.33,15.88"]
    prev = {**leg, "destination": "Điểm mẫu", "destination_entity_id": "qa:a"}
    nxt = {**leg, "origin": "Điểm mẫu", "origin_entity_id": "qa:b"}
    assert transfer_continuity([prev, nxt])[0]["status"] == "CONNECTION_REVIEW"


def test_multimodal_facility_descriptor_is_not_a_vehicle():
    from journey_operations import modes, transfer_segments, events
    for label in ("ga đường sắt", "ga tàu hỏa", "nhà ga tàu lửa",
                  "bến tàu cao tốc", "bến phà", "bến xe", "ga cáp treo"):
        assert modes(label) == []
        assert modes("Xe đón khách tại " + label) == ["ROAD"]
    assert modes("Xe đưa khách đến ga đường sắt, sau đó đi tàu SE3") == ["RAIL", "ROAD"]
    assert modes("Đến bến tàu cao tốc, sau đó đi tàu cao tốc") == ["SEA"]
    assert modes("Đi cáp treo từ ga cáp treo") == ["CABLE"]
    assert modes("Đi xe từ bến xe") == ["ROAD"]
    for label in ("sân bay Đà Nẵng", "sân bay Hà Nội", "sân bay quốc tế Đà Nẵng"):
        assert modes(label) == []
        assert modes("Xe đón khách tại " + label) == ["ROAD"]
    assert modes("Bay Đà Nẵng – Hà Nội") == ["AIR"]
    assert modes("Bay VN1641 từ sân bay Nội Bài") == ["AIR"]
    assert modes("Xe đến sân bay Đà Nẵng, sau đó bay VN1641") == ["AIR", "ROAD"]
    assert transfer_segments(events("08:00: Đến bến tàu cao tốc"), []) == []
    legs = transfer_segments(events("08:00: Xe đưa khách đến ga đường sắt"), [])
    assert len(legs) == 1 and legs[0]["modes"] == ["ROAD"]
    assert legs[0]["status"] == "ENDPOINTS_REQUIRED"

def test_transport_site_inventory_preserves_candidate_identity():
    from journey_engine.transport_site_review import inventory_from_candidates, facility_type_hint, FIELDS
    def row(cid, name, **extra):
        return {"candidate_id": cid, "canonical_name_candidate": name, "source_files": ["qa.json"], **extra}
    rows = [row("qa:a", "Sân bay Mẫu"), row("qa:b", "Sân bay Mẫu"),
            row("qa:c", "Ga đường sắt Mẫu"), row("qa:d", "Bến tàu Mẫu"),
            row("qa:e", "Bến xe Mẫu"), row("qa:a", "Sân bay Mẫu"),
            row("qa:f", "Cảng Mẫu", identity_resolution_status="HOLD_MISMATCH"),
            row("qa:g", "Cảng Mẫu A"), row("qa:g", "Cảng Mẫu B"),
            row("qa:h", "Đà Nẵng"), row("qa:i", "Bảo tàng Mẫu")]
    report = inventory_from_candidates(rows)
    assert report["site_count"] == 5
    assert report["task_count"] == 5 * len(FIELDS)
    assert {s["candidate_id"] for s in report["sites"]} == {"qa:a","qa:b","qa:c","qa:d","qa:e"}
    assert all(s["entity_id"] is None and s["lat"] is None and s["lon"] is None
               and s["route_ready"] is False for s in report["sites"])
    assert len({t["task_key"] for t in report["tasks"]}) == report["task_count"]
    assert all(t["publication_policy"] == "REVIEW_REQUIRED" and t["required_evidence"] for t in report["tasks"])
    assert {e["reason"] for e in report["excluded"]} == {"EXISTING_HOLD", "CONFLICTING_CANDIDATE"}
    assert facility_type_hint("Sân bay quốc tế Mẫu") == "AIRPORT"
    assert facility_type_hint("Cảng hàng không Mẫu") == "AIRPORT"
    assert facility_type_hint("Bến phà Mẫu") == "WATER_TERMINAL"
    assert facility_type_hint("Thành phố Mẫu") is None
    assert facility_type_hint("Sân bay") is None
    assert report["policy"] == "READ_ONLY_NO_ROUTING_OR_PUBLICATION"
