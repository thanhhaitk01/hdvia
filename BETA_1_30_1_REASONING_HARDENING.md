# HDVIA Beta 1.30.1 — Reasoning Hardening

## Mục tiêu
Củng cố 5 nhóm lỗi của Hành Trình AI: nhận diện, tri thức, intelligence, kinh nghiệm HDV và chất lượng dữ liệu.

## Thay đổi logic
- Tách `Travel Context` khỏi tên điểm để không suy luận dựa trên toàn bộ câu hỏi một cách mơ hồ.
- Giữ nguyên nhiều chiều yêu cầu của câu hỏi: lịch sử, thời tiết, rủi ro, thuyết minh, Plan B...
- Chỉ đưa các đặc điểm đoàn được nói rõ vào decision engine; không suy diễn hành vi/khẩu vị/tôn giáo theo quốc tịch.
- Bổ sung `reasoning.status`: READY / PARTIAL_DATA / KNOWLEDGE_BOUNDARY / CONFLICT_REQUIRES_VERIFICATION.
- Bổ sung bằng chứng tri thức vào pipeline Travel Brain để theo dõi nguồn, thời gian và mâu thuẫn.
- Khi có xung đột nguồn, giữ trạng thái UNRESOLVED và yêu cầu kiểm chứng thay vì tự chọn.
- Bổ sung temporal guard cho dữ liệu kế hoạch/hết hạn.
- Decision Engine nhận thêm trạng thái mở cửa, crowd, nhóm quốc tế, quỹ thời gian và accessibility.
- Route/Time Decision không dùng thời gian tham quan danh nghĩa làm thời gian thực tế khi có crowd/rủi ro.
- HDV Brief có các mức kể chuyện 3/7/15 phút và câu hỏi khách thường gặp.
- Không biến kinh nghiệm HDV thành sự thật lịch sử.

## QA
- Full test suite: **63 passed, 8 subtests passed**.
- Release QA: **PASS**.
- Secret scan: **PASS**.
- Runtime version sync: **PASS**.
- Forbidden artifact scan: **PASS**.

## Quy tắc phát hành
Chưa thay đổi UI/module. Bản này ưu tiên sửa logic và khả năng suy luận của Hành Trình AI trước khi tối ưu giao diện.
