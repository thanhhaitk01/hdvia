"""One read-only HDVIA scorecard. Never calls the model or issues a release."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from qa.score_policy import RUBRIC_VERSION, TOTAL, REFERENCE_TOTAL, summary
from qa.selfqa_quality_gate import evaluation_identity
from qa.retrieval_diagnostics import LABELS as STAGES
from qa.independent_review import note, summary as independent_summary
from qa.selfqa_technical import content_receipt, execution_receipt
from self_qa_loop import evidence_layer, release_gate_failures
from selfqa_catalog import catalog, reference_catalog

LAYERS = {
    "STABLE_KNOWLEDGE": "Tri thức ổn định",
    "DYNAMIC_OR_OPERATIONAL": "Thông tin thay đổi và vận hành",
    "MEDIA_REVIEW": "Hình ảnh",
}
DOMAINS = {
    "GEOGRAPHY": "Địa lý", "HISTORY": "Lịch sử", "CULTURE": "Văn hóa",
    "RELIGION": "Tôn giáo", "FOOD": "Ẩm thực", "FESTIVAL": "Lễ hội",
    "CURRENT": "Hiện trạng", "EVENT": "Sự kiện", "ROUTE": "Tuyến đường",
    "SERVICE": "Dịch vụ", "TOURISM": "Du lịch", "MEDIA": "Hình ảnh",
    "WEATHER": "Thời tiết", "GUIDE": "Thuyết minh", "ARCHITECTURE": "Kiến trúc",
    "PEOPLE": "Nhân vật", "SAFETY": "An toàn", "RELATIONSHIPS": "Liên hệ",
}
STATUS = {"UNKNOWN": "Chưa đủ dữ liệu", "PARTIAL": "Mới trả lời một phần",
          "REFERENCE": "Chưa đủ ý hoặc căn cứ", "ESTIMATE": "Ước tính thiếu thông tin"}
REFERENCE = {"INSUFFICIENT_DATA": "Chưa đủ dữ liệu", "FACT_MISMATCH": "Sai nội dung hoặc chủ thể",
             "EVIDENCE_GAP": "Thiếu chứng cứ", "PASS": "Đạt"}


def build(report, observations, expected_sha, *, expected_tree=None):
    """Consume one complete run, retaining only public prompts and controlled labels."""
    if not isinstance(expected_sha, str) or not re.fullmatch(r"[a-f0-9]{40}", expected_sha):
        raise ValueError("Missing source revision")
    if report.get("review_version") != RUBRIC_VERSION:
        raise ValueError("Scorecard requires the current evaluator")
    receipt = execution_receipt(report, observations, expected_sha)
    if receipt["errors"] or receipt["executed"] != TOTAL:
        raise ValueError("Invalid execution, reference set or checkout")
    instant = datetime.fromisoformat(report["generated_at"])
    if instant.utcoffset() is None or instant > datetime.now(timezone.utc):
        raise ValueError("Invalid observation time")
    checks = report["quality_checks"]
    groups = {key: Counter(passed=0, total=0) for key in LAYERS}
    rows = []
    for n, (question, check, obs) in enumerate(zip(catalog(), checks, observations["answers"], strict=True), 1):
        domain = check["domain"]
        layer = evidence_layer(question, domain)
        passed = check["ok"]
        groups[layer].update(total=1, passed=int(passed))
        reason = "Đạt" if passed else STATUS.get(obs["data_status"], "Cần kiểm tra")
        if not passed and domain == "ROUTE" and obs["data_status"] == "ESTIMATE":
            reason = "Ước tính chưa đủ ý"
        rows.append([str(n), layer, DOMAINS.get(domain, "Khác"), question, passed, reason])
    refs = report["reference_checks"]
    if refs.get("evaluation") != evaluation_identity():
        raise ValueError("Different reference or source policy")
    binding = content_receipt(report, observations, expected_sha, expected_tree)
    audit = independent_summary(checks)
    if "independent_review" in report and report["independent_review"] != audit:
        raise ValueError("Independent review totals do not match the bound checks")
    outcomes = {r["case_id"]: r["status"] for r in refs["cases"] + refs["independent"]["cases"]}
    if len(outcomes) != REFERENCE_TOTAL:
        raise ValueError("Incomplete reference set")
    for key, question, context in reference_catalog():
        status = outcomes[key]
        rows.append([key, "REFERENCE", "Tham chiếu", question, status == "PASS", REFERENCE[status]])
    score = summary(receipt["executed"], sum(x["passed"] for x in groups.values()),
                    sum(s == "PASS" for s in outcomes.values()))
    failures = release_gate_failures(report, expected_sha)
    fraction = round(score["content"] / TOTAL, 4)
    if (score["content"] != report["passed"] or score["meets_quality"] != (not failures)
            or report.get("pass_rate") != fraction or report.get("quality_score") != fraction):
        raise ValueError("Inconsistent content results")
    return {"score": score, "layers": [{"code": k, "label": LAYERS[k], **v} for k, v in groups.items()],
            "target_sha": expected_sha, "target_tree": expected_tree, "generated_at": instant.isoformat(), "rows": rows,
            "content_receipt": binding,
            "independent_review": audit,
            "review_stages": [_stage_code(row) for row in checks],
            "review_notes": [note(row.get("independent_audit")) for row in checks],
            "evaluation": evaluation_identity(), "failures": failures, "scope": "ISOLATED",
            "web_acceptance": "PENDING", "formal_acceptance": "LOCKED",
            "release_authorized": False, "deployment_authorized": False}


def _stage_code(row):
    # Public exports carry codes and controlled labels only. NO source text, query fragments or probe IDs.
    stage = (row.get("independent_audit") or {}).get("retrieval", {}).get("stage")
    return stage if stage in STAGES else "NOT_CHECKED"


def markdown(card):
    s = card["score"]
    lines = ["### HDVIA 1.0 · Bảng chấm điểm", "",
             f'**Nội dung đạt {s["content"]}/{s["total"]} ({s["pct"]})** · '
             f'Cần thêm {s["shortfall"]} câu để đạt ngưỡng {s["required"]}.', "",
             "| Hạng mục | Kết quả |", "| --- | ---: |"]
    lines += [f'| {r["label"]} | {r["passed"]}/{r["total"]} |' for r in card["layers"]]
    lines += [f'| Tham chiếu bắt buộc | {s["references"]}/{s["reference_total"]} |',
              f'| Thực thi kỹ thuật | {s["technical"]}/{s["total"]} |',
              "| Kiểm tra trên web | Chưa xác nhận |", "",
              "Chẩn đoán cách ly, không dùng để quyết định phát hành. Kết quả kỹ thuật và tham chiếu không cộng vào điểm nội dung.",
              f'Bản kiểm thử `{card["target_sha"]}` · Chưa cấp quyền phát hành.']
    audit = card.get("independent_review")
    if audit:
        lines += ["", "#### Kiểm tra độc lập", "",
                  f'Khớp phạm vi {audit["in_scope"]}/{audit["total"]} câu. '
                  f'Nhận diện chủ đề hoặc yêu cầu cụ thể ở {audit["question_scope"]} câu, '
                  f'đối chiếu được ít nhất một bản ghi ở {audit["with_checked_records"]} câu. '
                  f'Cần xem lại {len(audit["review_rows"])} câu, '
                  f'trong đó có {len(audit["passed_to_review"])} câu đang đạt. '
                  f'Thiếu biên nhận kiểm phụ ở {audit["missing"]} câu. Điểm nội dung giữ nguyên.']
        lines += ["", "#### Phân loại các câu chưa đạt", "", "| Dấu hiệu | Số câu |", "|---|---:|"]
        lines += [f'| {STAGES[k]} | {v} |' for k, v in audit["stages"]["not_passed"].items()]
        lines += ["", "Đối chiếu trong phạm vi kho của lượt chạy. Cùng chủ đề chưa chứng minh đúng dữ kiện.",
                  f'Đã sinh {audit["generated_questions"]} câu kiểm ngược và có số liệu hiệu chỉnh thử cho {audit["calibrated_fields"]} ý.']
    return "\n".join(lines) + "\n"


def html(card):
    from html import escape
    from zoneinfo import ZoneInfo
    instant = datetime.fromisoformat(card["generated_at"]).astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
    s = card["score"]
    fields = {k: str(v) for k, v in s.items()}
    fields.update(sha=card["target_sha"][:8], time=instant.strftime("%d/%m/%Y · %H:%M"),
                  phase="Đạt mức kiểm thử" if s["meets_quality"] else "Chưa đạt",
                  needed=f'Cần thêm {s["shortfall"]} câu để đạt ngưỡng' if s["shortfall"] else "Đã đạt ngưỡng nội dung",
                  complete="Đạt" if not s["missing_references"] else f'Còn thiếu {s["missing_references"]} ca',
                  progress=str(100*s["content"]/s["total"]), goal=str(100*s["required"]/s["total"]))
    for i, item in enumerate(card["layers"]):
        fields.update({f"{i}_{key}": str(v) for key, v in item.items()})
        fields[f"{i}_progress"] = str(100*item["passed"]/item["total"] if item["total"] else 0)
        fields[f"{i}_missed"] = str(item["total"] - item["passed"])
    audit = card.get("independent_review") or {}
    queue = set(audit.get("review_rows", []))
    fields.update(in_scope=audit.get("in_scope", 0), checks_missing=audit.get("missing", TOTAL),
                  pending=len(queue), disputed=len(audit.get("passed_to_review", [])))
    fields.update(question_scope=audit.get("question_scope", 0), traced=audit.get("with_checked_records", 0))
    notes = card.get("review_notes", [])
    stages = card.get("review_stages", [])
    rows = []
    for i, row in enumerate(card["rows"]):
        key = stages[i] if i < len(stages) else ""
        extra = STAGES.get(key, "") if key not in {"TRACE_FOUND", "NOT_CHECKED"} else ""
        rows.append(row + [notes[i] if i < len(notes) else "", i + 1 in queue, key, extra])
    stage_buttons = []
    for key, count in sorted(audit.get("stages", {}).get("not_passed", {}).items(),
                             key=lambda item: (-item[1], item[0])):
        if key in STAGES:
            stage_buttons.append(f'<button data-stage="{key}"><b>{int(count)}</b>{escape(STAGES[key])}</button>')
    fields.update(question_checks=audit.get("generated_questions", 0),
                  calibrated=audit.get("calibrated_fields", 0))
    template = Path(__file__).with_name("scorecard.html").read_text(encoding="utf-8")
    out = re.sub(r"@@(\w+)@@", lambda m: escape(str(fields[m[1]])), template)
    out = out.replace("<!--STAGES-->", "".join(stage_buttons))
    return out.replace("/*ROWS*/", json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c"))
