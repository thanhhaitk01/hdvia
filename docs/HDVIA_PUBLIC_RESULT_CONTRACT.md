# HDVIA 1.0 — Quy chuẩn kết quả dành cho người dùng

Áp dụng cho mọi chức năng, trên web PC/mobile và các giao diện công khai sau này.

## 1. Nguyên tắc bắt buộc

Người dùng nhập yêu cầu, nhận kết quả hữu ích và chính xác; không phải tham gia vào quy trình kỹ thuật của HDVIA.
Phân tách ba lớp: thu thập/xử lý và kiểm chứng nội bộ; dữ liệu nghiệp vụ đã kiểm soát; kết quả công khai.
Không hiển thị tên API, nhà cung cấp kỹ thuật, cấu hình, log, mã lỗi nội bộ, chi tiết định tuyến câu hỏi, OCR, discovery, pipeline, kho trung gian, dữ liệu ứng viên, thao tác tự học hoặc hồ sơ kiểm thử như một phần câu trả lời.
Không đưa dữ liệu nội bộ vào HTML, JSON nhúng, API giao diện người dùng, tệp xuất hay phản hồi lỗi. Chỉ chuyển các trường cần thiết qua danh sách cho phép ở từng chức năng. Không coi CSS ẩn là biện pháp bảo mật.
Nhật ký, nguồn gốc, bằng chứng, phiên bản, lý do loại dữ liệu và QA vẫn được lưu ở tầng nội bộ; chỉ quản trị viên/luồng kỹ thuật có quyền phù hợp được truy cập.
Không bỏ thông tin bắt buộc về quyền riêng tư, giấy phép, tác giả ảnh/bản đồ, nguồn công khai cần thiết để kiểm tra thông tin quan trọng, ngày cập nhật, phạm vi dự báo và độ bất định thực tế. Không giả vờ biết khi thiếu căn cứ. Không tự chấm điểm hoặc kết luận an toàn khi thiếu điều kiện.

## 2. Quy chuẩn từng chức năng

| Chức năng | Kết quả công khai | Nội bộ |
|---|---|---|
| Hành Trình AI / hội thoại | Trả lời đúng yêu cầu, ngữ cảnh, gợi ý liên quan | Bộ nhận diện, định tuyến, truy vết, bằng chứng |
| Điểm đến / tri thức / thuyết minh | Nội dung đúng đối tượng, lịch sử, văn hóa, trải nghiệm và giới hạn thông tin | Nguồn thu thập, hồ sơ kiểm chứng, dữ liệu chờ duyệt |
| Hành trình / phương án dự phòng | Chương trình theo ngày, km/phút ước tính, cảnh báo, phương án khả thi | Phân tích tuyến, mô hình, quy tắc xếp hạng, log |
| Thời tiết / rủi ro | Ngày dự báo, nhiệt độ, mưa, gió, cảnh báo, khuyến nghị và mức độ bất định | API, cache, gọi lại, kiểm thử nhà cung cấp |
| Bản đồ / ảnh | Điểm, tuyến, ảnh đúng đối tượng, ghi công bắt buộc | Bộ phân giải, xử lý ảnh, thuật toán và nhật ký |
| Đính kèm | Tệp trong khung nhập, gửi, kết quả hoặc lỗi ngắn có hướng xử lý | OCR, phân tích tệp, trích xuất, giới hạn tài nguyên |
| Kết nối / hồ sơ / đánh giá | Thông tin và trạng thái cần thiết theo quyền | Xác minh, dữ liệu định danh không cần công khai, kiểm toán |
| Thi và vinh danh | Đề thi, thời gian, kết quả, quy tắc công bằng | Sinh câu hỏi, đáp án chưa công bố, phân tích chất lượng |
| Quản trị | Kiểm soát theo quyền, nhật ký phục vụ vận hành | Không chuyển các trường quản trị sang giao diện công khai |

## 3. Cổng nghiệm thu

Kiểm tra từng chức năng bằng người dùng thường trên PC/mobile; kiểm tra HTML, JSON, lỗi, tệp xuất và phân quyền truy cập bằng API trực tiếp. Kiểm tra đồng thời nội dung đúng, thiếu dữ liệu không bị biến thành sự thật, ghi công bắt buộc còn nguyên, không có trạng thái hoặc truy vết nội bộ trong kết quả người dùng.
Giữ hợp đồng kỹ thuật cho QA/quản trị bằng đường truy cập có phân quyền, không giảm chất lượng kiểm thử để đạt cổng.
Việc có quy chuẩn này không đồng nghĩa đã hoàn tất chuyển đổi toàn bộ API. Mỗi chức năng chỉ được đánh dấu đạt sau khi kiểm tra thực tế.

## 4. Hiện trạng triển khai

- Đã loại bỏ bảng bằng chứng kỹ thuật tự động dựng trong kết quả chat; giữ thông tin nghiệp vụ và ghi công ảnh/bản đồ.
- Cần chuyển đổi lớp phản hồi hội thoại và các API chức năng sang dữ liệu công khai theo danh sách cho phép; bảo toàn QA nội bộ bằng giao diện kiểm toán riêng.
- Cần rà soát toàn bộ trang chức năng và các endpoint chẩn đoán trước khi chốt phát hành.
