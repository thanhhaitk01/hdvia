# HDVIA Real-World Readiness

## Mục tiêu

Chuyển HDVIA từ trạng thái hardened beta sang khả năng vận hành thực tế có kiểm soát.

Đây là cổng ra mắt, không phải bảng thành tích. Không được đánh dấu PASS nếu chưa có bằng chứng kiểm thử.

## Sáu cổng bắt buộc

| Cổng | Mục tiêu đề xuất | Bằng chứng |
|---|---:|---|
| Ổn định hệ thống | ≥ 99% | release QA, regression, deployment health |
| Trí tuệ & evidence | ≥ 90% | live research + evidence validation |
| Tuyến thực tế | ≥ 95% | route/itinerary matrix |
| Pilot HDV | ≥ 90% | phản hồi thực địa + đóng lỗi |
| Giám sát | 100% | health check + cảnh báo + observability |
| Khôi phục | 100% | rollback + backup/restore drill |

Các tỷ lệ trên là ngưỡng mục tiêu cần đạt, không phải kết quả hiện tại.

## Trình tự

Harden → Real-world Matrix → Pilot → Public Beta → Official

Không quảng cáo đại trà khi chưa qua pilot.

## Nguyên tắc

- Thiếu bằng chứng = chưa PASS.
- Dữ liệu không xác minh = không được coi là sự thật.
- Một tuyến chạy tốt không chứng minh toàn hệ thống sẵn sàng.
- Lỗi nghiêm trọng phải chặn release.
- Mọi kết quả phải có lịch sử và có thể truy vết.
