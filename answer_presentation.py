"""Conservative presentation layer for existing, evidence-bound answers.

Only known internal display labels and operational boilerplate are changed.
This is not paraphrasing, semantic deduplication, or claim verification.
"""
import re

_RECORD_HEADING = re.compile(
    r"^(?P<head>• [^:\n]+?) – hồ sơ điểm đến:(?P<body>[^\n]*)$"
)
_OPERATIONAL_NOTE = (
    "Hệ thống không dùng mô tả điểm đến hoặc nội dung của chủ đề khác để thay thế dữ liệu còn thiếu."
)
_ROUTE_NOTE = re.compile(
    r"^(?P<prefix>[^\n]+: khoảng cách địa lý \d+(?:[.,]\d+)? km); "
    r"đây không phải số km đường bộ LIVE vì chưa lấy được tuyến đường bộ\.$"
)


def polish_answer_lines(lines):
    """Preserve content, scope and order. Rewrite only recognized display forms."""
    result = []
    for line in lines:
        match = _RECORD_HEADING.fullmatch(line)
        if match:
            line = match['head'] + ':' + match['body']
        elif line == _OPERATIONAL_NOTE:
            line = 'Thông tin chung về điểm đến không đủ để trả lời câu hỏi này.'
        else:
            route = _ROUTE_NOTE.fullmatch(line)
            if route:
                line = route['prefix'] + '; đây không phải khoảng cách đường bộ. Chưa có dữ liệu định tuyến để xác định thời gian di chuyển.'
        result.append(line)
    return result


def present_answer(result, question=None):
    """One conservative final presentation for specialist, typed and legacy output.

    Never truncate, rewrite evidence, remove factual repetitions or change a
    reliability status. Only known complete display forms are transformed.
    """
    if not isinstance(result, dict):
        return result
    text=result.get("answer")
    if not isinstance(text,str) or not text.strip():
        return result
    # Keep line boundaries and all substantive text; use split with explicit
    # newline so the operation is idempotent even with trailing blank lines.
    rendered="\n".join(polish_answer_lines(text.split("\n")))
    from language_core import response_editorial_contract
    return {**result, "answer":rendered,
            "response_editorial_contract":response_editorial_contract(
                rendered, question if isinstance(question,str) else result.get("query") or result.get("question"),
                result.get("intent"), result.get("data_status"))}
