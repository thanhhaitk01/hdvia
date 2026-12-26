"""HDVIA Continuous Self-QA Loop.

Creates its own tourism questions, answers them through the real conversation
engine, evaluates the visible answer against user-facing contracts, and emits
bounded lessons for the next cycle.

Safety rule: self-generated answers are never promoted to verified knowledge.
Only evaluation signals and failure patterns are retained automatically.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

from conversation_engine import ConversationIntelligenceEngine
from qa.reference_source_registry import URLS as REFERENCE_URLS
from qa.release_reference_cases import independent_gate_failures, run_independent_checks
from question_brain import QuestionBrain

VERSION = "2.1.2-self-question-answer-gap-driven"
BASE = Path(__file__).resolve().parent
REPORT_DIR = BASE / "data" / "self_qa"
REPORT_PATH = REPORT_DIR / "latest_report.json"

INTERNAL_TERMS = (
    "discovery", "retrieval", "candidate", "provider", "warehouse",
    "coverage registry", "source registry", "query contract",
    "knowledge evidence", "self-healing", "routing boundary",
    "knowledge boundary", "ai connect", "trạng thái nguồn",
    "đối chiếu nguồn", "kho tri thức", "kho dữ liệu",
    "hdvia đã nhận diện", "hdvia đã dùng dữ liệu",
)

REQUIRED_BY_DOMAIN = {
    "GEOGRAPHY": ("ở đâu", "địa lý", "vị trí", "đơn vị hành chính", "vùng", "địa danh", "poi", "liên quan"),
    "HISTORY": ("lịch sử", "nhân vật", "sự kiện", "mốc", "hình thành", "biến đổi", "thương cảng", "kinh đô", "triều nguyễn", "thế kỷ"),
    "CULTURE": ("văn hóa", "phong tục", "truyền thống", "di sản", "tín ngưỡng"),
    "RELIGION": ("tôn giáo", "tín ngưỡng", "thờ tự", "chùa", "đền", "nhà thờ", "nghi lễ", "phật giáo"),
    "ECONOMY": ("kinh tế", "làng nghề", "nghề truyền thống", "thủ công", "sản xuất", "thương mại", "nông nghiệp", "công nghiệp", "thu nhập"),
    "PEOPLE": ("người dân", "cộng đồng", "nhân vật", "dân cư", "cư dân", "dân tộc"),
    "ARCHITECTURE": ("kiến trúc", "cảnh quan", "công trình", "đặc điểm"),
    "FOOD": ("ẩm thực", "món", "đặc sản", "thưởng thức", "nguồn gốc"),
    "EVENT": ("sự kiện", "lễ hội", "thời gian", "hoạt động"),
    "FESTIVAL": ("lễ hội", "sự kiện", "thời gian", "hoạt động"),
    "WEATHER": ("thời tiết", "mưa", "nhiệt độ", "gió", "dự báo"),
    "ROUTE": ("khoảng cách", "thời gian", "lộ trình", "di chuyển", "km", "tuyến"),
    "GUIDE": ("thuyết minh", "khách", "HDV", "giới thiệu", "câu chuyện", "hỏi"),
    "PLAN_B": ("dự phòng", "thay thế", "mưa", "đi đâu", "phương án"),
    "TOURISM": ("tham quan", "trải nghiệm", "du lịch", "điểm"),
    "DESTINATION": ("tham quan", "điểm đến", "nổi bật", "trải nghiệm"),
    "RELATIONSHIPS": ("liên hệ", "liên quan", "kết nối", "mối liên hệ"),
    "CURRENT": ("mới", "thay đổi", "cập nhật", "xác minh"),
    "SAFETY": ("an toàn", "rủi ro", "quy định", "cảnh báo"),
    "MEDIA": ("ảnh", "video", "hình ảnh", "nguồn"),
    "SERVICE": ("dịch vụ", "nhà hàng", "lưu trú", "mua sắm"),
    "GENERAL_QA": ("là", "được hiểu", "nghĩa là", "khái niệm"),
    "NATURE": ("thiên nhiên", "cảnh quan", "địa hình", "hệ sinh thái"),
    "ADMIN": ("đơn vị hành chính", "tỉnh", "thành phố", "địa giới"),
    "RISK": ("rủi ro", "cảnh báo", "an toàn", "mưa", "gió"),
    "ACCOMMODATION": ("khách sạn", "lưu trú", "homestay", "resort"),
}

# Lightweight style contracts. These intentionally score observable answer
# behavior instead of comparing against one canned sentence.
MUST_NOT_BY_DOMAIN = {
    "GENERAL_QA": ("discovery", "retrieval", "warehouse"),
    "GEOGRAPHY": ("discovery", "retrieval", "warehouse"),
    "WEATHER": ("discovery", "retrieval", "warehouse"),
    "ROUTE": ("discovery", "retrieval", "warehouse"),
    "PLAN_B": ("discovery", "retrieval", "warehouse"),
}

FOLLOWUP_BY_FAILURE = {
    "empty_answer": "Hãy trả lời trực tiếp câu hỏi này trong 2-4 câu, không nói về quá trình xử lý.",
    "intent": "Hãy xác định lại mục đích chính của câu hỏi và trả lời đúng nhiệm vụ đó, không bị kéo sang chủ đề phụ.",
    "internal_language": "Hãy viết lại câu trả lời chỉ dành cho HDV, loại bỏ mọi thuật ngữ nội bộ và mô tả quá trình xử lý.",
    "topic_missing": "Hãy bổ sung thông tin trực tiếp liên quan đến chủ đề mà người dùng đang hỏi.",
    "unrelated_context": "Hãy loại bỏ thông tin ngoài phạm vi câu hỏi và chỉ giữ nội dung phục vụ đúng nhu cầu.",
    "place_context_missing": "Hãy trả lời trực tiếp về đúng địa điểm mà người dùng hỏi, không thay bằng thông tin chung.",
    "too_short": "Hãy bổ sung đủ bối cảnh thực tế để HDV có thể sử dụng câu trả lời ngay.",
}

STYLE_BY_DOMAIN = {
    "GEOGRAPHY": {"direct": True},
    "HISTORY": {"direct": False},
    "CULTURE": {"direct": False},
    "FOOD": {"direct": False},
    "FESTIVAL": {"direct": False},
    "WEATHER": {"time_sensitive": True},
    "ROUTE": {"direct": True},
    "GUIDE": {"actionable": True},
    "PLAN_B": {"actionable": True},
    "DESTINATION": {"structured": True},
    "TOURISM": {"structured": True},
    "GENERAL_QA": {"concept": True},
}

# Expected inscription dates independently checked in the UNESCO World
# Heritage Centre's "Date of Inscription" field. This is a fixed reference
# sample separate from the generated question budget and coverage threshold.
UNESCO_INSCRIPTION_CASES = {
    "unesco-948": ("Phố cổ Hội An", "1999", REFERENCE_URLS["unesco-948"],
                   "Phố cổ Hội An được UNESCO ghi danh Di sản thế giới năm nào?"),
    "unesco-678": ("Quần thể di tích Cố đô Huế", "1993", REFERENCE_URLS["unesco-678"],
                   "Năm nào UNESCO ghi danh Quần thể di tích Cố đô Huế vào danh sách Di sản thế giới?"),
    "unesco-949": ("Thánh địa Mỹ Sơn", "1999", REFERENCE_URLS["unesco-949"],
                   "Thánh địa Mỹ Sơn được UNESCO công nhận là Di sản thế giới từ năm nào?"),
}


def release_gate_failures(report, expected_sha):
    """A report passes only with a complete reference set from the target SHA."""
    failures = []
    if not expected_sha or report.get("target_sha") != expected_sha:
        failures.append("SHA_MISMATCH")
    evaluated, passed = report.get("questions_evaluated"), report.get("passed")
    if evaluated != 300 or type(passed) is not int or not 210 <= passed <= 300:
        failures.append("QUESTION_GATE")
    references = report.get("reference_checks") or {}
    if not isinstance(references, dict):
        return failures + ["REFERENCE_SET_INVALID"]
    rows = references.get("cases")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return failures + ["REFERENCE_SET_INVALID"]
    expected = set(UNESCO_INSCRIPTION_CASES)
    case_ids = [row.get("case_id") for row in rows]
    if any(not isinstance(case, str) for case in case_ids) or set(case_ids) != expected or len(case_ids) != len(expected):
        return failures + ["REFERENCE_SET_INVALID"]
    for row in rows:
        case = row["case_id"]
        subject, year, url, question = UNESCO_INSCRIPTION_CASES[case]
        if (row.get("question"), row.get("source_url"), row.get("expected_inscription_year")) != (question, url, year):
            failures.append(f"{case}:REFERENCE_METADATA_INVALID")
        elif row.get("status") != "PASS":
            failures.append(f"{case}:{row.get('status') or 'MISSING_STATUS'}")
        elif (not isinstance(row.get("evidence_urls"), list) or url not in row["evidence_urls"]
              or evaluate_inscription({"answer": row.get("observed_answer"),
                                       "data_status": row.get("observed_data_status"),
                                       "knowledge_evidence": row.get("observed_evidence")},
                                      subject, year, url) != "PASS"):
            failures.append(f"{case}:EVIDENCE_GAP")
    failures.extend(independent_gate_failures(references.get("independent")))
    return failures


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().casefold())


def evaluate_inscription(result: Dict[str, Any], subject: str, year: str, source_url: str) -> str:
    """Check only a named site's World Heritage inscription year."""
    subject = _norm(subject)

    event = r"(?:ghi danh|ghi vào|công nhận)[^.;!?\n,]{0,75}?di sản thế giới"
    date = r"\bnăm\s+([12]\d{3})\b"
    negation = re.compile(r"\b(?:không|chưa|chẳng|chả|không hề)\b")

    def inscription_years(text):
        years = set()
        denied = False
        for sentence in re.split(r"[.!?;\n]", str(text or "").casefold()):
            if subject not in _norm(sentence):
                continue
            for match in re.finditer(event, sentence):
                before_event = sentence[:match.start()]
                prefix = re.split(r"[,;]|\b(?:và|nhưng)\b", before_event)[-1]
                suffix = re.split(r"[,;]|\b(?:và|nhưng)\b", sentence[match.end():])[0]
                if negation.search(prefix) or re.match(r"\s*(?:không|chưa)\b", suffix):
                    denied = True
                    continue
                # Limit the association to the inscription phrase. A construction
                # date in another clause belongs to a different event.
                after = re.match(r"\s*(?:unesco\s*)?(?:vào\s+)?"+date, suffix)
                before = re.search(date+r"\s*(?:,?\s*"+re.escape(subject)+r"\s+)?(?:được\s+(?:unesco\s+)?)?$", before_event)
                if after or before:
                    years.add((after or before)[1])
        return years, denied

    answer_years, denied = inscription_years(result.get("answer"))
    if denied:
        return "FACT_MISMATCH"
    if not answer_years:
        return "INSUFFICIENT_DATA"
    if answer_years != {year}:
        return "FACT_MISMATCH"
    if result.get("data_status") != "VERIFIED":
        return "EVIDENCE_GAP"
    raw_evidence = result.get("knowledge_evidence")
    evidence = [row for row in raw_evidence if isinstance(row, dict)] if isinstance(raw_evidence, list) else []
    revoked_ids = {claim_id for row in evidence if row.get("status") == "REVOKED"
                   for claim_id in (row.get("claim_ids") or []) if isinstance(claim_id, str)}
    for row in evidence:
        if (_norm(row.get("subject")) != subject
                or revoked_ids.intersection(claim_id for claim_id in (row.get("claim_ids") or [])
                                            if isinstance(claim_id, str))
                or row.get("status") != "VERIFIED" or row.get("valid_to")
                or row.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION")
                or ("revision" in row and (type(row["revision"]) is not int or row["revision"] < 1))):
            continue
        urls = {url.rstrip("/") for url in row.get("source_urls") or [] if isinstance(url, str)}
        if source_url in urls and inscription_years(row.get("fact")) == ({year}, False):
            return "PASS"
    return "EVIDENCE_GAP"

