# HDVIA — Báo cáo kiểm toán dữ liệu Đợt 1

Ngày rà soát: 05/12/2026  
Nhánh: `release/hdvia-public-launch-2026-12-07`  
PR tích hợp: #55 (Draft; chưa merge; chưa triển khai Production)

## 1. Phạm vi và kết quả đã xác minh

### 1.1. Hai thế hệ kho dữ liệu

- Legacy warehouse có 5 collection: `destinations`, `knowledge`, `guide_scripts`, `experiences`, `media`.
- Linked Data Core có 8 miền: `administrative`, `destinations`, `knowledge`, `experiences`, `weather_risk`, `journeys`, `market`, `lineage`.
- Legacy seed hiện có: destinations 3, knowledge 3, guide_scripts 3, experiences 3, media 0.
- Core seed hiện có: administrative 34, destinations 3, knowledge 3, experiences 2, weather_risk 2, journeys 1, market 2, lineage 47.
- Hai bộ seed có mục đích và ID khác nhau. Chưa có đủ quy tắc để hợp nhất 1:1 các bản ghi legacy vào Core; giữ nguyên cả hai, không xóa và không tự chuyển đổi nội dung.

### 1.2. Địa giới cấp tỉnh

- `province_catalog_2025.json` có 34 đơn vị cấp tỉnh, hiệu lực từ 01/07/2025.
- Trường `formed_from` ghi 63 tên đơn vị cấp tỉnh trước sắp xếp; 63/63 tên là duy nhất trong tệp.
- Đây là đối chiếu tên ở cấp tỉnh, không phải bản đồ địa giới cấp xã và không đủ để ánh xạ địa chỉ lịch sử cấp xã.

### 1.3. Địa giới cấp xã

- Manifest Hành Trình AI quy định phạm vi tham chiếu 3.321 đơn vị cấp xã.
- Manifest cũng xác nhận `commune_level_seeded_records = 0`, trạng thái `REFERENCE_ONLY_AT_COMMUNE_LEVEL`.
- Kiểm tra cây tệp của nhánh release không tìm thấy bộ dữ liệu danh mục cấp xã riêng; hiện chỉ có danh mục 34 tỉnh.
- Vì vậy, không được tuyên bố HDVIA đã nạp hoặc phủ đủ 3.321 xã/phường/đặc khu.
- Quyết định 19/2025/QĐ-TTg là nguồn pháp lý gốc cho danh mục/mã số cấp tỉnh và cấp xã có hiệu lực 01/07/2025. Bản danh mục này chưa tự cung cấp đầy đủ bảng quan hệ xã cũ → xã mới theo từng nghị quyết sắp xếp; không được suy diễn quan hệ đó chỉ từ tên.

### 1.4. Auto-seed và liên kết tham chiếu

- Trước khi sửa, auto-seed có 98 liên kết destination ID không tồn tại trong core seed.
- Đã bổ sung resolver chỉ chọn ID canonical đang tồn tại và chỉ nhận kết quả duy nhất; trường hợp không rõ hoặc mơ hồ được để null, không tự sinh khóa ngoại.
- Sau chuẩn hóa: 110 bản ghi knowledge auto-seed; 12 bản ghi gắn trực tiếp destination ID, 91 bản ghi chỉ gắn admin ID, 7 bản ghi chưa đủ căn cứ liên kết; 0 khóa ngoại sai trong tệp auto-seed đã đối chiếu.
- Đã thêm kiểm thử bảo đảm auto-seed không còn dangling reference.
- Đã sửa bootstrap để không chèn bản legacy mirror trước bản core có liên kết cho cùng generated knowledge ID; với bản ghi `kn:auto:` đã tồn tại, chỉ sửa hai trường liên kết khi chúng thiếu/sai và giữ nguyên nội dung, trạng thái cùng các trường khác.
- Không có migration dữ liệu thật nào được chạy.

### 1.5. Persistent database

- `persistent_db.connect()` trước đây có thể rơi về SQLite tại `/tmp` khi chạy Vercel mà không có database URL. Đây không phải lưu trữ bền vững qua cold start/redeploy.
- Đã sửa theo nguyên tắc fail-closed: Vercel không có URL PostgreSQL được hỗ trợ sẽ báo lỗi thay vì âm thầm ghi vào SQLite tạm.
- Đã thêm test cho chính sách này và giữ SQLite cho môi trường local/test.
- Không có quyền đọc giá trị secret môi trường Vercel trong phiên rà soát; do đó chưa xác nhận được deployment hiện có `NEON_DATABASE_URL` hoặc biến tương đương, cũng chưa kiểm toán trực tiếp số bản ghi trong DB đang chạy. Đây vẫn là cổng chặn nghiệm thu.

### 1.6. DataCoreBridge

- Resolver cũ có thể ghi đè alias trùng theo thứ tự duyệt, khiến địa danh mơ hồ được nối nhầm.
- Đã sửa để chuẩn hóa Unicode và chỉ resolve alias ánh xạ tới đúng một destination ID; alias mơ hồ không được tự chọn.
- Đã thêm test cho dấu tiếng Việt, alias trùng giữa hai destination và alias lặp cùng một destination.

