# Rà soát điểm nghẽn HDVIA 1.0 — 09/12/2026

Phạm vi: đối chiếu GitHub, Vercel, HTTP không đăng nhập, logs CI, cấu hình luồng dữ liệu. Không coi HTTP 200 hay kiểm thử mock là nghiệm thu người dùng thật.

## Quan sát trước bản sửa
- Tên miền chính: e46bc9bf6f2bec3c06642c7b3c342bb3f9f1a8c9; ứng viên c95effdc7575b41c011f70358fd86f703c93ca6a READY tại sin1, chưa chuyển traffic.
- Trang chủ, login, register và health công khai phản hồi HTTP 200; journey/destinations được redirect đến luồng xác thực, chưa kiểm tra sau đăng nhập.
- c95effd: OCR Preflight, Data Regression, Browser QA, Workspace QA, performance baseline đạt; Foundation QA và Continuous Self-QA thất bại; 2.1 Self QA và Full PC Mobile Visual QA chưa hoàn tất tại thời điểm đọc.
- Self-QA offline 195/300 (65%), ngưỡng 70%; stable knowledge 165/192, dynamic/operational 30/88, media 0/20. Các nhóm không phải nghiệm thu live, không được diễn giải là toàn bộ lỗi do kho dữ liệu. 105 câu chưa đạt cần phân tích theo từng câu.
- Kho typed seed: 510 staging, 11 production đã duyệt; 499 chưa đưa vào kho công bố. Không tự động công bố.
- Foundation gate cũ yêu cầu không có file production seed, mâu thuẫn với xuất bản có kiểm soát.
- Self-QA offline trước đây chưa đặt cấu hình nhận thức production; không được dùng điểm cũ để chứng nhận đường mới.
- API chẩn đoán trí tuệ trả dữ liệu nội bộ mà không có role guard; đã xác nhận HTTP health nội bộ trên tên miền trả metadata. Không thực hiện thao tác mutation trên site đang chạy.
- API chat vẫn gửi payload nội bộ, cần migration riêng sang whitelist và audit có phân quyền.
- Cần kiểm tra đầy đủ ảnh đúng điểm, ngày dự báo, tuyến và khoảng cách chưa biết, lịch trình ảnh/PDF trên iPhone, xác minh HDV/đối tác, đăng nhập OAuth và các module khác bằng tài khoản thử nghiệm.

## Sửa trong đợt này
- Thay điều kiện test cũ bằng kiểm thử cách ly dữ liệu staging thực tế, yêu cầu nguồn và trạng thái công bố của seed production; không giảm ngưỡng self-QA.
- Đưa production cognition (không staging, không provider mới) vào QA offline và chạy lại khi dữ liệu tri thức thay đổi.
- Bổ sung bài test đường trả lời production và phân quyền chẩn đoán vào workflow Foundation.
- Giới hạn 7 endpoint intelligence nội bộ cho ADMIN/SUPER_ADMIN; giữ API công khai và các luồng nghiệp vụ. Cần xác minh các tích hợp ngoài repo có dùng endpoint này trước khi công bố.
- Chưa promote ứng viên; kiểm thử và sửa chất lượng tri thức vẫn là cổng bắt buộc.