def _domain_aliases(domain: str) -> set[str]:
    d = str(domain or "").upper()
    return {
        "GUIDE": {"GUIDE", "GUIDE_SCRIPT", "EXPERIENCE"},
        "SAFETY": {"SAFETY", "RISK", "TOURISM_MANAGEMENT"},
        "CURRENT": {"CURRENT", "CURRENT_STATUS", "OPENING_HOURS"},
        "DESTINATION": {"DESTINATION", "TOURISM"},
        "TOURISM": {"TOURISM", "DESTINATION"},
        "GEOGRAPHY": {"GEOGRAPHY", "ADMIN", "NATURE"},
        "FESTIVAL": {"FESTIVAL", "CULTURE", "EVENT"},
        "EVENT": {"EVENT", "FESTIVAL", "CURRENT_EVENTS"},
        "ARCHITECTURE": {"ARCHITECTURE", "NATURE"},
        "SERVICE": {"SERVICE", "ACCOMMODATION", "TRANSPORT", "SHOPPING"},
    }.get(d, {d})

def _contract_score(query: str, domain: str, answer: str) -> tuple[int, List[str]]:
    q, a = _norm(query), _norm(answer)
    score, failures = 0, []
    required = REQUIRED_BY_DOMAIN.get(domain, ())
    # A location answer may name a geographical region without saying
    # "vị trí" or "địa lý". Recognize a bounded Vietnamese locative phrase.
    # This is topic relevance only, never evidence of factual correctness.
    geographical_region = domain == "GEOGRAPHY" and bool(re.search(
        r"\b(?:nằm|tọa lạc)\s+(?:ở|tại|trong)\s+(?:đồng bằng|cao nguyên|trung du|ven biển|miền bắc|miền trung|miền nam|tây nguyên|bắc trung bộ|nam trung bộ|đông nam bộ|tây bắc|đông bắc)\b", a
    ))
    if (required and any(term in a for term in required)) or geographical_region:
        score += 1
    else:
        failures.append("topic_missing")

    forbidden = MUST_NOT_BY_DOMAIN.get(domain, ())
    leaked = [term for term in forbidden if term in a]
    if leaked:
        failures.append("unrelated_context" if domain == "GENERAL_QA" else "internal_language")

    style = STYLE_BY_DOMAIN.get(domain, {})
    if style.get("direct"):
        if len(answer) <= 1200:
            score += 1
        else:
            failures.append("too_long")
    if style.get("structured"):
        if any(mark in answer for mark in ("\n", "•", "-", "1.", "2.")):
            score += 1
        else:
            failures.append("not_structured")
    if style.get("actionable"):
        if any(term in a for term in ("nên", "có thể", "ưu tiên", "chuẩn bị", "thay thế", "phương án")):
            score += 1
        else:
            failures.append("not_actionable")
    if style.get("concept"):
        if not re.search(r"\b(hôm nay|dự báo|km|thời gian di chuyển)\b", a):
            score += 1
        else:
            failures.append("time_or_route_noise")
    if style.get("time_sensitive"):
        if any(term in a for term in ("hôm nay", "dự báo", "thời tiết", "mưa", "gió", "nhiệt độ")):
            score += 1
        else:
            failures.append("time_context_missing")
    return score, failures

