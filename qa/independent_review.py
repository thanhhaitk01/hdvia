"""Question-first Self QA diagnostics. No grade, publication, training or network actions."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from qa.independent_requirements_vi import VERSION as READER, active, fold
from qa.claim_review import check_claims, field_names
from qa.retrieval_diagnostics import diagnose, stage_counts, repair_worklist, ranked_review_worklist

VERSION = "hdvia-independent-2"
# Explicit subtopics only. A general food record cannot stand in for serving or origin.
FACETS = {
    "topic:26/origin": r"nguon goc (?:va (?:cach )?thuong thuc (?:cac )?mon|am thuc|mon an|mon)|xuat xu (?:mon|am thuc)|mon an (?:co )?nguon goc",
    "topic:26/serving": r"(?:cach|kieu|loi) (?:an|thuong thuc|dung mon)|thuong thuc (?:mon|am thuc)",
    "topic:27": r"kien truc|ket cau|phong cach xay dung",
    "topic:12": r"su kien lich su|bien co lich su",
    "topic:09": r"lich su (?:hinh thanh|ra doi|lap dia)|qua trinh hinh thanh",
}
DETAILS = {
    "birth_date": "năm sinh", "death_date": "năm mất", "start_date": "khởi công",
    "completion_date": "hoàn thành", "opening_date": "khánh thành",
    "restoration_date": "trùng tu", "construction_date": "xây dựng",
    "foundation_date": "thành lập", "inscription_date": "ghi danh",
    "national_rank_date": "xếp hạng quốc gia", "designation_date": "công nhận bảo vật",
    "creator": "người sáng tạo", "designer": "người thiết kế",
    "recipe_amount": "định lượng nguyên liệu", "witness_count": "số người chứng kiến",
}
LABELS = {
    "CONTRADICTED": "Câu trả lời mâu thuẫn với chứng cứ",
    "LOW_SUPPORT": "Chưa đủ ca hiệu chỉnh cho kết luận này",
    "UNDECIDABLE": "Bộ kiểm chưa xử lý được cấu trúc này",
    "UNREADABLE": "Câu hỏi ngoài giới hạn kiểm tra",
    "REFERENCE_EVIDENCE": "Có tư liệu ở mức tham khảo, cần xác minh thêm",
    "UNCONFIRMED_RECORD": "Chứng cứ chưa đủ điều kiện xác minh",
    "INVALID_RECORD": "Cần kiểm tra cấu trúc chứng cứ",
    "SOURCE_MISMATCH": "Chứng cứ không khớp kho đối chiếu",
    "SOURCE_UNAVAILABLE": "Chưa đối chiếu được kho nguồn",
    "SUBJECT_MISMATCH": "Cần đối chiếu lại chủ thể",
    "MISSING_TOPIC": "Chưa có chứng cứ đúng chủ đề con",
    "WRONG_TOPIC": "Chứng cứ lệch chủ đề con",
    "UNBOUND_TEXT": "Cần kiểm tra phần diễn đạt ngoài dữ kiện",
    "DETAIL_REVIEW": "Cần kiểm chứng ý hỏi thêm",
    "WRONG_GAP": "Hỏi người chứng kiến nhưng báo thiếu dân số",
    "POSSIBLE_CLAUSE": "Kiểm tra vế hỏi bổ sung",
    "FEW_MILESTONES": "Chưa tách được nhiều mốc thời gian từ nguồn lịch sử",
    "NO_EVIDENCE": "Chưa thấy chứng cứ có cấu trúc",
}
STATES = ("REVIEW", "NO_NEW_FLAG", "OUT_OF_SCOPE", "INCOMPLETE")


def _norm(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _topics(query):
    expected = set()
    # Preserve explicit exclusions, e.g. "bỏ qua nguồn gốc, chỉ hỏi cách ăn".
    for sentence in re.split(r"[;.!?]+", fold(query)):
        for enabled, span in active(sentence):
            for key, pattern in FACETS.items():
                if re.search(r"\b(?:" + pattern + r")\b", span):
                    (expected.add if enabled else expected.discard)(key)
    return expected


def _trace(row, instant):
    # Only reuse the authority and canonical evidence format, never the planner
    # or its requested fields. A claim supplied in the answer cannot verify itself.
    from qa.frozen_answer_scope import matches_review_evidence
    from qa.evidence_assessment import _revisions

    if not isinstance(row, dict):
        return "INVALID_RECORD"
    if row.get("status") == "REFERENCE":
        return "REFERENCE_EVIDENCE"
    if (row.get("status") != "VERIFIED" or row.get("conflicts") or row.get("conflict_count")
            or row.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION")
            or row.get("review_only") or row.get("background_only") or row.get("regional_context_only")):
        return "UNCONFIRMED_RECORD"
    if (any(not isinstance(row.get(k), str) or not row[k].strip()
                   for k in ("subject", "entity_id", "claim_key", "fact"))
            or not isinstance(row.get("source_urls"), list) or not row["source_urls"]
            or not all(isinstance(url, str) and url for url in row["source_urls"])
            or not _revisions(row)):
        return "INVALID_RECORD"
    if not matches_review_evidence(row, instant=instant):
        return "SOURCE_MISMATCH"
    return None


def _milestones(fact):
    """Count distinct, dated clauses, not repeated years, bare ranges or arbitrary numbers."""
    anchors = set()
    for clause in re.split(r"[.!?;\n]+", _norm(fact)):
        if len(re.findall(r"[^\W\d_]{2,}", clause)) < 4:
            continue
        match = re.search(r"\b(?:năm\s+|(?:\d\d?/)?\d\d?/)(\d{3,4})\b"
                          r"|\bthế kỷ\s+([ivxlcdm]+|\d{1,2})\b", clause)
        if match:
            anchors.add(match.groups())
    return len(anchors)


def inspect_answer(query, result, layer, *, instant):
    """No answer or planner input to the reader. An alert requires review, never a verdict."""
    audit = dict(version=VERSION, reader=READER, state="OUT_OF_SCOPE",
                 topics=[], matched=[], details=[], reasons=[], checked_records=0,
                 scope="NONE", dated_clauses=0,
                 retrieval={"stage": "NOT_CHECKED"}, inference={},
                 score_effect=False, publication_authorized=False)
    if layer != "STABLE_KNOWLEDGE":
        return dict(audit, retrieval=diagnose(query, layer, audit, [], instant))
    if not isinstance(query, str) or not 1 <= len(query) <= 4096 or not query.strip():
        return dict(audit, state="REVIEW", reasons=["UNREADABLE"])
    details = field_names(query)
    topics = _topics(query)
    audit.update(details=details, topics=sorted(topics))
    audit["scope"] = "QUESTION_AND_TRACE" if topics or details else "TRACE_ONLY"

    rows = result.get("knowledge_evidence")
    answer = str(result.get("answer") or "")
    state = str(result.get("data_status") or "").upper()
    full = state in {"LIVE", "VERIFIED"}
    issues, matched = set(), set()
    if not rows:
        issues.add("NO_EVIDENCE")
        rows = []
    if not isinstance(rows, list) or len(rows) > 128:
        return dict(audit, state="REVIEW", reasons=["INVALID_RECORD"])
    premises, delivered = [], []
    if len(answer) > 32000:
        return dict(audit, state="REVIEW", reasons=["UNDECIDABLE"])
    tail = answer
    for row in rows:
        try:
            problem = _trace(row, instant)
        except (LookupError, TypeError, ValueError, RuntimeError, OSError):
            problem = "SOURCE_UNAVAILABLE"
        if problem:
            issues.add(problem)
            continue
        audit["checked_records"] += 1
        tail = tail.replace(row["fact"], "")
        if not re.search(r"(?<!\w)" + re.escape(_norm(row["subject"])) + r"(?!\w)", _norm(query)):
            issues.add("SUBJECT_MISMATCH")
            continue
        if topics and row["claim_key"] not in topics:
            issues.add("WRONG_TOPIC")
            continue
        premises.append(row)
        if _norm(row["fact"]) not in _norm(answer):
            issues.add("UNBOUND_TEXT")
            continue
        delivered.append(row)
        matched.add(row["claim_key"])
        if row["claim_key"] == "topic:09":
            audit["dated_clauses"] = max(audit["dated_clauses"], _milestones(row["fact"]))
    if topics - matched:
        issues.add("MISSING_TOPIC")
    if full and rows and audit["checked_records"] == len(rows):
        from qa.evidence_assessment import _bound_text
        if not _bound_text(answer, rows):
            issues.add("UNBOUND_TEXT")
    try:
        inference = check_claims(query, details, answer, premises)
        audit["inference"] = inference
        if any(inference[k]["CONTRADICTED"] for k in ("fields", "passages")):
            issues.add("CONTRADICTED")
        if full and any(probe["verdict"] == "ENTAILED" and
                        (probe.get("synthetic_reliability") or 0) < 0.8
                        for probe in inference["checks"]):
            issues.add("LOW_SUPPORT")
        if full and inference["fields"]["UNKNOWN"]:
            issues.add("DETAIL_REVIEW")
        if full and inference["passages"]["UNKNOWN"]:
            issues.add("UNBOUND_TEXT")
    except (ValueError, LookupError, TypeError, ArithmeticError, RuntimeError):
        issues.add("UNDECIDABLE")
    if (state == "PARTIAL" and "witness_count" in details and "tổng dân số" in _norm(tail)
            and not re.search(r"chứng kiến|nhân chứng|mục kích|tận mắt", _norm(tail))):
        issues.add("WRONG_GAP")
    if full and not details and topics:
        clauses = fold(re.sub(r"\bnhững\b", "các", _norm(query)))
        if "topic:09" in topics and re.search(r"\b(?:cac|nhieu|nhung|mot so) (?:dau )?moc\b", clauses):
            if audit["dated_clauses"] < 2:
                issues.add("FEW_MILESTONES")
            else:
                # Consume only this specific coordination. Later requests still need review.
                clauses = re.sub(r"\b(?:va|kem|cung nhu) (?:cac|nhieu|nhung|mot so) (?:dau )?moc\b",
                                 "moc", clauses, count=1)
        if len(topics) > 1 and topics.issubset(matched):
            clauses = re.sub(r"\bva\b", " ", clauses, count=len(topics) - 1)
        if re.search(r"\b(?:va|kem|cung nhu|ngoai ra|them ca|con|nhung|dong thoi)\b|[,;]", clauses):
            issues.add("POSSIBLE_CLAUSE")
    if not full and not issues.difference({"NO_EVIDENCE", "MISSING_TOPIC"}):
        status = "INCOMPLETE"
    else:
        status = "REVIEW" if issues else "NO_NEW_FLAG"
    audit.update(state=status, matched=sorted(matched), reasons=sorted(issues))
    try:
        audit["retrieval"] = diagnose(query, layer, audit, delivered, instant)
    except (LookupError, TypeError, RuntimeError, OSError, ValueError):
        audit.update(state="REVIEW", reasons=sorted(issues | {"UNDECIDABLE"}))
    return audit


def summary(checks):
    """Rebuild from decision-bound rows, including rows absent in legacy reports."""
    counts, reasons, queue, skipped = Counter(), Counter(), [], 0
    generated, calibrated, probes = 0, 0, Counter()
    priority = []
    scoped_checks = []
    topic_probes = 0
    topic_checks, traced = 0, 0
    for n, check in enumerate(checks, 1):
        audit = check.get("independent_audit")
        if (not isinstance(audit, dict) or audit.get("version") != VERSION
                or audit.get("reader") != READER or audit.get("state") not in STATES):
            skipped += 1
            scoped_checks.append({})
            continue
        scoped_checks.append(check)
        counts[audit["state"]] += 1
        topic_checks += int(audit.get("scope") == "QUESTION_AND_TRACE")
        traced += int(bool(audit.get("checked_records")))
        inference = audit.get("inference", {})
        topic_probes += len(audit["retrieval"].get("probes", []))
        generated += inference.get("generated", 0)
        probes.update(inference.get("fields", {}))
        calibrated += sum(q.get("synthetic_reliability") is not None for q in inference.get("checks", []))
        if "CONTRADICTED" in audit["reasons"]:
            priority.append(n)
        if audit["state"] == "REVIEW":
            queue.append(n)
            reasons.update(k for k in audit["reasons"] if k in LABELS)
    disputed = [n for n in queue if checks[n - 1]["ok"] is True]
    result = dict(version=VERSION, reader=READER, total=len(checks), missing=skipped,
                in_scope=sum(counts.values()) - counts["OUT_OF_SCOPE"],
                question_scope=topic_checks, with_checked_records=traced,
                generated_questions=generated + topic_probes, topic_questions=topic_probes,
                detail_questions=generated, calibrated_fields=calibrated,
                field_verdicts=dict(sorted(probes.items())), stages=stage_counts(checks),
                review_order=list(dict.fromkeys(priority + disputed + queue)),
                states={key: counts[key] for key in STATES},
                reasons=dict(sorted(reasons.items())), review_rows=queue, passed_to_review=disputed,
                score_effect=False, publication_authorized=False)
    # Legacy decision-bound reports lack exact scope keys; keep their summary unchanged.
    worklist = repair_worklist(scoped_checks)
    if worklist["observed_scope_count"]:
        result["repair_worklist"] = worklist
        if worklist["groups"] and len(checks)<=5000 and len(worklist["groups"])<=5000:
            from qa.scope_flow_metrics import budgeted_repair_review
            result["budgeted_repair_review"] = budgeted_repair_review(worklist)
    ranking = ranked_review_worklist(scoped_checks)
    if ranking["covered_failed_rows"]:
        result["ranked_review_worklist"] = ranking
    from qa.scope_flow_metrics import scope_flow_metrics
    flow = scope_flow_metrics(scoped_checks)
    if flow["unique_scopes"]:
        result["scope_flow_metrics"] = flow
    return result


def note(audit):
    """Only controlled labels leave the private execution report."""
    if not isinstance(audit, dict) or audit.get("version") != VERSION or audit.get("reader") != READER:
        return ""
    if audit["state"] == "INCOMPLETE":
        return "Chưa đủ căn cứ để kiểm trọn câu"
    if audit["state"] == "NO_NEW_FLAG":
        if audit.get("scope") == "TRACE_ONLY":
            return "Chỉ đối chiếu nguồn và văn bản, chưa xét độ đủ ý"
        if audit.get("dated_clauses", 0) >= 2:
            return "Đã đối chiếu nguồn, có nhiều mốc thời gian riêng biệt"
        return "Chưa thấy cảnh báo trong phạm vi đã kiểm"
    if audit["state"] != "REVIEW":
        return ""
    messages = [LABELS[k] for k in audit["reasons"] if k in LABELS]
    fields = [DETAILS[k] for k in audit["details"] if k in DETAILS]
    return " · ".join(messages + fields) or "Cần xem lại"
