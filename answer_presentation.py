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
