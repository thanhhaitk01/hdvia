"""Dated source-review references, not current operating-status evidence.

Retain manually inspected primary-publisher reports as exact-scope research
leads. A launch report cannot verify today's timetable or availability.
No network, no warehouse promotion, no provider or publication authority.
"""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

_ROWS=(
    {"reference_id":"dn-bangkok-air-route-launch-20261201",
     "entity_id":"dst:da-nang","domains":("CURRENT","SERVICE"),
     "event_date":"2026-12-01","reviewed_on":"2026-12-13",
     "source_urls":(
        "https://caa.gov.vn/Pages/Print.aspx?NewsId=20261201164102865",
        "https://danangfantasticity.com/en/tin-tuc/da-nang-don-chuyen-bay-cua-thai-airways-mo-rong-ket-noi-voi-cac-thi-truong-xa-qua-bangkok"),
     "source_families":("VIETNAM_CIVIL_AVIATION_AUTHORITY","DANANG_TOURISM_AUTHORITY"),
     "evidence_kind":"DATED_LAUNCH_REPORT",
     "reference_summary":"Hai cơ quan công bố việc khai trương tuyến Bangkok–Đà Nẵng của Thai Airways ngày 01/12/2026.",
     "user_note":"Thông tin thay đổi đã được công bố ngày 01/12/2026: Thai Airways khai trương đường bay Bangkok – Đà Nẵng. Đây là thông tin về ngày khai trương; chưa xác nhận lịch bay hoặc tình trạng khai thác hiện tại.",
     "review_state":"HOLD_CURRENT_OPERATION_RECHECK"},

    {
     "domains": [
          "CURRENT",
          "SERVICE",
          "PRICE"
     ],
     "event_date": "2026-08-10",
     "reviewed_on": "2026-12-14",
     "source_urls": [
          "https://static3.luatvietnam.vn/uploaded/vietlawfile/2026/08/17/98_2026_nq_hdnd_110917.pdf",
          "https://cttdt.danangportal.gov.vn/vi/web/dng/w/tu-10-8-ap-dung-muc-phi-tham-quan-20000-40000-dong-tai-cac-cong-trinh-van-hoa-tren-dia-ban-da-nang",
          "https://thuvienphapluat.vn/van-ban/Thue-Phi-Le-Phi/Nghi-quyet-98-2026-NQ-HDND-sua-doi-Nghi-quyet-02-2026-NQ-HDND-Da-Nang-720271.aspx",
          "https://danang.gov.vn/en/web/dng/w/nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-tu-thang-8-2026",
          "https://banthach.danang.gov.vn/tin-tuc-su-kien/mot-so-quy-dinh-duoc-duoc-thanh-pho-ban-hanh-trong-quy-i-nam-2026-331516"
     ],
     "source_families": [
          "LEGAL_TEXT_REPUBLICATION",
          "DANANG_GOVERNMENT"
     ],
     "evidence_kind": "DATED_AMENDING_LEGISLATION_REVIEW",
     "review_state": "HOLD_PRIMARY_TEXT_AND_OPERATOR_RECHECK",
     "legal_reference": "98/2026/NQ-HĐND",
     "amends": "02/2026/NQ-HĐND",
     "issued_on": "2026-07-31",
     "effective_from": "2026-08-10",
     "primary_full_text_retrieved": False,
     "signed_copy_reviewed": True,
     "signed_copy_url": "https://static3.luatvietnam.vn/uploaded/vietlawfile/2026/08/17/98_2026_nq_hdnd_110917.pdf",
     "signed_copy_review_scope": "Visual review of PDF pages 2–3 (rate table and effective date); copy hosted by legal publisher; signature cryptographic verification not performed.",
     "source_review_scope": "Rate table and effective date checked against reproduced signed copy; municipal announcement indexed; original official legal database and subsequent amendments/operator status not confirmed.",
     "user_note": "Có văn bản điều chỉnh phí tham quan hiệu lực từ 10/08/2026; cần đối chiếu văn bản chính thức hiện hành và đơn vị vận hành trước khi xác nhận giá vé.",
     "reference_id": "danang-98-2026-hoi-an-destination-lead",
     "entity_id": "dst:hoi-an",
     "regulated_subject": "Đô thị cổ Hội An",
     "scope_relation": "HERITAGE_PROPERTY_WITHIN_DESTINATION",
     "observed_rate_vnd": 20000,
     "rate_unit": "PER_PERSON_PER_CULTURAL_WORK",
     "reference_summary": "Bản nội dung Nghị quyết 98 ghi mức phí từng công trình văn hóa thuộc Đô thị cổ Hội An; không phải phí toàn thành phố hay giá gói vé."
},
    {
     "domains": [
          "CURRENT",
          "SERVICE",
          "PRICE"
     ],
     "event_date": "2026-08-10",
     "reviewed_on": "2026-12-14",
     "source_urls": [
          "https://static3.luatvietnam.vn/uploaded/vietlawfile/2026/08/17/98_2026_nq_hdnd_110917.pdf",
          "https://cttdt.danangportal.gov.vn/vi/web/dng/w/tu-10-8-ap-dung-muc-phi-tham-quan-20000-40000-dong-tai-cac-cong-trinh-van-hoa-tren-dia-ban-da-nang",
          "https://thuvienphapluat.vn/van-ban/Thue-Phi-Le-Phi/Nghi-quyet-98-2026-NQ-HDND-sua-doi-Nghi-quyet-02-2026-NQ-HDND-Da-Nang-720271.aspx",
          "https://danang.gov.vn/en/web/dng/w/nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-tu-thang-8-2026",
          "https://banthach.danang.gov.vn/tin-tuc-su-kien/mot-so-quy-dinh-duoc-duoc-thanh-pho-ban-hanh-trong-quy-i-nam-2026-331516"
     ],
     "source_families": [
          "LEGAL_TEXT_REPUBLICATION",
          "DANANG_GOVERNMENT"
     ],
     "evidence_kind": "DATED_AMENDING_LEGISLATION_REVIEW",
     "review_state": "HOLD_PRIMARY_TEXT_AND_OPERATOR_RECHECK",
     "legal_reference": "98/2026/NQ-HĐND",
     "amends": "02/2026/NQ-HĐND",
     "issued_on": "2026-07-31",
     "effective_from": "2026-08-10",
     "primary_full_text_retrieved": False,
     "signed_copy_reviewed": True,
     "signed_copy_url": "https://static3.luatvietnam.vn/uploaded/vietlawfile/2026/08/17/98_2026_nq_hdnd_110917.pdf",
     "signed_copy_review_scope": "Visual review of PDF pages 2–3 (rate table and effective date); copy hosted by legal publisher; signature cryptographic verification not performed.",
     "source_review_scope": "Rate table and effective date checked against reproduced signed copy; municipal announcement indexed; original official legal database and subsequent amendments/operator status not confirmed.",
     "user_note": "Có văn bản điều chỉnh phí tham quan hiệu lực từ 10/08/2026; cần đối chiếu văn bản chính thức hiện hành và đơn vị vận hành trước khi xác nhận giá vé.",
     "reference_id": "danang-98-2026-hoi-an-property",
     "entity_id": "rec:a88e364283ff0feb5bd6",
     "regulated_subject": "Đô thị cổ Hội An",
     "scope_relation": "NAMED_HERITAGE_PROPERTY_REVIEW_LEAD",
     "observed_rate_vnd": 20000,
     "rate_unit": "PER_PERSON_PER_CULTURAL_WORK",
     "reference_summary": "Mức phí từng công trình theo khoản 1 Điều 2 của nghị quyết sửa đổi; không suy ra số điểm trong một gói vé."
},
    {
     "domains": [
          "CURRENT",
          "SERVICE",
          "PRICE"
     ],
     "event_date": "2026-08-10",
     "reviewed_on": "2026-12-14",
     "source_urls": [
          "https://static3.luatvietnam.vn/uploaded/vietlawfile/2026/08/17/98_2026_nq_hdnd_110917.pdf",
          "https://cttdt.danangportal.gov.vn/vi/web/dng/w/tu-10-8-ap-dung-muc-phi-tham-quan-20000-40000-dong-tai-cac-cong-trinh-van-hoa-tren-dia-ban-da-nang",
          "https://thuvienphapluat.vn/van-ban/Thue-Phi-Le-Phi/Nghi-quyet-98-2026-NQ-HDND-sua-doi-Nghi-quyet-02-2026-NQ-HDND-Da-Nang-720271.aspx",
          "https://danang.gov.vn/en/web/dng/w/nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-tu-thang-8-2026",
          "https://banthach.danang.gov.vn/tin-tuc-su-kien/mot-so-quy-dinh-duoc-duoc-thanh-pho-ban-hanh-trong-quy-i-nam-2026-331516"
     ],
     "source_families": [
          "LEGAL_TEXT_REPUBLICATION",
          "DANANG_GOVERNMENT"
     ],
     "evidence_kind": "DATED_AMENDING_LEGISLATION_REVIEW",
     "review_state": "HOLD_PRIMARY_TEXT_AND_OPERATOR_RECHECK",
     "legal_reference": "98/2026/NQ-HĐND",
     "amends": "02/2026/NQ-HĐND",
     "issued_on": "2026-07-31",
     "effective_from": "2026-08-10",
     "primary_full_text_retrieved": False,
     "signed_copy_reviewed": True,
     "signed_copy_url": "https://static3.luatvietnam.vn/uploaded/vietlawfile/2026/08/17/98_2026_nq_hdnd_110917.pdf",
     "signed_copy_review_scope": "Visual review of PDF pages 2–3 (rate table and effective date); copy hosted by legal publisher; signature cryptographic verification not performed.",
     "source_review_scope": "Rate table and effective date checked against reproduced signed copy; municipal announcement indexed; original official legal database and subsequent amendments/operator status not confirmed.",
     "user_note": "Có văn bản điều chỉnh phí tham quan hiệu lực từ 10/08/2026; cần đối chiếu văn bản chính thức hiện hành và đơn vị vận hành trước khi xác nhận giá vé.",
     "reference_id": "danang-98-2026-my-son",
     "entity_id": "dst:my-son",
     "regulated_subject": "Khu đền tháp Mỹ Sơn",
     "scope_relation": "NAMED_HERITAGE_PROPERTY_REVIEW_LEAD",
     "observed_rate_vnd": 40000,
     "rate_unit": "PER_PERSON_PER_VISIT",
     "reference_summary": "Mức phí trong văn bản sửa đổi áp dụng cho khu đền tháp Mỹ Sơn; không suy ra tổng chi phí dịch vụ, xe điện hoặc gói tham quan."
},
)