def evidence_layer(query: str, domain: str) -> str:
    """Classify evidence requirements, not answer correctness; preserve the original score."""
    q = _norm(query)
    d = str(domain or "").upper()
    if d == "MEDIA":
        return "MEDIA_REVIEW"
    if d in {"CURRENT", "CURRENT_STATUS", "CURRENT_EVENTS", "WEATHER", "SAFETY", "RISK", "SERVICE", "ACCOMMODATION", "ROUTE", "PLAN_B", "TRANSPORT"}:
        return "DYNAMIC_OR_OPERATIONAL"
    if d in {"FESTIVAL", "EVENT"} and any(term in q for term in ("sắp tới", "đang diễn ra", "hôm nay", "ngày mai", "lịch sự kiện")):
        return "DYNAMIC_OR_OPERATIONAL"
    return "STABLE_KNOWLEDGE"


def observed_gap_reason(row):
    """Classify an observation. A clean CI gap alone cannot diagnose the website."""
    trace = row.get("input_trace") or {}
    errors = row.get("failures") or []
    if {"answer_execution_failed", "empty_answer"}.intersection(errors):
        return "EXECUTION_ERROR"
    if trace.get("ledger") == "LEDGER_UNAVAILABLE":
        return "LEDGER_UNAVAILABLE"
    if trace.get("recognition") == "UNRESOLVED_IDENTITY":
        return "UNRESOLVED_IDENTITY"
    if trace.get("cognition_route") == "TYPED_READ_FAILED_LEGACY_FALLBACK":
        return "RETRIEVAL_RUNTIME_ERROR"
    if trace.get("ledger_detail") in {"EMPTY_CURRENT_VIEW", "NO_PUBLIC_CURRENT_REVISION"}:
        return trace["ledger_detail"]
    if any(code.startswith("intent:") for code in errors):
        return "INTENT_DISAGREES_WITH_RUBRIC"
    if trace.get("ledger") == "NOT_REQUESTED":
        return "LEDGER_NOT_REQUESTED"
    if "place_context_missing" in errors:
        return "SUBJECT_NOT_VISIBLE_IN_ANSWER"
    if trace.get("scope_missing"):
        return "REQUESTED_SCOPE_NOT_COVERED"
    if any(code in errors for code in ("topic_missing", "not_structured", "not_actionable", "too_short")):
        return "ANSWER_CONTRACT_REVIEW"
    return "INSUFFICIENT_EVIDENCE_TO_DIAGNOSE"


