# HDVIA Design System 1.1 — Bổ sung đã chốt cho Giai đoạn 3
Ngày 19/12/2026 | Dành cho Codex khi được giao triển khai.

## Phạm vi và điều kiện
- Kế thừa bản gốc HDVIA-1.0-Thiet-ke-giao-dien.html (Library: libfile_7003577c8d0c819182b7fce814191a2c), đủ 11 màn hình và toàn bộ quy chuẩn. Bản bổ sung này không thay thế tệp HTML gốc.
- Đối chiếu HEAD nhánh 1.0 và hồ sơ nghiệm thu Giai đoạn 1–2 trước khi triển khai. Không bắt đầu GĐ3 khi còn HOLD. Không sửa main, không deploy, không kích hoạt nguồn/worker/dữ liệu thật, không phát sinh dịch vụ trả phí nếu chưa được duyệt.
- Giữ nhận diện navy/cyan, logo chính thức, 4 ô trang chủ, 3 không gian Khám phá/Tác nghiệp/Kho nghề. Không khẩu hiệu hoặc copy dư thừa, không mô phỏng GPT hoặc trang bán tour. Không hiển thị nhật ký kỹ thuật cho người dùng.
- Không thay đổi backend hoặc phân quyền đã nghiệm thu; nếu thiếu hợp đồng API thì ghi rõ, đề xuất tích hợp nhỏ và kiểm thử, không giả lập kết quả thật.

## Giao diện thích ứng theo trí tuệ
- Một ô yêu cầu AI dùng chung; xác định bố cục từ ý định, thực thể, phạm vi, dữ liệu và ngữ cảnh có cấu trúc do bộ não cung cấp, không dùng regex frontend để giả nhận diện.
- Hồ sơ tỉnh/thành/điểm, nhân vật, lịch sử, văn hóa, ẩm thực/công thức, giải thích trực tiếp, so sánh, tour và thuyết minh. Hỏi lại khi nhập mơ hồ; nhiều ý định có thể kết hợp các thành phần phù hợp.
- Giữ ngữ cảnh liên tục khi hỏi tiếp, thay đổi yêu cầu, trở lại tour. Các công cụ thời tiết, bản đồ, dịch vụ, giao thông, rủi ro xuất hiện theo nhu cầu hoặc cảnh báo; vẫn mở thủ công được.
- Tác nghiệp: bảo toàn toàn bộ lịch gốc, ngày/chặng/điểm/hoạt động, làm nổi bật điểm đang làm việc. Đề xuất điều chỉnh và phương án B riêng, người dùng xác nhận trước thay đổi; không tự đổi lịch.
- Thuyết minh do AI biên soạn từ tri thức đủ điều kiện, không dùng bài tĩnh hoặc bê nguyên văn; tại điểm, trên xe, chuyển chặng, tỉnh/thành. Điều chỉnh thời lượng, khách, ngôn ngữ, giọng kể; bài đầy đủ/ghi nhớ nhanh/đọc lớn; lưu, sửa, sao chép và phiên bản.
- Dữ liệu động hiển thị thời điểm cập nhật, phân biệt hiện hành, dự báo, ước tính, cũ, thiếu/hết hiệu lực; không điền dữ liệu giả. Ảnh và bản đồ tuân thủ cổng kiểm chứng/giấy phép/chủ quyền đã chốt; chi tiết căn cứ khi cần xác minh, không bày log.
- Cá nhân hóa có đồng ý, ghi nhớ tùy chọn; ngoại tuyến chỉ đọc tài liệu đã lưu, ghi rõ dữ liệu động chưa cập nhật; phản hồi báo sai/bổ sung/chỉnh sửa có kiểm duyệt, không tự xuất bản tri thức.
- Bảo vệ riêng tư, phân quyền backend, trạng thái hồ sơ HDV theo quy trình 13; kho nghề, thi/vinh danh và các chức năng đã chốt không bị cắt bỏ.
- Quản trị riêng: sức khỏe 28 quy trình; chất lượng trí tuệ (đánh giá độc lập); kho tri thức; kiểm duyệt; Project 180/cải tiến có giám sát; hiệu suất và ngân sách. Chỉ thao tác theo quyền, không vượt cổng kiểm duyệt.
- Chuẩn bị mở rộng giọng nói, GPS tự nguyện, đa ngôn ngữ, nhận diện ảnh, cảnh báo và nhiều nhiệm vụ; tính năng chưa có bằng chứng hoạt động không được hiển thị như đã hoạt động.