def research_references(entity_id, domain, *, today=None):
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    result=[]
    for row in _ROWS:
        if row["entity_id"]!=entity_id or domain not in row["domains"]:
            continue
        if not date.fromisoformat(row["reviewed_on"])<=today:
            continue
        result.append({**row,"domains":list(row["domains"]),
            "source_urls":list(row["source_urls"]),"source_families":list(row["source_families"]),
            "current_operation_verified":False,"independence_verified":False,
            "automatic_collection":False,"publication_authorized":False,
            "requires_current_operator_check":True})
    return result

def is_recent_change_request(question, place_name):
    """Only an exact, generic update request for the named place."""
    place = " ".join(str(place_name or "").casefold().split())
    if not place:
        return False
    q = " ".join(str(question or "").casefold().strip(" ?.!").split())
    place = re.escape(place)
    kinds = r"(?:có gì mới|có thay đổi gì gần đây|có thông tin mới gì|có điểm mới, dịch vụ mới, quy định mới hoặc thay đổi vận hành nào cần cập nhật)"
    return bool(re.fullmatch(
        rf"(?:thông tin nào về {place} (?:đã )?thay đổi gần đây(?: và cần (?:cập nhật|xác minh lại))?|"
        rf"(?:tại )?{place},? {kinds})",
        q,
    ))


def recent_change_references(question, entity_id, *, today=None):
    """Only generic recent-change questions, never specific live status."""
    today = today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    place_name = {"dst:da-nang": "Đà Nẵng"}.get(entity_id)
    if not is_recent_change_request(question, place_name):
        return []
    return [r for r in research_references(entity_id, "CURRENT", today=today)
            if timedelta(0) <= today - date.fromisoformat(r["event_date"]) <= timedelta(days=30)]
