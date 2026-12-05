# HDVIA BETA 2.0

## Tourism Intelligence Platform

HDVIA BETA 2.0 là cột mốc chuyển từ nền tảng AI du lịch nhiều lớp sang kiến trúc **Tourism Intelligence Platform**.

### Trạng thái
- Phiên bản hiển thị: **HDVIA BETA 2.0**
- Giao diện: giữ nguyên Unified UI + Permissions đã được phê duyệt
- Tri thức: liên tục thu thập, chuẩn hóa, xác thực, ghi nhớ và cập nhật
- Dữ liệu bên ngoài: không tự động trở thành dữ liệu VERIFIED nếu chưa qua governance

### Các lớp trí tuệ chính
- Entity Registry
- Knowledge Graph
- Knowledge Memory
- Source Trust
- Conflict Resolution
- Media Intelligence
- Journey Reasoning
- Self-QA
- Knowledge Coverage
- Continuous Knowledge & Media Learning
- Weather / Route / Plan B intelligence

### Nguyên tắc
1. Dữ liệu có nguồn gốc và trạng thái rõ ràng.
2. Dữ liệu cũ không bị ghi đè mù; thay đổi được ghi nhận theo phiên bản.
3. Nguồn ngoài được phân biệt với dữ liệu đã xác thực.
4. Workflow độc lập và có khả năng phục hồi khi một nguồn/API gặp lỗi.
5. Không thay đổi UI/module đã chốt nếu chưa được phê duyệt.

### Kiểm tra phát hành
Chạy:

```bash
python release_qa.py
pytest -q
```

Bản GitHub-ready chỉ được đóng gói sau khi kiểm tra release contract, runtime version, artifact và test suite đạt yêu cầu.


## HDVIA Championship (2.4.3.0)

- Phòng thi chỉ hiển thị vào Chủ nhật, 20:00–21:00 theo giờ Việt Nam.
- Người dùng đã đăng nhập có thể bắt đầu bất kỳ lúc nào trong khung giờ; thời hạn kết thúc cố định 21:00.
- Mỗi tài khoản có một lượt thi mỗi tuần; đề gồm 200 câu theo bốn mức độ.
- Khi đã bắt đầu, các trang và API HDVIA khác bị khóa cho tài khoản đó đến khi phiên thi kết thúc; dữ liệu trả lời được lưu phía máy chủ.
- Sáu tháng đầu mở cho tài khoản người dùng; sau giai đoạn này, dự thi chính thức yêu cầu hồ sơ HDV được xác minh.
- Ngân hàng đề chỉ sử dụng câu hỏi được quản trị viên đánh dấu VERIFIED và có nguồn HTTPS; cần nạp đủ số lượng theo từng mức độ trước khi mở thi.
- Đây là tính năng mới, được tích hợp theo hướng bổ sung và không thay thế các module HDVIA hiện hữu.
