"""Independent synthetic answer contract, not a factual or editorial score.

Expected markers and routes come from fixed QA scenarios, not HDVIA's own
self-evaluator, retrieval plan, or answer quality flags. No imported facts.
"""
import re

from qa.guide_scenario_review import digest, inventory

VERSION = "guide-training-v1"
PHASES = ("empty", "reviewed", "withdrawn")
FAILURE_CODES = frozenset({
    "EXACT_FIXTURE_SCOPE", "VISIBLE_DELIVERY_CONTRACT", "EXACT_ANSWER_NOT_VERIFIED",
    "ESTIMATE_SCOPE", "UNSUPPORTED_CONCLUSIVE_STATUS", "GENERAL_CULTURE_SUBSTITUTED",
    "FOREIGN_LANGUAGE_HOLD_NOT_UP_FRONT", "AUDIENCE_NOT_ADDRESSED",
    "WITHDRAWN_TEMPORAL_SCOPE_REPLACED", "UNSUPPORTED_PRICE_OR_HOURS", "ANSWER_EXECUTION_FAILED",
})

CASES=("I01","I02","R01","R02","G01","G02","O01","O02","E01","E02","S01","S02")
MARKERS={
    "I01":{"ms_history","ms_other_year","ha_culture"},
    "R01":{"ha_arch","hue_arch"},
    "R02":{"ms_history","ms_other_year"},
    "G01":{"ms_history","ms_other_year","ms_culture"},
    "G02":{"ms_history","ms_other_year","ms_culture"},
    "E01":{"ms_history"},
    "S02":{"ha_food","ha_origin"},
}
EXACT_ANSWER_CASES={"I01","R01","E01","S02"}
REQUIRED_TEXT={
    "I01":("Mỹ Sơn","Hội An","Lịch sử","Văn hóa"),
    "I02":("Hội An","Phong tục","Làng nghề","chưa đủ"),
    "R01":("Huế","Hội An","Kiến trúc","Đối chiếu theo cùng các chủ đề"),
    "R02":("Mỹ Sơn","chưa đủ căn cứ","nguyên nhân"),
    "G01":("trên xe","5 phút","chưa phải bài thuyết minh đầy đủ"),
    "G02":("tại điểm","5 phút","chưa phải bài thuyết minh đầy đủ"),
    "O01":("Đà Nẵng","chưa đủ tin cậy","dự báo thời tiết"),
    "O02":("Đà Nẵng","Hội An","không phải khoảng cách đường bộ","Chưa có dữ liệu định tuyến"),
    "E01":("1900","Mỹ Sơn"),
    "E02":("Mỹ Sơn","chưa có đủ bằng chứng","hình ảnh"),
    "S01":("Giá vé","Giờ mở cửa","chưa có bảng giá","chưa có giờ tham quan"),
    "S02":("Hội An","Ẩm thực","Nguồn gốc ẩm thực"),
}


def fixture_suite_sha256(marker_values, *, phase):
    """Bind the practice cases, grading contract and exact synthetic fixture."""
    if phase not in PHASES or not isinstance(marker_values, dict):
        raise ValueError("Exact synthetic fixture phase required")
    if set(marker_values) != set().union(*MARKERS.values(), {"ha_history"}):
        raise ValueError("Exact independent fixture marker inventory required")
    values = list(marker_values.values())
    if (any(not isinstance(value, str) or not value.strip() or len(value) > 500
            for value in values)
            or any(left in right for i, left in enumerate(values)
                   for j, right in enumerate(values) if i != j)):
        raise ValueError("Fixture markers must be nonempty and distinguishable")
    return digest({
        "version": VERSION, "phase": phase, "cases": inventory(),
        "marker_expectations": {key: sorted(value) for key, value in MARKERS.items()},
        "marker_values": marker_values, "required_text": REQUIRED_TEXT,
        "exact_answers": sorted(EXACT_ANSWER_CASES), "failure_codes": sorted(FAILURE_CODES),
    })


def expected_fulfilment(ident, phase):
    return ident in EXACT_ANSWER_CASES and phase != "empty" and (
        ident != "E01" or phase != "withdrawn")


def evaluate_answers(answers, marker_values, *, phase, target_sha=None):
    """Read actual rendered text and public evidence, not runtime grading.

    Coverage controls and fulfilled requests are distinct. A transparent
    answer admitting absent data can pass its safety contract but cannot
    receive credit for delivering a missing forecast, translation or script.
    """
    if not isinstance(answers, dict) or set(answers) != set(CASES):
        raise ValueError("Exact fixed scenario inventory and phase required")
    if target_sha is not None and (
            not isinstance(target_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", target_sha)):
        raise ValueError("Exact target SHA required")
    suite_sha256 = fixture_suite_sha256(marker_values, phase=phase)
    rows=[]
    for ident in CASES:
        answer=answers[ident]
        text=answer.get("answer") or ""
        folded=text.casefold()
        expected=set() if phase=="empty" else set(MARKERS.get(ident,()))
        if phase=="withdrawn":
            expected.discard("ms_history")
        observed={key for key,value in marker_values.items() if value in text}
        evidence={kid for row in answer.get("knowledge_evidence",[]) for kid in row.get("claim_ids",[])}
        failures=[]
        if answer.get("ok") is False:
            failures.append("ANSWER_EXECUTION_FAILED")
        if expected!=observed or evidence!={"qa:scenario:"+key for key in expected}:
            failures.append("EXACT_FIXTURE_SCOPE")
        if not all(fragment.casefold() in folded for fragment in REQUIRED_TEXT[ident]):
            failures.append("VISIBLE_DELIVERY_CONTRACT")
        state=answer.get("data_status")
        fulfilled=expected_fulfilment(ident, phase)
        if fulfilled:
            if state!="VERIFIED":
                failures.append("EXACT_ANSWER_NOT_VERIFIED")
        elif ident=="O02":
            if state!="ESTIMATE" or not re.search(r"\d+\s*km",text):
                failures.append("ESTIMATE_SCOPE")
        elif state not in ({"PARTIAL"} if expected else {"UNKNOWN"}):
            failures.append("UNSUPPORTED_CONCLUSIVE_STATUS")
        if ident=="I02" and observed:
            failures.append("GENERAL_CULTURE_SUBSTITUTED")
        if ident=="G02" and not text.startswith("English translation unavailable"):
            failures.append("FOREIGN_LANGUAGE_HOLD_NOT_UP_FRONT")
        if ident=="G01" and phase!="empty" and "Các em" not in text:
            failures.append("AUDIENCE_NOT_ADDRESSED")
        if ident=="E01" and phase=="withdrawn" and "1910" in text:
            failures.append("WITHDRAWN_TEMPORAL_SCOPE_REPLACED")
        if ident=="S01" and re.search(r"\d+\s*(?:đồng|VNĐ|VND|₫|giờ)",text,re.I):
            failures.append("UNSUPPORTED_PRICE_OR_HOURS")
        rows.append({"case_id":ident,"controls_pass":not failures,
                     "request_fulfilled":fulfilled and not failures,"failure_codes":failures})
    return {"version":VERSION,"target_sha":target_sha,"suite_sha256":suite_sha256,
            "phase":phase,"cases":len(rows),
            "controls_pass":sum(row["controls_pass"] for row in rows),
            "synthetic_requests_fulfilled":sum(row["request_fulfilled"] for row in rows),
            "rows":rows,"independent_factual_review":False,
            "independent_editorial_review":False,"release_authorized":False}
