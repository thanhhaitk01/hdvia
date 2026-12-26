# Kiểm tra chỉ đọc trước khi chạy QA

Dùng trong môi trường QA riêng đã được duyệt khi worker dừng. Không chạy trên Production hoặc trên web Preview. Đây là bước chẩn đoán độc lập cho nhánh dùng kho đóng gói hoặc kho đã chuyển tiếp theo #64. Không thay thế kiểm tra quyền của worker lúc thực thi.

1. Kiểm tra đúng SHA được duyệt, cây Git sạch và có đủ lịch sử cho bản chuyển tiếp. Trường hợp kho đóng gói đã được gỡ, phải có biên nhận chuyển tiếp được kiểm tra bởi `inspect_worker`. Nếu thiếu biên nhận, giữ HOLD. Không phục hồi kho cũ vào ứng dụng.
2. Trong runner QA được bảo vệ, giữ `VERCEL_ENV=qa`, `HDVIA_AUTOMATION_STOP=1`, hai backend `HDVIA_KNOWLEDGE_LEDGER_BACKEND` và `HDVIA_TASK_CHECKPOINT_BACKEND` ở `postgres`. Dùng `HDVIA_UNIFIED_PREVIEW_SHA` đã duyệt, `HDVIA_QA_EXPECTED_WORKER_ROLE` từ hồ sơ cấp quyền độc lập và `HDVIA_QA_KNOWLEDGE_DATABASE_URL` từ kho bí mật QA. Không đưa kết nối khác vào tiến trình này. Không dùng vai trò chủ sở hữu, không nới quyền khi gặp HOLD.
3. Chạy `python -m qa.reviewed_qa_preflight`. Mã trả về 1 giữ chặn và cho biết giai đoạn cần đối chiếu. Mã 0 chỉ xác nhận khớp dữ liệu tại thời điểm đọc. Bảng đếm không chứa nội dung hồ sơ. Không lưu thông tin kết nối trong biên nhận.
4. Lưu kết quả cùng biên nhận SHA, phiên bản kho và xác nhận độc lập của reviewer. Không dùng kết quả này làm bằng chứng web, chứng nhận 300 câu, quyền triển khai, quyền chạy worker hoặc thay đổi #59. Kiểm tra riêng môi trường Preview, thời gian phản hồi, nguồn gốc và các cổng phát hành theo quy trình của dự án.
