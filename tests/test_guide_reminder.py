import pytest
from guide_reminder import timed_reminder


@pytest.mark.parametrize("message, parts", [
    ("Soạn tin nhắn ngắn nhắc đoàn tập trung lúc 6h30 sáng mai tại sảnh khách sạn.", ("06:30", "ngày mai", "sảnh khách sạn")),
    ("Viết giúp tôi lời nhắc đoàn tập trung ở cổng số 3 lúc 5 giờ 15 chiều nay.", ("17:15", "cổng 3", "hôm nay")),
    ("Viết thông báo bằng tiếng Anh cho khách tập trung tại sảnh khách sạn lúc 07:00 ngày mai.", ("07:00", "hotel lobby", "tomorrow")),
    ("Draft a short reminder to meet at gate B2 at 8:45 pm tomorrow.", ("20:45", "gate B2", "tomorrow")),
    ("Please remind everyone to gather in the hotel lobby at 6:05 tomorrow morning.", ("06:05", "hotel lobby", "tomorrow")),
    ("Soạn tin nhắn song ngữ nhắc khách tập trung tại cổng chính lúc 9h.", ("09:00", "cổng chính", "main gate")),
    ("Nhắc đoàn có mặt tại bãi đỗ xe lúc 16:00.", ("bãi đỗ xe", "16:00")),
    ("Viết lời nhắc tập trung tại sảnh lễ tân.", ("mấy giờ",)),
    ("Soạn tin nhắn nhắc đoàn tập trung lúc 7h.", ("ở đâu",)),
])
def test_meeting_reminders(message, parts):
    answer = timed_reminder(message)
    assert answer and all(part in answer for part in parts), answer


@pytest.mark.parametrize("message", [
    "Nhắc đoàn tập trung tại sảnh 09:30 hoặc 10:00",
    "Viết thông báo tập trung lúc 25:30 tại sảnh",
    "Nhắc khách tập trung tại cổng 1 trước 6h",
    "Soạn tin nhắn tập trung tại sảnh lúc 08:00, nhớ mang hộ chiếu",
    "Tập trung ở Huế lúc 7h",
    "Nhắc khách tập trung tại cổng 1 hay cổng 2 lúc 7h?",
    "Write a reminder to meet at gate A at 09:60",
    "Thuyết minh về Hà Nội",
    "Nhắc đoàn tập trung ở sảnh lúc 8h ngày 22/12/2026",
])
def test_do_not_guess_or_drop_constraints(message):
    assert timed_reminder(message) is None


def test_optional_word_limit_is_respected():
    request = "Write a short English message reminding guests to meet in the hotel lobby tomorrow at 7:30 am."
    answer = timed_reminder(request + " Under 12 words.")
    assert answer and "07:30" in answer and len(answer.split()) < 12
    assert timed_reminder(request + " Under 4 words.") is None
    vi = "Soạn giúp tôi lời nhắc tập trung ở sảnh lúc 7h tối mai, không quá 20 từ."
    assert "19:00" in timed_reminder(vi)
