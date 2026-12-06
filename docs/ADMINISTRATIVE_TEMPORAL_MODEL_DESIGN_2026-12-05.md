# Mô hình dữ liệu hành chính theo thời gian — đề xuất cho HDVIA

## Trạng thái

**DESIGN ONLY — chưa thay đổi schema, seed hoặc database.** Tài liệu này là kết quả rà soát schema hiện tại và các thay đổi hành chính đã có hiệu lực / sẽ có hiệu lực. Không được dùng làm căn cứ nhập dữ liệu nếu chưa đối chiếu nguồn NSO và văn bản pháp lý.

## 1. Hiện trạng đã xác nhận trong mã

- `data/warehouse/schema_v2.json` khai báo collection `administrative` với các trường `admin_id, code, slug, name, type, region, aliases, formed_from, effective_from, effective_to, status, source, updated_at`.
- `data/warehouse/seed_v2.json` hiện có 34 bản ghi hành chính cấp tỉnh, tất cả có `effective_from=2025-07-01`; chưa có danh mục xã/phường/đặc khu.
- `data/province_catalog_2025.json` là snapshot 2025.1, ngày hiệu lực 01/07/2025; không được ghi đè hoặc xem như danh mục hiện hành sau các thay đổi năm 2026.
- Mã `admin_id` hiện được tạo từ mã hành chính (ví dụ `adm:22`) và quan hệ `formed_from` là mảng tên nguồn. Mô hình này chưa biểu diễn đầy đủ nhiều phiên bản của cùng đơn vị, quan hệ một-nhiều/nhiều-nhiều, phần địa giới, hoặc trạng thái đã ban hành nhưng chưa đến ngày hiệu lực.
- `effective_to` có trong schema nhưng chưa đủ để lưu lịch sử sự kiện và quan hệ chuyển đổi chi tiết.

## 2. Mô hình bổ sung đề xuất

### A. Administrative entity — định danh nội bộ bền vững

- `entity_id`: ID nội bộ không đổi qua các lần đổi tên/loại hình.
- `level`: PROVINCE hoặc COMMUNE.
- `created_at`, `identity_status`.

### B. Administrative version — thuộc tính có hiệu lực theo thời gian

- `version_id`, `entity_id`, `official_code`, `name`, `unit_type`, `parent_entity_id`.
- `valid_from`, `valid_to` (khoảng hiệu lực dạng [from, to); null ở to nghĩa là chưa kết thúc).
- `legal_document_id`, `source_snapshot_id`, `verification_status`.
- Ràng buộc: không có hai version đã VERIFIED của cùng entity chồng lấn thời gian; official_code không được trùng ở cùng cấp trong cùng một snapshot/ngày hiệu lực.

### C. Administrative event — sự kiện pháp lý

- `event_id`, `event_type` (MERGE, SPLIT, RENAME, RECLASSIFY, TRANSFER, BOUNDARY_ADJUSTMENT, ESTABLISH, DISSOLVE).
- `announced_at`, `effective_at`, `event_status` (ENACTED_FUTURE, ACTIVE, SUPERSEDED).
- `legal_document_id`, `source_ref`, `notes`.
- Không kích hoạt event chỉ vì đã ban hành; chỉ chọn phiên bản mới khi `effective_at <= requested_date`.

### D. Administrative relation — quan hệ cũ/mới có phạm vi

- `relation_id`, `from_entity_id`, `to_entity_id`, `event_id`.
- `relation_type`: WHOLE, PARTIAL, REMAINDER, RENAMED_AS, TRANSFERRED_TO, SPLIT_INTO.
- `scope_description`, `source_ref`, `verification_status`.
- Một đơn vị cũ có thể có nhiều quan hệ đích; không suy diễn tọa độ, số nhà hoặc tỷ lệ diện tích từ mô tả chữ.

## 3. Quy tắc thời gian

- Truy vấn theo ngày phải trả đúng tên, loại, mã và cấp trên có hiệu lực vào ngày đó.
- Snapshot 2025 tiếp tục là lịch sử; snapshot hiện hành được tạo riêng.
- Những thay đổi có hiệu lực trong năm 2026 chỉ áp dụng từ ngày hiệu lực trong văn bản.
- Thay đổi đã ban hành nhưng hiệu lực trong tương lai phải được lưu là ENACTED_FUTURE; không đổi trạng thái hiện hành trước ngày hiệu lực.
- Lịch sử địa giới cũ được giữ lại; không xóa bản ghi cũ khi tạo phiên bản mới.

## 4. Kiểm thử bắt buộc trước khi triển khai

1. Tra cứu cùng một entity ở ngày trước, đúng ngày và sau ngày đổi tên/loại hình.
2. Kiểm tra không chồng lấn thời gian và không có hai mã hoạt động trùng cấp trong cùng snapshot.
3. Merge một-nhiều, split một-nhiều, chuyển địa giới một phần, phần còn lại.
4. Sự kiện tương lai không ảnh hưởng kết quả hiện tại.
5. Liên kết destination/admin/knowledge/experience/weather/lineage vẫn ổn định khi thêm phiên bản hành chính.
6. Migration dry-run, backup/restore, rollback, pre/post counts và kiểm tra không làm mất quan hệ legacy.

## 5. Quyết định chưa được tự động thực hiện

- Chưa thêm collection hoặc migration.
- Chưa đổi `admin_id` hiện có.
- Chưa sửa `province_catalog_2025.json` hoặc seed 34 tỉnh.
- Chưa nhập 3.321 xã/phường/đặc khu.
- Chưa gán quan hệ cũ/mới chưa được NSO/văn bản pháp lý xác minh.
