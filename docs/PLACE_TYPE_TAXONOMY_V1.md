# HDVIA — Danh mục phân loại địa điểm v1

## Phạm vi
Đã chọn mô hình đầy đủ gồm 16 nhóm và 122 loại con. Bao gồm điểm chính thức, cảnh quan, check-in và điểm tiềm năng chưa được công nhận.

## Quy tắc dữ liệu
- Loại địa điểm không đồng nghĩa với tình trạng công nhận pháp lý.
- Một thực thể có một loại chính, có thể có nhiều nhãn phụ.
- Lưu riêng trạng thái công nhận: officially_recognized, locally_managed_or_listed, community_reported, emerging_unverified, unknown.
- Tên từ nguồn chỉ tạo candidate/observation; không tự suy ra tọa độ, độ an toàn, khả năng tiếp cận hay tình trạng công nhận.
- Không ép loại khi thiếu chứng cứ; giữ pending review.
- Cho phép đề xuất loại mới; loại mới phải có mã ổn định, định nghĩa, tiêu chí bao gồm/loại trừ và kiểm tra trùng trước khi thêm vào danh mục chuẩn.

## Đối chiếu kho hiện tại
- Kho ứng viên hiện có: 411 tên.
- Có 37 giá trị source_catalog_category khác nhau.
- Có các giá trị là loại địa điểm cụ thể, nhưng cũng có nhãn nguồn hoặc nhóm quá rộng như administrative_tourism_hub, destination, attraction_or_highlight và national_tourism_database_destinations.
- Vì vậy không thể coi tất cả nhãn cũ là loại địa điểm chuẩn.
- 411 hồ sơ vẫn unresolved; không có hồ sơ nào được tự động phân loại hoặc xuất bản trong đợt thiết kế này.
- Không thay đổi kho destinations chính thức.

## Các file liên quan
- data/warehouse/place_type_taxonomy_v1.json: danh mục chuẩn 16 nhóm.
- data/warehouse/place_type_taxonomy_crosswalk_audit_v1.json: bảng đối chiếu nhãn cũ và thống kê.