## Typography và dễ đọc (chủ dự án đã duyệt)
Font chính Be Vietnam Pro, hỗ trợ dấu tiếng Việt, fallback sans-serif dễ đọc. Dùng trọng lượng vừa/phù hợp vai trò, ít kiểu font, không chữ quá mảnh.
| Thành phần | PC | Mobile |
|---|---|---|
| Tiêu đề chính | 32–36 px | 26–30 px |
| Tiêu đề nội dung | 24–28 px | 22–24 px |
| Tiêu đề phụ | 20 px | 18–20 px |
| Nội dung AI | 17–18 px | 17–18 px |
| Bài thuyết minh | 19–20 px | 19–20 px |
| Nút chức năng | 16 px | 16 px |
| Thông tin phụ | 14 px | 14 px |
| Đọc chuyên dụng | 24–36 px | 22–32 px |

- Khoảng cách dòng nội dung 1,6–1,8; không ép nhỏ chữ để nhồi nội dung. Phân cấp rõ bằng cỡ, độ đậm, khoảng trắng. Không chữ xám quá nhạt.
- Cỡ chữ linh hoạt, tôn trọng thiết lập hệ thống và phóng to trình duyệt. Chế độ đọc chỉnh cỡ chữ, nền sáng/tối, lưu sở thích; không mất nội dung khi đổi chế độ. Nút dễ chạm tối thiểu 44 px, cảnh báo không chỉ dùng màu.
- Kiểm tra đọc ngoài trời/di động, Safari iPhone, Chrome PC, bàn phím, tương phản, phóng to, không tràn/cắt chữ tại 360/390/768/1280/1536 px. Kiểm thử với tên địa danh dài, tiếng Việt có dấu, nhiều ngày/điểm, lỗi API, mất mạng và dữ liệu thiếu.

## Cổng bàn giao
Đối chiếu đủ 11 màn hình, chứng minh mỗi component nhận trạng thái thật từ API hoặc thông báo chưa hỗ trợ, kiểm thử luồng xuyên màn hình, quyền, responsive và hồi quy. Không đánh đồng fixture/mock với khả năng vận hành thực. Báo cáo kết quả và điểm còn HOLD. Không thay đổi tệp thiết kế gốc chỉ để cập nhật đặc tả.

## Quy chuẩn URL giao diện tiếng Việt

URL giao diện dùng tiếng Việt không dấu, chữ thường và dấu gạch ngang giữa các từ. Liên kết, menu, biểu mẫu và đích chuyển hướng do HDVIA tạo ưu tiên các URL chính thức dưới đây.