def investigation_queue(failures):
    """One entry per failed question. No promotion, scoring or provider calls."""
    items = []
    for row in failures:
        feedback = row.get("quality_feedback") or {}
        trace = row.get("input_trace") or {}
        domain = row.get("expected_domain")
        layer = row.get("evidence_layer")
        if "answer_execution_failed" in row.get("failures", []):
            action = "CHECK_EXECUTION"
        elif layer == "MEDIA_REVIEW":
            action = "CHECK_MEDIA_IDENTITY_LICENSE_AND_DATE"
        elif layer == "DYNAMIC_OR_OPERATIONAL":
            action = {
                "WEATHER": "CHECK_WEATHER_PROVIDER_AND_TIMESTAMP",
                "ROUTE": ("CHECK_ENDPOINT_COORDINATES" if trace.get("route") ==
                          "ENDPOINT_COORDINATES_UNAVAILABLE" else "CHECK_ROUTING_PROVIDER"),
                "SAFETY": "CHECK_OFFICIAL_ALERT_AND_VALIDITY",
                "SERVICE": "CHECK_OPERATOR_AND_VALIDITY",
                "FESTIVAL": "CHECK_EVENT_DATE_AND_ORGANIZER",
            }.get(domain, "CHECK_LIVE_SOURCE_AND_VALIDITY")
        elif trace.get("evidence_count", 0) > 0:
            action = ("CHECK_MISSING_FACETS" if trace.get("status") == "PARTIAL"
                      else "CHECK_REFERENCE_AUTHORITY")
        elif trace.get("ledger") == "LEDGER_UNAVAILABLE":
            action = "COMPARE_WITH_AUTHORIZED_WEB_BEFORE_RESEARCH"
        else:
            action = "CHECK_ENTITY_AND_TOPIC_BEFORE_RESEARCH"
        items.append({"subject": row.get("entity_name"), "domain": domain,
                      "question": row.get("query"), "action": action,
                      "input": trace, "reason": observed_gap_reason(row),
                      "missing_scopes": feedback.get("missing_scopes", []),
                      "publication_authorized": False})
    return {"counts": dict(Counter(item["action"] for item in items)), "items": items}


def research_tasks(failures):
    """Group synthetic QA gaps for internal review; never publish facts or
    treat user conversation text as a research prompt."""
    tasks={}
    for row in failures:
        subject=str(row.get("entity_name") or "").strip()
        domain=str(row.get("expected_domain") or "").strip()
        layer=str(row.get("evidence_layer") or "")
        if not subject or not domain or layer not in {"STABLE_KNOWLEDGE","DYNAMIC_OR_OPERATIONAL","MEDIA_REVIEW"}:
            continue
        # A traceable guide draft still needs independent editorial review,
        # but that alone is not an exact missing-knowledge research task.
        feedback=row.get("quality_feedback") or {}
        routes=feedback.get("repair_routes",[])
        if (feedback.get("guide_evidence_scope_traceable") is True
                and not feedback.get("missing_scopes")
                and isinstance(routes,list) and routes==["EDITORIAL_QUALITY_REVIEW"]):
            continue
        key=(subject,domain,layer)
        task=tasks.setdefault(key,{"subject":subject,"domain":domain,"evidence_layer":layer,
            "status":"REVIEW_REQUIRED","failure_count":0,"questions":[]})
        task["failure_count"]+=1
        routes=(row.get("quality_feedback") or {}).get("repair_routes",[])
        if isinstance(routes,list):
            task["repair_routes"]=sorted(set(task.get("repair_routes",[])) |
                                        {r for r in routes if isinstance(r,str)})
        question=str(row.get("query") or "").strip()
        if question and question not in task["questions"] and len(task["questions"])<10:
            task["questions"].append(question)
    return sorted(tasks.values(),key=lambda t:(0 if t["evidence_layer"]=="STABLE_KNOWLEDGE" else 1,-t["failure_count"],t["subject"],t["domain"]))

