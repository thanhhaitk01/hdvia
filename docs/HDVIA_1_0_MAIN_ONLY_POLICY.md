# HDVIA 1.0 — một nhánh chính

Chỉ đạo 07/12/2026: sau khi hợp nhất đầy đủ, chỉ giữ nhánh main. Không tự tạo nhánh mới khi chưa có yêu cầu rõ ràng của chủ dự án. Tận dụng PR #61 hiện có để chuyển các phần cần thiết. Mỗi phiên bản nâng cấp được phê duyệt sau 1.0 chỉ dùng một nhánh phát triển duy nhất, kiểm thử, hợp nhất vào main rồi xóa nhánh. Chưa khởi động PROJECT 180. Không xem chính sách này là cơ chế khóa quyền GitHub đã được bật.

## Phạm vi và cổng nghiệm thu
- UI gốc PC/Mobile, nhận diện và tư duy, thuyết minh, dữ liệu xác minh, đa tuyến/ngày, thời tiết, hình ảnh, phương án B, phân quyền và cuộc thi.
- 26 quy trình tự động hiện hữu (01–26): kiểm chứng runtime, giới hạn nguồn lực, lưu trạng thái, không chi phí AI phát sinh, không tự cấp quyền hoặc công bố dữ kiện chưa xác minh. Self-Update và tham vấn chưa nghiệm thu giữ khóa.
- Tối ưu tốc độ thực tế, kiểm thử hồi quy cùng SHA; formal_acceptance giữ LOCKED/NO-GO cho đến khi có bằng chứng đầy đủ theo Issue #59.
- Trước khi xóa mỗi nhánh: đối chiếu mã nguồn, dữ liệu, test và workflow; xác nhận công việc đã chuyển hoặc chủ động loại bỏ theo phạm vi, giữ SHA/đường phục hồi; không xóa main. Không dùng số commit làm bằng chứng tương đương tính năng.
- Workflow vận hành và hồi quy phải hỗ trợ main, không phụ thuộc nhánh đã xóa. Các workflow QA cũ có artifact/branch cố định phải được hòa giải trước khi dọn nhánh. Hạn chế CI do cập nhật dữ liệu tự động liên tục, không giảm cổng chất lượng.

Trạng thái: đang tích hợp, chưa nghiệm thu và chưa xóa nhánh. Theo dõi tại Issue #59 và PR #61.

## Hai quy trình mở rộng theo chỉ đạo 08/12/2026
- 27: Điều phối tự tiến hóa PROJECT 180, lập kế hoạch từ kết quả QA theo SHA; mốc ngày là mục tiêu, không phải quyền nâng phiên bản. Giữ khóa khởi động đến sau nghiệm thu/phát hành 1.0 và phê duyệt.
- 28: Tự phục hồi có giới hạn; tái sử dụng retry/checkpoint hiện hữu, đồng bộ Git không force-push, bảo toàn patch trong runner khi có xung đột, chỉ lưu chẩn đoán không chứa nội dung trên repo công khai; chạy lại trên main mới, không tự hòa giải dữ liệu mâu thuẫn. Lỗi cần sửa mã chỉ tạo kế hoạch ứng viên và kiểm thử, không tự sửa/deploy production.
- Tổng danh mục 28; giữ nguyên danh mục lịch sử 26 và chứng cứ cũ. Các mục 27–28 cần bằng chứng riêng; không tự cấp quyền, tự thay đổi database, tự công bố hoặc phát sinh chi phí AI. Không mở nhánh mới. Chỉ chạy quy trình kiểm thử/báo cáo trên runner hiện hữu.
