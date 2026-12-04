"""HDVIA Tourism Question Bank 100K — deterministic locked corpus generator.

Exactly 100000 unique questions from 50 domains × 20 contexts × 10 intents × 10 perspectives.
This module generates the canonical corpus; it does not fabricate answers.
"""
from __future__ import annotations
import hashlib
from typing import Dict, Iterable, Iterator, List

VERSION = "100K-TOURISM-QUESTIONS-LOCKED-1.0"
DOMAIN_COUNT = 50
CONTEXT_COUNT = 20
INTENT_COUNT = 10
PERSPECTIVE_COUNT = 10
EXPECTED_COUNT = DOMAIN_COUNT * CONTEXT_COUNT * INTENT_COUNT * PERSPECTIVE_COUNT

DOMAINS = [
  "Địa lý",
  "Đơn vị hành chính",
  "Lịch sử",
  "Di sản",
  "Văn hóa",
  "Tín ngưỡng",
  "Tôn giáo",
  "Nhân vật",
  "Cộng đồng địa phương",
  "Kiến trúc",
  "Khảo cổ",
  "Làng nghề",
  "Ẩm thực",
  "Đặc sản",
  "Chợ và mua sắm",
  "Quà lưu niệm",
  "Khách sạn",
  "Lưu trú homestay",
  "Nhà hàng",
  "Dịch vụ du lịch",
  "Vận chuyển",
  "Giao thông",
  "Lộ trình",
  "Điểm trung chuyển",
  "Sân bay và nhà ga",
  "Thời tiết",
  "Khí hậu",
  "Mùa du lịch",
  "An toàn",
  "Cảnh báo khẩn cấp",
  "Biển và đảo",
  "Núi và rừng",
  "Hang động",
  "Sông hồ",
  "Sinh thái",
  "Động thực vật",
  "Bảo tồn",
  "Môi trường",
  "Du lịch cộng đồng",
  "Du lịch nông thôn",
  "Lễ hội",
  "Sự kiện",
  "Giờ mở cửa",
  "Vé và quy định tham quan",
  "Đông khách và xếp hàng",
  "Khả năng tiếp cận",
  "Gia đình",
  "Ngân sách",
  "Du lịch cao cấp",
  "Du lịch bền vững"
]
CONTEXTS = [
  "khách Việt Nam",
  "khách quốc tế",
  "HDV mới",
  "HDV nhiều kinh nghiệm",
  "đoàn gia đình",
  "đoàn người cao tuổi",
  "đoàn có trẻ em",
  "đoàn doanh nghiệp",
  "đoàn đông người",
  "khách tự túc",
  "khách đi ngắn ngày",
  "khách đi dài ngày",
  "mùa cao điểm",
  "mùa thấp điểm",
  "ngày thường",
  "cuối tuần",
  "ngày lễ",
  "trời mưa",
  "trời nắng nóng",
  "tình huống thay đổi kế hoạch"
]
INTENTS = [
  "lập lịch trình",
  "thuyết minh",
  "tư vấn trước chuyến đi",
  "kiểm tra trước khi khởi hành",
  "xử lý phát sinh",
  "so sánh lựa chọn",
  "tối ưu thời gian",
  "tối ưu chi phí",
  "chọn phương án thay thế",
  "đánh giá chất lượng"
]
PERSPECTIVES = [
  "độ chính xác dữ liệu",
  "tính cập nhật",
  "nguồn và bằng chứng",
  "trải nghiệm du khách",
  "an toàn vận hành",
  "khả năng tiếp cận",
  "tính thực tế tại hiện trường",
  "tác động môi trường",
  "giá trị văn hóa",
  "khả năng áp dụng cho HDV"
]


def normalize(q: str) -> str:
    return " ".join(q.casefold().split())


def make_question(domain: str, context: str, intent: str, perspective: str) -> str:
    return (f"Đối với {context}, khi {intent}, HDV cần xác minh {domain.to_lowercase if False else 'vấn đề ' + domain.lower()} "
            f"như thế nào để bảo đảm {perspective}, và thông tin nào cần được đối chiếu trước khi tư vấn?")


def question_id(question: str) -> str:
    return "tq:" + hashlib.sha256(normalize(question).encode("utf-8")).hexdigest()[:24]


def iter_questions() -> Iterator[Dict[str, str]]:
    seen = set()
    for domain in DOMAINS:
        for context in CONTEXTS:
            for intent in INTENTS:
                for perspective in PERSPECTIVES:
                    q = make_question(domain, context, intent, perspective)
                    key = normalize(q)
                    if key in seen:
                        raise AssertionError(f"Duplicate question: {q}")
                    seen.add(key)
                    yield {
                        "question_id": question_id(q),
                        "domain": domain,
                        "context": context,
                        "intent": intent,
                        "perspective": perspective,
                        "question": q,
                    }


def build(limit: int = EXPECTED_COUNT) -> List[Dict[str, str]]:
    if limit < 1 or limit > EXPECTED_COUNT:
        raise ValueError("limit must be 1..EXPECTED_COUNT")
    return [row for i, row in enumerate(iter_questions()) if i < limit]


def corpus_sha256(limit: int = EXPECTED_COUNT) -> str:
    h = hashlib.sha256()
    for row in build(limit):
        h.update((row["question_id"] + "|" + row["question"] + "\n").encode("utf-8"))
    return h.hexdigest()
