# HDVIA Beta 1.90.3.4 – Continuous Learning Center

## Mục tiêu
Bổ sung màn hình quản trị để quan sát trực tiếp chuỗi Continuous Knowledge & Media Learning 24/7.

## Bổ sung
- Trung tâm `/admin/hoc-hoi-cap-nhat`.
- Thống kê lần chạy gần nhất: mục tiêu, dữ liệu mới, trùng, lỗi, knowledge/core/media/lineage changes, material changes.
- Thống kê tổng knowledge/media tự động.
- Trạng thái learning worker và backlog tác vụ.
- Danh sách nguồn đã ghi nhận trạng thái.
- 12 knowledge gần nhất và 12 media gần nhất.
- Hiển thị lỗi thu thập thay vì che giấu.
- API quản trị `/api/v1/admin/continuous-learning/status`.
- Giữ nguyên chính sách provenance: ACTIVE/reference không đồng nghĩa human-certified fact.
- Cập nhật version `1.90.3.4`.

## Không thay đổi
- UI công khai và module đã chốt.
- Cơ chế thu thập 24/7 hiện tại.
- Kiến trúc warehouse hiện có.
- Không tự huấn luyện lại mô hình AI nền.
