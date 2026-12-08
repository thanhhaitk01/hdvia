# HDVIA Map 1.0 — bổ sung tư liệu đối chiếu (08/12/2026)

Trạng thái: SOURCE_REVIEW — chưa nhập hình học vào bản phát hành; không tự động phê duyệt.
Phạm vi: tài liệu phục vụ kiểm tra dữ liệu dân sự và du lịch, không thay đổi runtime.

## Nguồn bổ sung và cách sử dụng

| Nguồn | URL | Mục đích | Điều kiện |
|---|---|---|---|
| Cổng Chính phủ, danh mục và mã số hành chính | https://xaydungchinhsach.chinhphu.vn/bang-danh-muc-va-ma-so-cua-34-tinh-thanh-moi-cac-don-vi-hanh-chinh-cap-xa-moi-11925070418263625.htm | Đối chiếu mã 34 tỉnh/thành và 3321 đơn vị cấp xã theo quyết định 2025 | Kiểm tra văn bản sửa đổi mới hơn; không suy ra hình học từ tên |
| Cổng Chính phủ, danh sách sau sắp xếp | https://xaydungchinhsach.chinhphu.vn/danh-sach-3321-don-vi-hanh-chinh-cap-xa-tai-34-tinh-thanh-sau-sap-xep-sap-nhap-119250710102358656.htm | Đối chiếu tên và lịch sử hợp nhất | Không coi số liệu 2025 là bằng chứng không có thay đổi sau đó |
| OCHA COD-AB, bản ghi thư viện | https://geodiscovery.uwm.edu/catalog/hdx-3cb544a9-9d04-4f54-94e2-93230efd8ceb | 34 đơn vị cấp tỉnh, đối chiếu độc lập ở mức tỉnh | Không có cấp xã trong phiên bản được mô tả; kiểm tra giấy phép và biên giới trước khi tải hoặc sử dụng |
| OpenGIS Việt Nam | https://maps.opengis.vn/ | Tham khảo độ phủ và nguồn gốc lớp hành chính/OSM | Không lấy tile; không coi là nguồn hình học độc lập nếu chung upstream |
| Copernicus DEM | https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM.html | Ứng viên địa hình tổng quan | Chọn sản phẩm/điều khoản cụ thể, giới hạn dung lượng và kiểm tra trước khi nhập |
| UNESCO | https://whc.unesco.org/en/statesparties/vn/ | Xác minh tên và trạng thái di sản đã ghi danh | Phân biệt danh sách dự kiến, không sao chép văn bản/ảnh |
| Vietnam Tourism | https://vietnam.travel/vi/site-map/ | Phát hiện tên điểm du lịch | Chỉ tên và URL chứng cứ; không sao chép mô tả |
| GoVietnam | https://govietnam.travel/en/ | Tên điểm/ẩm thực/tuyến ứng viên | Chỉ tên và URL chứng cứ; xác minh độc lập |
| maps.tourism.com.vn | https://maps.tourism.com.vn/map/view | Nguồn người dùng cung cấp | Chưa đọc được nội dung qua truy cập web hiện tại, chưa nhập dữ liệu |

## Tránh làm lại
- Natural Earth đã có scripts/acquire_map_physical_v2.py cho bảy lớp địa lý/giao thông; Geofabrik đã có trong data/maps/layer_registry.json.
- scripts/review_map_boundaries.py đã có quy trình nhập GeoJSON ứng viên, không tự phát hành.
- Nguồn HuyChuong đã được ghi nhận trong docs/ADMINISTRATIVE_REFERENCE_INGESTION_2026-12-05.md; không nhập lại chỉ vì phát hiện nguồn lần nữa.
- data/warehouse/poi_name_source_observations_batch_004.json: ghi 10 quan sát, 2 tên mới so với batch 003. Không suy diễn tổng số POI từ số URL sitemap hoặc số hiển thị trên trang.

## Cổng nghiệm thu
1. Đối chiếu mã, tên, cấp, tỉnh trực thuộc, ngày hiệu lực; không tự hợp nhất các xã trùng tên.
2. Hình học phải có nguồn/phiên bản/giấy phép, kiểm tra hình học hợp lệ, thiếu/trùng, xung đột và kiểm tra địa giới theo nguồn có thẩm quyền. Không coi OSM/Natural Earth/OCHA là căn cứ pháp lý về chủ quyền.
3. POI: tên ứng viên -> khử trùng theo thực thể -> xác minh địa phương/tọa độ từ nguồn được phép -> duyệt. Không tự gán tọa độ.
4. Bản đồ sản xuất chỉ đọc gói đã duyệt; kiểm tra dung lượng, tốc độ mobile, lớp hiển thị, lỗi khi thiếu dữ liệu. Không hạ cổng kiểm duyệt để tăng số lượng.
5. Chưa xác nhận approved-tiles hoặc bản triển khai thực tế; bản ghi này không phải chứng nhận hoàn thành bản đồ.