| Khu vực | URL tương thích | URL chính thức |
|---|---|---|
| Hành trình | `/journey` | `/hanh-trinh` |
| Hỏi HDVIA | `/journey?view=ask` | `/hoi-hdvia` |
| Khám phá | `/journey?view=discover`, `/destinations` | `/kham-pha` |
| Thuyết minh | `/journey?view=narration` | `/thuyet-minh` |
| Tác nghiệp | `/tac-nghiep` | `/tac-nghiep` |
| Kho nghề | `/kinh-nghiem` | `/kho-nghe` |
| Viết bài | `/kinh-nghiem/viet` | `/kho-nghe/viet-bai` |
| Thuyết minh đã lưu | `/kinh-nghiem/thuyet-minh` | `/kho-nghe/thuyet-minh` |
| Cộng đồng | `/cong-dong` | `/cong-dong` |
| Trợ lý AI | `/tro-ly-ai` | `/tro-ly-ai` |
| Đăng nhập | `/login` | `/dang-nhap` |
| Đăng ký | `/register` | `/dang-ky` |
| Đăng xuất | `/logout` | `/dang-xuat` |
| Tài khoản | `/profile` | `/tai-khoan` |
| Xác minh HDV | `/guide/apply` | `/tai-khoan/xac-minh-huong-dan-vien` |
| Xác minh đối tác | `/partner/apply` | `/tai-khoan/xac-minh-doi-tac` |
| Tài khoản liên kết | `/account/connections` | `/tai-khoan/lien-ket` |
| Xóa tài khoản | `/account/delete` | `/tai-khoan/xoa-tai-khoan` |
| Khôi phục mật khẩu | `/quen-mat-khau` | `/quen-mat-khau` |
| Thông báo | `/thong-bao` | `/thong-bao` |
| Quản trị | `/admin` | `/quan-tri` |
| Thành viên | `/admin/users` | `/quan-tri/thanh-vien` |
| Hướng dẫn viên | `/admin/guides` | `/quan-tri/huong-dan-vien` |
| Đối tác | `/admin/doi-tac` | `/quan-tri/doi-tac` |
| Xác minh | `/admin/xac-minh` | `/quan-tri/xac-minh` |
| Phân quyền | `/admin/phan-quyen` | `/quan-tri/phan-quyen` |
| Kho dữ liệu | `/admin/kho-du-lieu` | `/quan-tri/kho-du-lieu` |
| Học hỏi và cập nhật | `/admin/hoc-hoi-cap-nhat` | `/quan-tri/hoc-hoi-cap-nhat` |
| Kết nối | `/admin/connect` | `/quan-tri/ket-noi` |
| Khóa API | `/admin/api-keys` | `/quan-tri/khoa-api` |
| Kiểm duyệt Kho nghề | `/admin/kinh-nghiem` | `/quan-tri/kiem-duyet-kho-nghe` |
| Nhật ký | `/admin/audit` | `/quan-tri/nhat-ky` |
| Báo lỗi | `/admin/bao-loi` | `/quan-tri/bao-loi` |
| Quyền riêng tư | `/chinh-sach`, `/privacy` | `/chinh-sach-rieng-tu` |
| Điều khoản | `/terms` | `/dieu-khoan` |
| Xóa dữ liệu | `/data-deletion`, `/data_deletion` | `/xoa-du-lieu` |

Trang công khai dùng `/thong-tin`, `/thong-tin/:slug`, `/thong-tin/tinh`, `/thong-tin/tinh/:slug`, `/dieu-khoan`, `/chinh-sach-rieng-tu`, `/chinh-sach-du-lieu`, `/xoa-du-lieu` và `/quy-chuan`.

URL con kế thừa tiền tố chính thức của màn hình. Ví dụ gồm `/kho-nghe/:id`, `/kho-nghe/thuyet-minh/:draft-id`, `/kho-nghe/thi-kien-thuc`, `/kho-nghe/phong-thi`, `/quan-tri/kiem-duyet-kho-nghe/cau-hoi` và `/quan-tri/huong-dan-vien/:id/anh`. Tên thao tác trên biểu mẫu dùng thuật ngữ tiếng Việt như `cap-nhat`, `dinh-danh`, `xuat-ban` và `tu-choi`. Giữ nguyên giá trị ID, slug, mã nhà cung cấp và định danh nghiệp vụ. Liên kết điểm đến cũ chuyển sang Khám phá và mang slug theo tham số `diem`.

Các URL cũ và mới dùng chung handler, phân quyền, phiên và kiểm tra CSRF. Biểu mẫu POST cũ được xử lý trực tiếp cùng dữ liệu gốc. Chuyển hướng từ các trang tra cứu cũ giữ tham số và giá trị lặp. Các URL API, OAuth, cron và webhook giữ hợp đồng kỹ thuật hiện hành. Sitemap chỉ chứa URL chính thức của trang công khai. Trang riêng tư gửi chỉ thị `noindex` và vẫn phải áp dụng kiểm tra quyền ở backend.
