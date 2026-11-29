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
