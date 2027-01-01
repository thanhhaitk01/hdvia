"""Export a tiny synthetic Vietnamese demonstration, with no external calls.

    python -m hdvia_neural.example /tmp/hdvia-samples.jsonl

Six training, one validation and two test cases per class. These labels are
designed to exercise the classifier and never count toward HDVIA acceptance.
"""

import argparse
import json
from pathlib import Path

EXAMPLES = {
    "semantics": {
        "RELIGION": (
            "Lịch sử Phật giáo",
            "Giới thiệu kiến trúc chùa",
            "Văn hóa tôn giáo",
            "Nghi lễ của nhà thờ",
            "Tìm hiểu đạo Phật",
            "Tín ngưỡng dân gian",
            "Lịch sử nhà thờ",
            "Chùa có những nghi lễ nào?",
            "Tìm hiểu Phật giáo ở Huế",
        ),
        "FOOD": (
            "Ẩm thực Hội An",
            "Các món ăn ngon",
            "Hương vị cao lầu",
            "Tìm hiểu cách nấu bún",
            "Món ăn địa phương",
            "Món bánh truyền thống",
            "Món ngon tại Huế",
            "Cách nấu món bún bò",
            "Văn hóa ẩm thực Đà Nẵng",
        ),
    },
    "context": {
        "REPEAT": (
            "Nhắc lại điểm vừa nói",
            "Lặp lại chặng trước đi",
            "Đọc lại tên địa điểm",
            "Nói lại một lần",
            "Tôi chưa nghe rõ, nhắc lại",
            "Cho tôi nghe lại",
            "Xin nhắc lại tên chùa",
            "Em nói lại đoạn đó nhé",
            "Nghe chưa rõ chỗ vừa nói",
        ),
        "CHANGE": (
            "Đổi sang Hội An",
            "Chuyển sang điểm mới",
            "Thay điểm thăm quan",
            "Đổi sang ngày mai",
            "Đổi điểm tập kết",
            "Chuyển chủ đề đi",
            "Thay lịch ngày mai",
            "Đổi giờ tập trung được không?",
            "Bây giờ chuyển sang điểm kế tiếp",
        ),
    },
    "relations": {
        "LOCATED_IN": (
            "Địa danh A nằm trong tỉnh nào?",
            "Điểm B nằm ở đâu?",
            "X thuộc tỉnh nào?",
            "Địa phận của địa danh này",
            "Điểm tham quan ở đâu?",
            "Bảo tàng nằm ở khu vực nào?",
            "Huyện này nằm trong tỉnh nào?",
            "Đảo này thuộc thành phố nào?",
            "Chùa đó nằm ở đâu vậy?",
        ),
        "FORMER_NAME": (
            "Tên cũ của A",
            "Xưa gọi là gì?",
            "Tên gọi trước đây",
            "Địa phương này từng tên gì?",
            "Tên cũ khu vực B",
            "Tên xưa của khu phố",
            "Từng được gọi là gì?",
            "Cho biết tên cũ của phố",
            "Tỉnh này trước đây có tên gì?",
        ),
    },
    "routing": {
        "WEATHER": (
            "Ngày mai trời có mưa?",
            "Thời tiết Đà Nẵng",
            "Dự báo nhiệt độ",
            "Sắp có bão không?",
            "Mưa ở Huế",
            "Dự báo gió ở Đà Lạt",
            "Thời tiết Huế ngày mai",
            "Ngày mai Đà Nẵng có mưa không?",
            "Bản tin dự báo thời tiết",
        ),
        "ROUTE": (
            "Tuyến đường từ A đến B",
            "Khoảng cách đến Hội An",
            "Đi đường nào",
            "Lộ trình ngắn nhất",
            "Đường đến Đà Nẵng",
            "Di chuyển mất bao lâu",
            "Tuyến đường đi Hội An",
            "Khoảng cách từ Huế đến Hội An?",
            "Đi đường nào tới Huế?",
        ),
        "ITINERARY": (
            "Lập tour Đà Nẵng",
            "Thiết kế lịch trình ba ngày",
            "Gợi ý hành trình Huế",
            "Lên kế hoạch du lịch",
            "Tour cho đoàn khách",
            "Tạo lịch trình tham quan",
            "Thiết kế tour Hội An",
            "Lập lịch trình ba ngày ở Huế",
            "Làm tour tham quan cho đoàn",
        ),
    },
    "language": {
        "COACH": (
            "Bài nói trên xe",
            "Thuyết minh trên ô tô",
            "Lời giới thiệu khi xe di chuyển",
            "Hướng dẫn đoàn trên xe",
            "Kể chuyện cho khách trên xe",
            "Lời mở đầu trên xe buýt",
            "Nói với khách khi xe chạy",
            "Viết bài thuyết minh trên xe",
            "Kể cho khách nghe lúc di chuyển",
        ),
        "ON_SITE": (
            "Thuyết minh tại điểm",
            "Bài nói tại chỗ",
            "Giới thiệu tại di tích",
            "Lời dẫn tại khu đền",
            "Đón khách ở cổng tham quan",
            "Nói khi đoàn đã đến nơi",
            "Bài nói tại điểm đón khách",
            "Thuyết minh tại chùa",
            "Đoàn đã đến nơi, nói gì?",
        ),
    },
}


def _row(head, label, index, **values):
    key = f"{head}-{label}-{index}"
    split = "train" if index < 6 else "validation" if index == 6 else "test"
    return {
        "id": key,
        "group": key,
        "head": head,
        "label": label,
        "split": split,
        "source": "synthetic",
        **values,
    }


def examples():
    for head, labels in EXAMPLES.items():
        for label, texts in labels.items():
            for i, text in enumerate(texts):
                yield _row(head, label, i, text=text)
    # Synthetic edges test numeric image input without using anyone's photos.
    for i in range(9):
        for label in ("HORIZONTAL", "VERTICAL"):
            pixels = [
                40 + 4 * i if (x if label == "VERTICAL" else y) < 4 else 220 - 3 * i
                for y in range(8)
                for x in range(8)
                for _ in range(3)
            ]
            yield _row("vision", label, i, pixels=pixels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    with options.output.open("x", encoding="utf-8") as f:
        for row in examples():
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