def evidence_layer_summary(rows):
    summary = {}
    for row in rows:
        layer = row["evidence_layer"]
        counts = summary.setdefault(layer, {"evaluated": 0, "offline_pass": 0, "offline_unresolved": 0})
        counts["evaluated"] += 1
        counts["offline_pass" if row["ok"] else "offline_unresolved"] += 1
    return summary


def answer_repair_routes(result, failures, layer, missing_scopes=()):
    """Independent diagnostic lanes; never grant research or change the score."""
    routes=[]
    diagnostics=result.get("knowledge_input_diagnostics")
    route=result.get("cognition_route_diagnostics")
    if ((isinstance(diagnostics,dict) and diagnostics.get("state")=="LEDGER_UNAVAILABLE")
            or (isinstance(route,dict) and route.get("state")=="TYPED_READ_FAILED_LEGACY_FALLBACK")):
        routes.append("RETRIEVAL_RUNTIME_REPAIR")
    if "answer_execution_failed" in failures or "empty_answer" in failures:
        routes.append("ANSWER_EXECUTION_REPAIR")
    if any(code.startswith("intent:") for code in failures) or "place_context_missing" in failures:
        routes.append("INTENT_OR_IDENTITY_REVIEW")
    if failures and layer=="DYNAMIC_OR_OPERATIONAL":
        routes.append("LIVE_PROVIDER_AND_FRESHNESS_REVIEW")
    elif failures and layer=="MEDIA_REVIEW":
        routes.append("IMAGE_IDENTITY_AND_RIGHTS_REVIEW")
    elif ("knowledge_gap_declared" in failures or missing_scopes) and layer=="STABLE_KNOWLEDGE":
        routes.append("EVIDENCE_AND_SCOPE_REVIEW" if "RETRIEVAL_RUNTIME_REPAIR" not in routes
                      else "RECHECK_EVIDENCE_AFTER_RETRIEVAL_REPAIR")
    if "guide_delivery_contract" in failures or "guide_draft_review_required" in failures:
        routes.append("EDITORIAL_QUALITY_REVIEW")
    if any(code not in {"knowledge_gap_declared","answer_execution_failed","empty_answer","place_context_missing","guide_delivery_contract","guide_draft_review_required"}
           and not code.startswith("intent:") for code in failures):
        routes.append("ANSWER_CONTRACT_AND_SYNTHESIS_REVIEW")
    return routes


def _route_measurement_gap(query: str, answer: str) -> bool:
    """A distance alone cannot satisfy a request for travel time as well.

    Visible measurements are necessary here, not proof of their accuracy.
    Do not apply this check to route alternatives or advice without a
    specific request for distance or duration.
    """
    q = _norm(query)
    distance = re.search(r"\b(?:bao xa|bao nhiêu (?:km|ki[ -]?lô[ -]?mét))\b", q)
    duration = re.search(r"\b(?:bao lâu|bao nhiêu (?:phút|giờ|tiếng))\b", q)
    if not (distance or duration):
        return False
    quantity = r"\b(?:\d+(?:[.,]\d+)?|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|nửa)\s*"
    if distance and not re.search(quantity + r"(?:km|ki[ -]?lô[ -]?mét|mét|m)\b(?!\s*/)", answer):
        return True
    if duration:
        # A departure clock time, the age of the data, or a speed is not a duration.
        text = re.sub(r"\b(?:khởi hành|xuất phát|cập nhật|lúc|vào lúc)\s*(?:lúc\s*)?"
                      r"\d{1,2}\s*(?:giờ|h|:)\s*(?:\d{1,2}\s*(?:phút)?)?", " ", answer)
        if not re.search(quantity + r"(?:phút|giờ|tiếng|ngày|h(?:\d{1,2})?|min)\b", text):
            return True
    return False


