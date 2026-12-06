# HDVIA — Quy trình xác minh tên trùng và phân loại POI

## Nguyên tắc
- Không xóa một quan sát chỉ vì tên trùng.
- Tách trùng tên khỏi trùng thực thể. Chỉ hợp nhất khi có bằng chứng cùng một địa điểm.
- Giữ nguyên từng quan sát nguồn; liên kết chúng vào một thực thể chuẩn khi xác minh cùng thực thể.
- Cùng tên nhưng khác vị trí, khác loại hoặc khác thực thể phải có ID riêng.
- Không dùng tần suất xuất hiện làm bằng chứng duy nhất để xác minh.

## Quy trình xử lý
1. Chuẩn hóa Unicode, dấu tiếng Việt, chữ đ/Đ, dấu câu và khoảng trắng; giữ nguyên tên gốc.
2. Gom nhóm tên có khóa chuẩn hóa giống nhau để mở hồ sơ rà soát, không xóa dòng.
3. Xác minh bằng loại thực thể, tọa độ/ranh giới, xã-phường hiện hành, địa giới lịch sử, tên thay thế, mã di tích/đơn vị quản lý và nguồn độc lập.
4. Phân loại: đơn vị hành chính; vùng/điểm đến; thắng cảnh tự nhiên; di tích/lịch sử; tôn giáo; bảo tàng/văn hóa; vui chơi/thương mại; làng/cộng đồng; khu/phức hợp du lịch; hạ tầng/giao thông; khác; chưa rõ.
5. Gán kết quả:
   - SAME_ENTITY_CONFIRMED: cùng thực thể; giữ một ID chuẩn và liên kết mọi quan sát, alias, nguồn.
   - DISTINCT_ENTITY_CONFIRMED: trùng tên nhưng là thực thể khác; cấp ID riêng, giữ thông tin địa bàn.
   - UNRESOLVED: thiếu chứng cứ; giữ ở hàng chờ, không nhập kho chính thức.
6. Chỉ tạo/cập nhật thực thể chuẩn khi đủ tên chuẩn, loại, địa bàn hành chính, định danh ổn định, bằng chứng độc lập và lineage.
7. Kiểm thử: cùng tên ở hai tỉnh không bị gộp; nhiều tên gọi của cùng di tích được liên kết alias; bản ghi chưa rõ không được xuất bản; nguồn lặp không nhân đôi POI.

## Đích lưu trữ
- tour_reference_observations: từng lần bắt gặp tên từ website, giữ tên và metadata kiểm toán do HDVIA tạo.
- poi_candidates: hồ sơ đang xác minh, gồm quan sát nguồn, loại nghi vấn, địa bàn và trạng thái xử lý trùng.
- administrative: đơn vị hành chính hiện hành và lịch sử.
- destinations: điểm đến/POI đã xác minh và được duyệt.
- lineage: nguồn, thời điểm thu thập, người/luồng rà soát, phiên bản và độ tin cậy.
- knowledge / experiences / weather_risk: chỉ liên kết sau khi có destination ID hợp lệ; không trộn nội dung trang nguồn vào kho tri thức.

## Trạng thái hiện tại
330 tên trong tệp ứng viên là tên duy nhất sau chuẩn hóa, không có nghĩa là 330 POI đã xác minh. Tên lặp giữa các nguồn cần giữ lại như các quan sát độc lập và được xử lý qua quy trình trên. Không có tên nào trong 330 được tự động công bố.