## 2. Các thay đổi code và kiểm thử trong nhánh

- Sửa ID hành chính ưu tiên mã hành chính, commit `52f43bf5d14ba82558d9369bd81216d22d13adb1`.
- Thêm kiểm thử định danh hành chính, commit `67beb5971610c3e8da764c9d17b9f40ff4abccd8`.
- Sửa resolver liên kết auto-knowledge và auto-seed, các commit `8bfb7ef1f3585325941e7ad4638a53a3a56dcf61`, `c9a82cdc631c832e43badc90709fc4513dd64ab3`, `ac5b0c0e193417e9021c4edb2f9599b0a02ef2bd`.
- Sửa bootstrap DB và thêm helper/test giới hạn cập nhật, commits `7739d45e4543a12a8ae936326f2228095d33722d`, `f849d29c4292cd78442fe143e33fce225508b76b`, `7f26ff1223c09c0ca27c3f7b6b46bcefaae4b0bf`, `ee82f894cda03edb316fa105bb8185b6445d9c8c`.
- Chặn SQLite tạm trên Vercel, commit `ea15dc56ea3f2d9f8a2192d2d1dfd3bc6a29ae72`; test commit `6abb02d64585cd87f35b034431bda06264632486`.
- Chặn alias mơ hồ, commit `92dd003208caa40c8f2fd7dd587d388fd447d899`; test commit `3fbbb96742236720316361c181d13fe69203ebea`.
- Mở rộng path filter CI để theo dõi `persistent_db.py`, `data_core_link_repair.py`, `app.py`, `data_core.py`, `data_core_bridge.py` và toàn bộ `data/warehouse/**` trên cả push và pull request; commit `709a817a45a95d581463774bd9ec43de1ae80bcf`, tiếp tục bổ sung path pull request ở commit `cf55d9ea93846114e80b582b438c74d4b6fe464c`.

## 3. Bằng chứng CI

- Data Regression run `47528987207` trên commit `709a817a45a95d581463774bd9ec43de1ae80bcf`: SUCCESS; focused regression tests PASS; actual warehouse self-audit PASS.
- Championship QA run `47528987206` trên cùng commit: SUCCESS.
- CI trên commit mới hơn `cf55d9ea93846114e80b582b438c74d4b6fe464c` đã được kích hoạt; tại thời điểm ghi báo cáo, Data Regression và Championship QA còn queued/in progress, chưa được tính là PASS.
- HDVIA 2.1 Self QA có các bước release contract, compile, smoke, 100-itinerary matrix và weather/risk/route/Plan-B PASS trên commit `709a817...`; stress matrix/answer contract/summary chưa hoàn tất tại thời điểm kiểm tra.

## 4. Việc bắt buộc còn lại để nghiệm thu Đợt 1

1. Chờ CI trên head mới nhất `cf55d9e...` hoàn tất; mọi regression liên quan phải PASS.
2. Xác minh biến kết nối PostgreSQL trên Vercel qua cấu hình triển khai có thẩm quyền; gọi endpoint persistence sau khi app khởi động; kiểm tra backend thực tế là PostgreSQL, không phải SQLite.
3. Chạy read-only audit trên DB persistent thật: counts theo collection, duplicate IDs/natural keys, broken references, missing lineage, trạng thái và provenance. Chưa được đọc hoặc xuất secret.
4. Thu thập danh mục chính thức 3.321 đơn vị cấp xã vào tệp dữ liệu có nguồn, mã tỉnh cha và hiệu lực; xác minh số lượng, mã duy nhất, tên và loại.
5. Lập ánh xạ xã/phường cũ → đơn vị mới theo từng nghị quyết chính thức, gồm trường hợp sáp nhập một phần; ghi rõ nguồn và mức chắc chắn. Không ánh xạ bằng suy đoán tên.
6. Lập bảng chuyển đổi legacy → Core theo từng collection, chỉ gắn cặp tương đương có bằng chứng; giữ nguyên guide_scripts/media và dữ liệu không có đối ứng.
7. Viết và chạy migration dry-run trên bản sao/fixture, có pre/post counts, checksum, backup và rollback; không chạy migration trên Production trong giai đoạn này.

## 5. Trạng thái nghiệm thu

**Đợt 1: IN PROGRESS — chưa nghiệm thu.**  
Lỗi liên kết auto-seed, nguy cơ alias mơ hồ và nguy cơ SQLite tạm trên Vercel đã có sửa code/test. Tuy nhiên, cấp xã 3.321 đơn vị chưa được nạp, lịch sử xã cũ → xã mới chưa có dữ liệu xác minh, persistent DB thật chưa được kiểm toán, và migration dry-run/backup/rollback chưa có bằng chứng.

PR #55 tiếp tục ở trạng thái Draft; chưa merge, chưa triển khai Production, chưa xóa schema legacy.