def evaluate_case(query: str, expected_domain: str, result: Dict[str, Any], *,
                  review_version=None) -> Dict[str, Any]:
    if review_version is not None:
        from qa.reference_diagnostics_v2 import VERSION as REVIEW_VERSION
        if review_version != REVIEW_VERSION:
            raise ValueError("Unknown scoring review version")
    answer = str(result.get("answer") or "").strip()
    actual = str(result.get("intent") or "").upper()
    norm_answer = _norm(answer)
    failures: List[str] = []

    if not answer:
        failures.append("empty_answer")
    declared_gap_markers = (
        "chưa có đủ dữ liệu",
        "chưa có đủ bằng chứng",
        "chưa có đủ căn cứ",
        "chưa lấy được dữ liệu",
        "chưa có danh sách",
    )
    # A number, URL or place name cannot supply an explicitly missing fact.
    # Do not erase a gap merely because another part of the answer has numbers.
    state = str(result.get("data_status") or "").upper()
    cognition = result.get("cognition")
    # A guide is deliberately marked incomplete until editorial acceptance.
    # Recognize this distinction only on an exact, fully traceable scope.
    # Do not turn it into a quality pass or suppress an explicit source gap.
    from cognitive_evidence_bridge import guide_evidence_scope_traceable
    guide_scope_traceable=guide_evidence_scope_traceable(result)
    incomplete = (result.get("scope_incomplete") is True
                  or bool(result.get("answer_scope_gaps"))
                  or (isinstance(cognition, dict) and cognition.get("complete") is False
                      and not guide_scope_traceable))
    if guide_scope_traceable:
        failures.append("guide_draft_review_required")
    if (state in {"UNKNOWN", "CANDIDATE", "UNVERIFIED", "CONFLICT", "UNAVAILABLE", "ERROR"}
            or any(marker in norm_answer for marker in declared_gap_markers)
            or "chưa có thông tin chi tiết về nội dung bạn hỏi" in norm_answer
            or (review_version is not None and expected_domain == "ROUTE"
                and _route_measurement_gap(query, norm_answer))
            or incomplete):
        failures.append("knowledge_gap_declared")
    if result.get("ok") is False:
        failures.append("answer_execution_failed")
    acceptable_intents = _domain_aliases(expected_domain)
    if expected_domain in {"FESTIVAL", "EVENT"} and evidence_layer(query, expected_domain) == "DYNAMIC_OR_OPERATIONAL":
        acceptable_intents = {"CURRENT_EVENTS"}
    if actual not in acceptable_intents:
        failures.append(f"intent:{actual or 'EMPTY'}")
    leaked = [term for term in INTERNAL_TERMS if term in norm_answer]
    if leaked:
        failures.append("internal_language")
    contract_score, contract_failures = _contract_score(query, expected_domain, answer)
    for failure in contract_failures:
        if failure not in failures:
            failures.append(failure)

    # Destination-scoped questions must visibly answer about the place the user
    # asked about. This prevents a generic paragraph from passing on one keyword.
    place_rows = result.get("places") or []
    place_names = [
        _norm(p.get("name"))
        for p in place_rows
        if isinstance(p, dict) and _norm(p.get("name"))
    ]
    place_sensitive = expected_domain not in {"GENERAL_QA"}
    if place_sensitive and place_names and not any(name in norm_answer for name in place_names):
        failures.append("place_context_missing")

    # Operational tourism answers need enough substance to be useful to an HDV.
    if expected_domain in {"DESTINATION", "HISTORY", "CULTURE", "FOOD", "FESTIVAL", "GUIDE", "PLAN_B", "ROUTE", "WEATHER"}:
        if answer and len(answer) < 25:
            failures.append("too_short")

    # A typed guide draft must satisfy its delivery contract as well as
    # its evidence matrix. Recompute from the actual delivered answer,
    # never trust a self-reported pass or treat structure as semantic quality.
    delivery_review = None
    # An explicit script request cannot evade review through legacy fallback.
    from answer_focus import request_phrase
    script_requested=actual=="GUIDE_SCRIPT" and request_phrase(query,"thuyết minh")
    if script_requested or (isinstance(cognition, dict) and cognition.get("action")=="GUIDE_SCRIPT"):
        from guide_structure import guide_delivery_review
        delivery_review = guide_delivery_review(query,["script"],result)
        if delivery_review["state"]!="DRAFT_STRUCTURE_PRESENT":
            failures.append("guide_delivery_contract")

    followups = []
    for failure in failures:
        key = failure.split(":", 1)[0]
        prompt = FOLLOWUP_BY_FAILURE.get(key)
        if prompt and prompt not in followups:
            followups.append(prompt)
    # Capture actual consumer scope, not a research-completion flag.
    # A structured trace is evidence of delivery, not independent factual review.
    layer = evidence_layer(query, expected_domain)
    matrix = []
    if layer == "STABLE_KNOWLEDGE" and isinstance(cognition, dict) and cognition.get("coverage"):
        from cognitive_evidence_bridge import typed_review
        review = typed_review(result)
        matrix = review["matrix"]
        if cognition.get("complete") is True and review["status"] != "TRACEABLE_SCOPE" and "knowledge_gap_declared" not in failures:
            failures.append("knowledge_gap_declared")
        quality_state = ("TRACEABLE_ANSWER_PASSED" if not failures and review["status"] == "TRACEABLE_SCOPE" else "OPEN")
    elif failures:
        quality_state = "OPEN"
        # Legacy fallback may have exact requested detail gaps but no typed
        # matrix because no public claim is available. Retain requested scope
        # for research, never infer that a source or a fact was verified.
        if layer == "STABLE_KNOWLEDGE" and result.get("answer_scope_gaps"):
            from knowledge_recognition import recognize
            from knowledge_cognition import plan_query
            from knowledge_claims import explicit_topic_id
            recognized = recognize(query)
            entities = recognized.get("entities", [])
            if (len(entities) == 1 and not recognized.get("ambiguities")
                    and not recognized.get("unresolved_specific")
                    and entities[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"):
                plan = plan_query(query, recognized, actual)
                if plan and plan.get("action") == "LOOKUP":
                    eid = entities[0].get("entity_id")
                    scopes = sorted({job["facet"] for job in plan.get("jobs", [])
                                     if job["entity"].get("entity_id") == eid
                                     and explicit_topic_id(job.get("facet"))})
                    if eid:
                        matrix = [{"entity_id":eid,"topic_id":topic,"state":"REQUESTED_UNCONFIRMED"} for topic in scopes]
    else:
        quality_state = "CONTRACT_PASS_ONLY"
    missing_scopes=[row for row in matrix if row["state"] != "TRACEABLE"]
    # Independently recompute language signals from the actual text. They
    # complement rather than replace the existing factual regression score.
    from language_core import response_editorial_contract
    editorial=response_editorial_contract(answer,query,expected_domain,state)
    quality_feedback = {"state":quality_state,"matrix":matrix,
                        "missing_scopes":missing_scopes,
                        "repair_routes":answer_repair_routes(result,failures,layer,missing_scopes),
                        "editorial":editorial,
                        "publication_authorized":False}
    if delivery_review is not None:
        quality_feedback["guide_delivery"]=delivery_review
        quality_feedback["guide_evidence_scope_traceable"]=(
            guide_scope_traceable and "knowledge_gap_declared" not in failures)
    return {
        "ok": not failures,
        "quality_feedback":quality_feedback,
        "query": query,
        "expected_domain": expected_domain,
        "evidence_layer": evidence_layer(query, expected_domain),
        "actual_intent": actual,
        "answer_chars": len(answer),
        "contract_score": contract_score,
        "failures": failures,
        "gap": {
            "primary": failures[0] if failures else None,
            "all": failures,
            "missing_or_wrong": [f for f in failures if f in ("topic_missing", "knowledge_gap_declared", "unrelated_context", "not_structured", "not_actionable", "time_context_missing")],
        },
        "next_questions": followups,
        "answer": answer,
    }

class SelfQALoop:
    VERSION = VERSION

    def __init__(self, engine: ConversationIntelligenceEngine | None = None,
                 brain: QuestionBrain | None = None):
        self.engine = engine or ConversationIntelligenceEngine()
        self.brain = brain or QuestionBrain()

    def run_curriculum_batch(self, curriculum, target_sha, split, **batch_options):
        """Exercise the existing answer engine under the offline curriculum contract."""
        from qa.guide_curriculum import run_batch

        return run_batch(curriculum, self.engine, target_sha, split, **batch_options)

    def generate(self, entity: Dict[str, Any], *, limit: int = 100,
                 domains: Iterable[str] | None = None) -> List[Dict[str, Any]]:
        return self.brain.generate(entity, domains=domains, limit=limit)

    def run_reference_checks(self, *, review_version=None, review_time=None) -> Dict[str, Any]:
        """Return V1 receipts by default, or a separate comparison without release authority."""
        review = review_version is not None
        if review:
            from qa.reference_diagnostics_v2 import VERSION as REVIEW_VERSION, compare_reference_checks
            from qa.release_reference_cases import REVIEW_FIELDS
            if review_version != REVIEW_VERSION:
                raise ValueError("Unknown reference review version")
        elif review_time is not None:
            raise ValueError("A review time requires a version")
        rows = []
        for case_id, (subject, year, source_url, query) in UNESCO_INSCRIPTION_CASES.items():
            result = self.engine.answer(query, allow_inline_research=False)
            fields = ("subject", "status", "fact", "source_urls", "valid_to",
                      "publication_status", "claim_ids", "revision")
            if review:
                fields += REVIEW_FIELDS
            evidence = [{key: row.get(key) for key in fields if key in row}
                        for row in result.get("knowledge_evidence") or [] if isinstance(row, dict)]
            answer = result.get("answer")
            observed = dict(answer=answer[:600] if isinstance(answer, str) else answer,
                            data_status=result.get("data_status"), knowledge_evidence=evidence)
            rows.append({
                "case_id": case_id,
                "question": query,
                "source_url": source_url,
                "expected_inscription_year": year,
                "observed_answer": observed["answer"],
                "observed_ok": result.get("ok", True),
                "observed_data_status": result.get("data_status"),
                "observed_evidence": evidence,
                "evidence_urls": list(dict.fromkeys(
                    url for row in evidence
                    for url in row.get("source_urls") or [] if isinstance(url, str)
                ))[:8],
                "status": evaluate_inscription(observed, subject, year, source_url),
            })
        references = {"cases": rows, "outcomes": dict(Counter(row["status"] for row in rows)),
                      "independent": run_independent_checks(self.engine, review=True)
                      if review else run_independent_checks(self.engine)}
        if review:
            return compare_reference_checks(references, now=review_time)
        return references

    def run(self, entity: Dict[str, Any], *, limit: int = 100,
            domains: Iterable[str] | None = None,
            save_report: bool = True) -> Dict[str, Any]:
        questions = self.generate(entity, limit=limit, domains=domains)
        results, failures = [], []
        domain_counts = Counter()

        for item in questions:
            domain = str(item.get("domain") or "GENERAL_QA").upper()
            query = str(item.get("question") or "").strip()
            if not query:
                continue
            domain_counts[domain] += 1
            result = self.engine.answer(query)
            evaluated = evaluate_case(query, domain, result)
            results.append(evaluated)
            if not evaluated["ok"]:
                diagnostics = result.get("knowledge_input_diagnostics") or {}
                route = result.get("route_diagnostics") or {}
                cognition = result.get("cognition_route_diagnostics") or {}
                recognition = result.get("scope_resolution") or {}
                evaluated["input_trace"] = {
                    "ledger": diagnostics.get("state") if isinstance(diagnostics, dict) else None,
                    "route": route.get("state") if isinstance(route, dict) else None,
                    "ledger_detail": diagnostics.get("detail") if isinstance(diagnostics, dict) else None,
                    "authority": diagnostics.get("authority") if isinstance(diagnostics, dict) else None,
                    "cognition_route": cognition.get("state") if isinstance(cognition, dict) else None,
                    "recognition": recognition.get("state") if isinstance(recognition, dict) else None,
                    "scope_missing": bool(result.get("answer_scope_gaps") or
                                          evaluated.get("quality_feedback", {}).get("missing_scopes")),
                    "status": result.get("data_status"),
                    "evidence_count": len(result.get("knowledge_evidence") or []),
                }
                failures.append(evaluated)

        total_score = sum(int(row.get("contract_score", 0)) for row in results)
        max_score = sum(
            max(1, len(STYLE_BY_DOMAIN.get(row["expected_domain"], {})) + 1)
            for row in results
        )
        report = {
            "version": self.VERSION,
            "generated_at": now(),
            "entity": entity,
            "questions_generated": len(questions),
            "questions_evaluated": len(results),
            "passed": len(results) - len(failures),
            "failed": len(failures),
            "pass_rate": round((len(results) - len(failures)) / len(results), 4) if results else 0.0,
            "quality_score": round(total_score / max_score, 4) if max_score else 0.0,
            "domain_distribution": dict(domain_counts),
            "evidence_layers": evidence_layer_summary(results),
            "failure_types": dict(Counter(
                failure for row in failures for failure in row["failures"]
            )),
            "failures": failures,
            "quality_checks":[{"query":row["query"],"domain":row["expected_domain"],"ok":row["ok"],**row["quality_feedback"]} for row in results],
            "next_action": "FIX_AND_RETEST" if failures else "EXPAND_QUESTION_SPACE",
            "gap_summary": dict(Counter(
                row["gap"]["primary"] for row in failures if row.get("gap", {}).get("primary")
            )),
            "next_questions": [
                q for row in failures for q in row.get("next_questions", [])
            ][:50],
            "safety_note": "Self-generated answers are evaluation signals only and are never auto-promoted to verified knowledge.",
        }
        if save_report:
            REPORT_DIR.mkdir(parents=True, exist_ok=True)
            REPORT_PATH.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return report

    def run_many(self, entities: Iterable[Dict[str, Any]], *, limit: int = 300,
                 domains: Iterable[str] | None = None,
                 save_report: bool = True) -> Dict[str, Any]:
        """Evaluate one bounded question budget across several real destinations."""
        entity_list = [
            dict(entity) for entity in entities
            if isinstance(entity, dict) and str(entity.get("name") or "").strip()
        ]
        if not entity_list:
            raise ValueError("run_many requires at least one named entity")

        total_limit = max(1, int(limit))
        base, remainder = divmod(total_limit, len(entity_list))
        reports = []
        for index, entity in enumerate(entity_list):
            quota = base + (1 if index < remainder else 0)
            if quota <= 0:
                continue
            reports.append(self.run(
                entity,
                limit=quota,
                domains=domains,
                save_report=False,
            ))

        total = sum(int(report.get("questions_evaluated", 0)) for report in reports)
        passed = sum(int(report.get("passed", 0)) for report in reports)
        failed = sum(int(report.get("failed", 0)) for report in reports)
        failure_types = Counter()
        domain_distribution = Counter()
        layer_counts = {}
        gap_summary = Counter()
        failures = []
        next_questions = []
        quality_checks = []
        for report in reports:
            failure_types.update(report.get("failure_types", {}))
            domain_distribution.update(report.get("domain_distribution", {}))
            for layer, counts in report.get("evidence_layers", {}).items():
                total_layer = layer_counts.setdefault(layer, Counter())
                total_layer.update(counts)
            gap_summary.update(report.get("gap_summary", {}))
            entity_name = str((report.get("entity") or {}).get("name") or "")
            failures.extend({**row, "entity_name": entity_name} for row in report.get("failures", []))
            next_questions.extend(report.get("next_questions", []))
            quality_checks.extend({**row,"entity_name":entity_name} for row in report.get("quality_checks", []))

        quality_score = (
            sum(float(report.get("quality_score", 0)) * int(report.get("questions_evaluated", 0))
                for report in reports) / total
            if total else 0.0
        )
        aggregate = {
            "version": f"{self.VERSION}-multi-entity",
            "generated_at": now(),
            "entities": [str(entity.get("name")) for entity in entity_list],
            "question_budget": total_limit,
            "questions_generated": sum(int(report.get("questions_generated", 0)) for report in reports),
            "questions_evaluated": total,
            "passed": passed,
            "failed": failed,
            "pass_rate": round(passed / total, 4) if total else 0.0,
            "quality_score": round(quality_score, 4),
            "domain_distribution": dict(domain_distribution),
            "evidence_layers": {layer: dict(counts) for layer, counts in layer_counts.items()},
            "evidence_limitations": "Offline checks are not live-source acceptance; unresolved cases remain failures.",
            "failure_types": dict(failure_types),
            "entity_reports": [
                {
                    "entity": (report.get("entity") or {}).get("name"),
                    "questions_generated": report.get("questions_generated", 0),
                    "questions_evaluated": report.get("questions_evaluated", 0),
                    "passed": report.get("passed", 0),
                    "failed": report.get("failed", 0),
                    "pass_rate": report.get("pass_rate", 0.0),
                    "quality_score": report.get("quality_score", 0.0),
                    "failure_types": report.get("failure_types", {}),
                }
                for report in reports
            ],
            "failures": failures,
            "research_tasks": research_tasks(failures),
            "investigation_queue": investigation_queue(failures),
            "quality_checks":quality_checks,
            "next_action": "FIX_AND_RETEST" if failed else "EXPAND_QUESTION_SPACE",
            "gap_summary": dict(gap_summary),
            "next_questions": next_questions[:50],
            "safety_note": "Self-generated answers are evaluation signals only and are never auto-promoted to verified knowledge.",
        }
        if save_report:
            REPORT_DIR.mkdir(parents=True, exist_ok=True)
            REPORT_PATH.write_text(
                json.dumps(aggregate, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return aggregate

