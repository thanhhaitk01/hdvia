# Cảnh báo nhanh & phản hồi hệ thống — giai đoạn 1

## Ranh giới
Quick incident policy là lớp quy tắc offline, không phải API hoặc tính năng công khai. Không thu GPS nền, không lấy thông tin cá nhân từ nhật ký, không tự phát cảnh báo/đóng sự cố. Không coi OSRM là dữ liệu giao thông thời gian thực. Không ghi production, không thêm dịch vụ trả phí.

## Luồng UX dự kiến
Nút Cảnh báo nhanh trên mobile và PC, chọn loại sự cố rồi xác nhận. GPS chỉ yêu cầu khi bấm, nếu không có quyền hoặc vị trí cũ thì chọn điểm/tuyến thủ công (chờ tích hợp). Không yêu cầu ảnh; không gửi khi đang lái xe. Lỗi hệ thống có đường gửi riêng, không cần GPS. Nếu mạng mất thì thông báo chưa gửi, không báo thành công giả.

## Cổng tiếp theo
- Tích hợp auth/CSRF hiện có, idempotency theo (actor_id, request_id), quota nguyên tử trên PostgreSQL/SQLite, lưu tối thiểu, thời hạn lưu/xóa, kiểm thử quyền sở hữu và xóa tài khoản. Không dùng dữ liệu production trong QA.
- Nhận diện đúng đoạn đường, hướng và hành trình; tránh ghép các đường song song chỉ dựa trên ô vị trí. Một báo cáo chỉ là chưa kiểm chứng; nhiều người báo là tín hiệu cần rà, không tự xác nhận chính thức. Hết hạn không đồng nghĩa đường thông. Báo đã thông không tự xóa cảnh báo. Đối chiếu cảnh báo chính thức, phản hồi mâu thuẫn, thẩm quyền duyệt. Cảnh báo an toàn phải ghi rõ nguồn/trạng thái/thời điểm.
- Dùng notification hiện có cho người có hành trình thực sự liên quan, không gửi hàng loạt. Cảnh báo không điều hướng tự động. Không khẳng định xe lớn đi được khi chưa kiểm chứng.
- Lỗi kỹ thuật: mã lỗi cố định, thành phần, thời điểm, HTTP status; phân quyền admin, chống spam, không lưu body, query, token, mật khẩu, stack trace vào báo cáo người dùng. Tách lỗi tự phát hiện và báo cáo thủ công. Không tự vá production. Thử lỗi DB, mất mạng, dữ liệu cũ, gửi trùng và xung đột.
- Kiểm thử PC/mobile, quyền GPS, thao tác nhanh, thời gian phản hồi; giữ release gate hiện tại. Không tuyên bố tính năng live cho đến khi các cổng trên đạt.

Tham chiếu: https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html ; https://developer.mozilla.org/en-US/docs/Web/API/Geolocation_API ; https://theodi.org/standards-hub/data-standards/common-alerting-protocol-cap/ . Chính sách thời hạn/giới hạn là đề xuất nội bộ để kiểm thử, không phải dữ liệu giao thông chính thức.


## Cập nhật ứng viên 1.0
Đã nối lớp lưu báo lỗi riêng tư, API và giao diện có cờ mặc định tắt. Màn quản trị chỉ SUPER_ADMIN, tổng hợp loại/bộ phận và số lượng; không hiện ID người báo hoặc nội dung cá nhân. Đánh dấu đã xem theo mốc bản chụp đã ký, không xác nhận đã sửa. Thời hạn đề xuất 30 ngày; màn quản trị loại khỏi hiển thị và có thao tác xóa quá hạn rõ ràng. Chưa có lịch dọn tự động hoặc phê duyệt chính sách lưu giữ production. Chưa nghiệm thu thực tế PC/mobile, chưa bật tính năng; phần traffic/official alerts và thông báo theo hành trình vẫn mở.
