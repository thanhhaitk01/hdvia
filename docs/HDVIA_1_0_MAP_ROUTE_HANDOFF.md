# Hồ sơ nguồn và chuyển giao chứng cứ tuyến HDVIA 1.0

## Nền đã có và lựa chọn tiếp tục thẩm định

Gói SQLite HDVIA từng được duyệt ở phạm vi tham chiếu du lịch. Commit cách ly bỏ archive và biên nhận khỏi nhánh sạch trước mốc 1252128. Phạm vi duyệt cũ và giao diện reader được giữ làm cơ sở tái kiểm định. Phê duyệt lịch sử gắn với hiện vật, nguồn và thời điểm cụ thể. Ứng viên hiện hành cần gói và phê duyệt mới theo cùng hợp đồng. [Phê duyệt lịch sử](https://github.com/thanhhaitk01/hdvia/commit/098846aa9da4750351ec66bbe67c72a442f94271) · [Cách ly gói cũ](https://github.com/thanhhaitk01/hdvia/commit/ae51b147bae363dacf6d1ca6e60feb6150f4fca4) · [Dòng kế thừa](https://github.com/thanhhaitk01/hdvia/compare/1252128...e55a6451cccb720f282274683947254710548ddc)

| Công dụng | Nguồn hoặc phương án để thẩm định | Điều kiện |
|---|---|---|
| Nền tham chiếu | Gói HDVIA tự lưu trữ qua reader tile hiện hữu. Natural Earth là ứng viên lớp vật lý khái quát theo hồ sơ cũ. | Kiểm lại quyền theo lớp, attribution, nguồn chỉnh sửa, độ phủ, hai quần đảo, đường biên và PC/mobile. Lớp vật lý khái quát không xác định chủ quyền, tọa độ dẫn đường hoặc địa giới. |
| Đường bộ | Tái sử dụng adapter OSRM trên bản trích OSM có nguồn và phiên bản, chẳng hạn Geofabrik. Tự lưu trữ là ứng viên cho môi trường đã có tài nguyên được cấp. | ODbL, ghi công và nghĩa vụ theo loại sản phẩm phân phối cần duyệt. Máy chủ demo và tile công cộng có quy định, giới hạn và điều kiện phục vụ riêng. Chi phí lưu trữ/chạy router cần kiểm theo cấu hình thực tế. |
| Địa giới, ùn tắc, đường độc đạo và hạn chế xe | Bản polygon có hiệu lực pháp lý theo đúng kỳ và thông báo hoặc hồ sơ vận hành đã được xác nhận theo chặng. | Có lịch sử phiên bản, quyền trích dẫn, phạm vi địa lý và khoảng hiệu lực. Một đường đi tìm được không chứng minh đây là đường duy nhất, và số liệu OSRM không chứng minh ùn tắc hiện tại. |

Nguồn công khai đã đối chiếu để nghiên cứu lựa chọn. [Giấy phép OSM](https://www.openstreetmap.org/copyright) · [Chính sách tile OSMF](https://operations.osmfoundation.org/policies/tiles/) · [Trích xuất Geofabrik Việt Nam](https://download.geofabrik.de/asia/vietnam/) · [Chính sách demo OSRM](https://github.com/Project-OSRM/osrm-backend/wiki/Demo-server) · [Điều khoản Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/)

## Hợp đồng chuyển giao đã kiểm thử cách ly

Hồ sơ thuyết minh lấy chặng đường bộ theo hai định danh đã phân giải và hình học có hai đầu đúng thứ tự. Các điểm gần hình học tiếp tục là tham chiếu. Lớp địa giới và thông báo xác minh đòi một biên nhận duyệt riêng, ghim cùng SHA nguồn. Ứng dụng đọc biên nhận cục bộ có giới hạn, không đổi kho tri thức. Khi mở lại ngày tour hoặc phát lại kết quả lưu trong chat, hồ sơ thuyết minh được đối chiếu lại với các pin hiện tại.

- `HDVIA_MAP_RELEASE_SHA256` ghim gói GeoJSON bản đồ đã duyệt, có mã và tên polygon theo lớp cùng biên nhận attribution. Khi cấu hình pin tile, nguồn đã duyệt của tile cũng phải trùng SHA GeoJSON dùng cho chặng.
- `HDVIA_ROUTE_REVIEW_SHA256` ghim đúng bytes của `data/maps/releases/approved_route_evidence.json`. Ứng viên sạch không kèm dữ liệu vận hành. Hai biến phải cùng khớp mới đọc được chứng cứ tuyến.
- Biên nhận `schema=hdvia-route-review-v1` có `status=APPROVED_FOR_GUIDE_REFERENCE`, `boundary_sha256` và danh sách `routes`. Bản ghi chặng cần `status=REVIEWED_FOR_GUIDE_REFERENCE`, `geometry_sha256` theo hàm băm hiện hữu, và `endpoint_ids` từ điểm đầu đến điểm cuối. Hai bản ghi cùng khớp làm chặng bị giữ để đối chiếu.
- Địa giới cần `coverage=REVIEWED_COMPLETE`, một `admin_level`, chuỗi `crossings` là mã polygon theo thứ tự và có thể lặp khi quay lại, `boundary_valid_from`, `boundary_valid_through` và `crossing_source`. Mỗi trích dẫn gồm URL HTTPS, giấy phép và ghi công. Trích dẫn địa giới phải khớp attribution của lớp trong gói bản đồ. Prototype `trace_reviewed_route` giữ trạng thái ứng viên để chuyên gia duyệt giao cắt và biến động trước khi lập biên nhận.
- `notices` nhận `congestion`, `single_access` hoặc `vehicle_restriction` đã rà soát, kèm nội dung, nguồn, quyền và thời điểm có múi giờ. Hồ sơ hiển thị cho ngày hiện tại theo giờ Việt Nam và trong khoảng hiệu lực. Cửa sổ ùn tắc tối đa 30 phút. Thiếu thông báo giữ trạng thái chưa xác nhận; không suy ra đường thông hoặc không hạn chế.

## Tiếp nhận gói địa giới toàn quốc

Khi chuẩn bị gói toàn quốc, người phụ trách nguồn bàn giao danh mục hành chính theo kỳ pháp lý dưới dạng tệp JSON cục bộ được phê duyệt riêng. Manifest của trình biên dịch hiện hữu khai báo `national_administrative_reference` gồm `file` tương đối và `sha256` của danh mục. Danh mục cần `status=OFFICIAL_VERIFIED`, `version`, `source`, `reviewer`, `provinces` và `communes`. Mỗi bản ghi cần `code` và `name`. Bản ghi cấp xã cần thêm `type` và `province_code`. Trong lớp polygon cấp xã, `kind` mang cùng loại hành chính và `province_code` liên kết tỉnh cha.

Đầu vào phải khớp cả tên, mã, loại và quan hệ cha theo mốc 34 tỉnh/thành phố, 2.599 xã, 709 phường và 13 đặc khu. Bản đồ phải có nhãn hành chính Hoàng Sa và Trường Sa đã qua cổng kiểm tra chủ quyền Việt Nam. Nhãn là neo hiển thị, không cung cấp tọa độ dẫn đường. Hai lớp địa giới phải có liên kết nguồn, quyền sử dụng và ghi công. Hash danh mục theo gói đã biên dịch và gói tile. Tệp thiếu mã, sai loại hoặc tên, có mã trùng, thiếu nhãn hay lệch hash phải xử lý trước khi ký duyệt. Cổng này đối chiếu danh tính hành chính. Người duyệt địa lý vẫn kiểm polygon, phạm vi chủ quyền, phần biển đảo, hiệu lực pháp lý, khoảng trống và chồng lấn.

Khi lập biên nhận một chặng, dùng `trace_reviewed_route(..., expected_crossings=<chuỗi mã trong bản dự thảo>)` trên bundle đã ghim. So sánh chuỗi đầy đủ theo chiều đi, gồm mã lặp khi quay lại. `HOLD_CROSSING_MISMATCH` hoặc `HOLD_INCOMPLETE_COVERAGE` yêu cầu giữ lại chặng để đối chiếu. Với khoảng cách và thời gian, ghi riêng nguồn, phiên bản, phương tiện, ngày và hai đầu chặng của router. So lại đường đi với nguồn tuyến độc lập được phép và lịch tour. Đường chim bay chỉ là ước tính. Báo cáo riêng ETA, dữ kiện ùn tắc và thời hạn hiệu lực thay vì suy từ một chỉ số chung.

Trình biên dịch và trình kiểm chặng chạy cục bộ khi được cung cấp tệp. Giữ nguyên ngân sách kích thước của reader GeoJSON và tile. Cần kiểm độ phủ và dung lượng trên gói thực đã được chủ dữ liệu cho phép trước khi ghim nguồn vận hành. Gói toàn quốc trong hồi quy được tạo bằng fixture và chưa được phép dùng cho tuyến thực.

## Việc cần kiểm chứng ở Giai đoạn 4 và 5

**Giai đoạn 4.** So sánh gói nội bộ và nguồn thay thế trên cùng ma trận giấy phép, ghi công, nguồn hành chính và chủ quyền. Ghim đúng ứng viên PC/mobile. Kiểm và duyệt router, đối chiếu polygon theo thời điểm, thứ tự chặng và điểm đầu/cuối. Thử mất gói, thu hồi giữa chừng, khoảng trống và chồng lấn, đổi đường nhưng giữ hai đầu, thông báo hết hiệu lực, xe khác loại và tình huống một lối tiếp cận. Dùng chứng cứ độc lập để duyệt dữ kiện đưa vào lời dẫn.

**Giai đoạn 5.** Kiểm thử với dữ liệu được cấp quyền trong staging theo SHA và môi trường đã duyệt. Đo độ trễ và lỗi trên PC/mobile, hạn mức và chi phí dưới tải, chính xác route so với chương trình tour, thời gian thu hồi cache và rollback. Tách đánh giá chất lượng thuyết minh khỏi kỹ thuật hiển thị và kiểm nguồn. Trạng thái vận hành hiện vẫn HOLD.
