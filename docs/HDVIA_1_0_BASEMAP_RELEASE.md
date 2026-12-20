# Phát hành bản đồ nền HDVIA 1.0

**HOLD trực tuyến.** Ứng viên dùng dữ liệu OpenStreetMap, schema vector và style Protomaps, bộ hiển thị MapLibre GL JS đã có trong kho. Kiểm thử browser sử dụng vector tile tổng hợp. Điều kiện phát hành là một bản trích và origin do dự án kiểm soát, có đủ quyền, đã kiểm định nội dung và có hạn mức dùng chung. HDVIA chưa có gói đó.

## Chuẩn bị bản phát hành

1. Chọn bản trích OpenStreetMap và phiên bản schema Protomaps. Ghi nguồn, ngày dữ liệu, độ bao phủ, checksum từng tệp, giấy phép dữ liệu, style, glyph và sprite. Kiểm tra nghĩa vụ ODbL đối với dữ liệu dẫn xuất và việc phân phối. Đối chiếu Hoàng Sa, Trường Sa, Biển Đông, biên giới và tên địa danh trên cả hai style và các mức zoom với tài liệu có thẩm quyền. Địa giới pháp lý sử dụng một nguồn và kỳ hiệu lực riêng. Nền hiển thị và dịch vụ tính tuyến cũng có quy trình duyệt riêng.
2. Xuất v8 JSON từ style sáng/tối Protomaps đã duyệt. Chuẩn bị vector XYZ từ bản lưu trữ Protomaps trên một origin HTTPS do dự án vận hành. Có thể dùng PMTiles làm đầu vào phía origin, với dịch vụ phục vụ XYZ đã kiểm định. HDVIA nhận tài nguyên XYZ, glyph và sprite qua API cùng origin. So sánh dung lượng lưu trữ, lưu lượng đọc, băng thông và chi phí origin/HDVIA. Yêu cầu xác thực phía origin, mức zoom tối đa, lưu lượng đồng thời và ngưỡng chặn cứng dùng chung. Semaphore trong ứng dụng chỉ giới hạn trong một tiến trình. Không dùng OpenFreeMap, máy chủ demo, dịch vụ tile công cộng OSM hoặc API hosted Protomaps.
3. Tạo `data/maps/releases/basemap-v1.json` sau khi có chứng cứ đạt. Manifest có `revision: 1`, `provider: "protomaps"`, `origin` bằng URL HTTPS chỉ chứa hostname chính xác, `status: "APPROVED_FOR_DISPLAY"`, `maxzoom` từ 5 đến 16, `valid_until` có múi giờ, `styles.light`, `styles.dark` và `reviews` dẫn chứng cho `production_terms`, `same_origin_delivery`, `hard_quota`, `sovereignty`, `styles`. Chuẩn hóa style về mảng `sources.<id>.tiles` vector có `{z}/{x}/{y}`. Asset URL tuyệt đối thuộc đúng origin, dưới `/basemap/`. Không nhúng credential trong URL hoặc manifest. Proxy so khớp origin với cấu hình riêng trước khi gửi Authorization header, từ chối redirect và trả style/path cùng origin với attribution.
4. Sau khi được phê duyệt, ghim `HDVIA_BASEMAP_SHA256`, cấu hình `HDVIA_BASEMAP_HOSTS` là host ứng dụng được phép, `HDVIA_PROTOMAPS_ORIGIN` là origin HTTPS đúng manifest và `HDVIA_PROTOMAPS_ORIGIN_TOKEN` là secret chỉ dùng phía server của origin. Thử Preview có bảo vệ trước khi đổi `HDVIA_BASEMAP_STOP` theo phạm vi được duyệt. Kiểm tra nguồn thật, đường/điểm/số ngày, style, ghi công, hạn mức, mất mạng, phiên đăng nhập và thu hồi trong tab đã mở. Kiểm tra iPhone thật trước nghiệm thu vận hành.

## Thu hồi và khôi phục

Đặt `HDVIA_BASEMAP_STOP=1` tại môi trường đích hoặc thu hồi credential tại origin. Thu hồi manifest/pin khi phát hành sai. Các đường dẫn style, kiểm tra trạng thái và tài nguyên dùng `no-store`. Tab đang mở kiểm tra lại trạng thái trước khi tiếp tục hiển thị nền. Khi nền thiếu, bộ lớp điểm và tuyến nghiệp vụ cùng lịch trình vẫn khả dụng theo dữ liệu hiện có. Không tái kích hoạt bản VIETMAP bằng biến môi trường cũ. Khôi phục bản Protomaps đã duyệt gần nhất và kiểm tra lại checksum, hạn mức và chứng cứ trước khi mở cổng.

- [Protomaps PMTiles](https://docs.protomaps.com/pmtiles/)
- [Protomaps styles cho MapLibre](https://docs.protomaps.com/basemaps/maplibre)
- [Triển khai Protomaps](https://docs.protomaps.com/deploy/)
- [Giấy phép dữ liệu và ghi công OpenStreetMap](https://www.openstreetmap.org/copyright)
- [Điều khoản máy chủ tile công cộng OSM](https://operations.osmfoundation.org/policies/tiles/)
