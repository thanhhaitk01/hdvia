# Kích hoạt tri thức đã duyệt — HDVIA 1.0

- Kho staging: 510 bản ghi, chưa đồng nghĩa đủ điều kiện công bố. Trước thay đổi này, tệp seed production chưa tồn tại.
- Đợt 001: 11 dữ kiện ổn định thuộc 3 đối tượng (Phố cổ Hội An, Mỹ Sơn, Tràng An) đã đối chiếu hồ sơ UNESCO. Giữ ID gốc, nguồn và phạm vi xác minh; không sao chép chú giải suy luận chưa kiểm tra. Còn 499 bản ghi staging chưa đưa vào đợt này.
- Chỉ ưu tiên đường nhận thức đã duyệt khi có bằng chứng đúng đối tượng/chủ đề trong production. Không bật cờ preview hay lấy staging làm nguồn công bố; không gọi AI trả phí. Giữ specialist nghiệp vụ và fallback cũ.
- Cờ HDVIA_PUBLISHED_COGNITION=0 có thể tắt đường mới. Không thay đổi cấu hình Vercel trong commit.
- Bổ sung regression cho production, chống rò staging, đúng đối tượng, không thay thế thời tiết và sửa đường khôi phục tin nhắn khi timeout.
- Cần kiểm tra chất lượng toàn kho, 103 lỗi của lượt self-QA 300 câu, dữ liệu từng điểm, phản hồi thực tế và lớp API công khai trước khi chốt phát hành.
