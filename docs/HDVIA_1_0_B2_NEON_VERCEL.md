# HDVIA 1.0 B2 — Migration bổ sung và kết nối kho vận hành

Quy trình dành cho bản B2 tại SHA đã được duyệt. Kho đích là kho Neon mới đã có bảy migration ứng dụng, sáu migration SQL, một SUPER_ADMIN đang hoạt động, marker `warehouse` và ledger `ready=false`. Dùng chế độ `delta`. Chế độ `genesis` dành riêng cho kho trắng trong diễn tập. Nếu đang dùng bản diễn tập B2 cũ, phục hồi bản sao 7+6 vào một đích cách ly mới rồi chạy bản delta đúng SHA.

## Thành phần gói

| Thành phần | Mục đích |
|---|---|
| [runtime_db_migrate.py](../runtime_db_migrate.py) | Entry point riêng cho migrator PostgreSQL, có transaction và advisory lock `(1852001, 2)`. |
| [championship_schema.py](../championship_schema.py) | Bảy bảng Thi kiến thức, chỉ mục, migration cột phiên bản và bản ghi cấu hình `launch_at`. |
| [007_web_runtime_acl.json](../migrations/007_web_runtime_acl.json) | ACL theo từng bảng, phạm vi cột, sequence và cấu trúc cột cần có. Mảng rỗng nghĩa là runtime không cần quyền trên đối tượng. |
| [runtime_db_contract.py](../runtime_db_contract.py) | Điều kiện nhận kết nối runtime, inventory, phiên bản B2 và fingerprint từ nội dung các tệp migration/schema. |
| [test_b2_runtime_postgres.py](../tests/test_b2_runtime_postgres.py) | Diễn tập kho trắng, delta, bảo toàn admin, test âm ACL, sao lưu và phục hồi. |

## Diễn tập và áp dụng sau GO

1. Chốt đúng SHA, đối chiếu quyền migrator và tạo bản phục hồi có thể thử trên nhánh cách ly. Giữ `HDVIA_AUTOMATION_STOP=1` và `HDVIA_PRODUCTION_LEDGER_READ=0`. Bản phục hồi phải giữ cả cấu trúc, dữ liệu, sequence, ACL và owner. Khi phục hồi sang tên database khác, đối chiếu ACL cấp database vì dump không tự áp ACL cấp database ở chế độ restore vào đích đã tạo.
2. Ghi nhận trước migration bằng truy vấn chỉ đọc. Cần bảy phiên bản ứng dụng, đủ đối tượng sáu SQL, ledger `ready=false`, marker `warehouse` đúng dạng và tồn tại SUPER_ADMIN đang hoạt động. Ghi số lượng hoặc mã băm biên bản riêng của người vận hành, giữ thông tin tài khoản và kết nối ngoài log.
3. Dùng libpq service trên máy migrator với kết nối trực tiếp tới database đã chọn. Chỉ định lịch khai mạc đã được phê duyệt với UTC offset nếu chưa có `launch_at`. Giữ nguyên giá trị hiện hữu kể cả khi một ngày khác được truyền vào.

   ```sh
   HDVIA_AUTOMATION_STOP=1 HDVIA_PRODUCTION_LEDGER_READ=0 \
     python -m runtime_db_migrate delta --service hdvia_b2_rehearsal_owner \
     --launch-at "$APPROVED_CHAMPIONSHIP_LAUNCH_AT"
   ```

4. Đối chiếu kết quả trước/sau. Cần phiên bản `20261219_003`, fingerprint đúng phiên bản, bảy bảng Thi kiến thức và quyền runtime đúng theo manifest. Xác nhận hàng SUPER_ADMIN, nội dung kho, cấu hình quyền và ledger giữ nguyên. Chạy lại lệnh delta với đúng SHA để xác nhận marker và lịch khai mạc vẫn giữ nguyên. Bất kỳ thông báo `HOLD` nào cũng chặn kết nối website.
5. Kiểm tra `hdvia_runtime` bằng danh tính đăng nhập riêng. Role được tạo qua SQL với LOGIN, NOINHERIT, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS, không membership và không sở hữu đối tượng. Chỉ người vận hành cấu hình cơ chế xác thực trực tiếp trong Neon và kho bí mật của môi trường đích. Kiểm quyền đầy đủ sau cấp tài khoản vì cách tạo role qua giao diện Neon có thể kèm membership quản trị. Migration loại quyền CREATE/TEMPORARY từ PUBLIC ở database hiện tại và CREATE từ PUBLIC trên `public`. Đối chiếu nghiệp vụ của các chủ thể khác trên nhánh cách ly vì các quyền mặc định qua PUBLIC cũng thay đổi ở đích được áp dụng. Khi đối chiếu thất bại, dừng tại quyền hiện có.
6. Sau GO, tách môi trường Vercel. Production chỉ nhận `HDVIA_RUNTIME_DATABASE_URL` của `hdvia_runtime`; Preview nhận `HDVIA_PREVIEW_DATABASE_URL` của một kho khác biệt, kể cả khi pooling bật. Cấu hình biến Production cho kiểm tra chống trùng endpoint và giữ các scope Preview, Production tách biệt. Chuỗi kết nối PostgreSQL của website dùng TLS theo policy Neon. Owner service, bí mật migrator và biến tạo admin dùng trong SQLite phát triển ở ngoài Vercel. Giữ native cron và nguồn thực tắt. Xác nhận trực tiếp qua `/api/v1/auth/persistence`, đăng nhập, lưu/mở hành trình, kho nghề, Thi kiến thức và role ứng dụng. [Kết nối Neon](https://neon.com/docs/connect/connect-from-any-app) · [Phạm vi biến môi trường Vercel](https://vercel.com/docs/environment-variables)

## Ma trận quyền và nguồn SQL

| Phạm vi | Quyền runtime | Điểm dùng |
|---|---|---|
| users, hồ sơ, tombstone, liên kết xã hội, đơn HDV/đối tác, thông báo, auth attempts | SELECT/INSERT/UPDATE/DELETE theo từng hàng manifest | `current_user`, login/register, chuyển quyền, xác minh, gỡ liên kết và xóa riêng tư trong `app.py`. `user_profile_metadata` chỉ đọc. |
| role_permissions, schema_migrations, hdvia_runtime_bootstrap, championship_settings | SELECT | Trang phân quyền, kiểm tra phiên bản và lịch mở thi. Những bản ghi cấu hình thuộc migrator. |
| audit_logs, account_events | INSERT. `audit_logs` có SELECT cho nhật ký quản trị. `account_events` chỉ SELECT cột id cho `RETURNING id` của adapter. | `log`, `audit`, `_record_account_event` và `PersistentConnection.execute`. |
| journeys, journey_feedback, narration_drafts | Hành trình SELECT/INSERT. Phản hồi INSERT và SELECT cột id. Bản nháp SELECT/INSERT/DELETE. | Lưu/mở hành trình, gửi phản hồi, ghi phiên bản thuyết minh và xóa theo tài khoản. |
| warehouse_records, knowledge_posts, knowledge_policies, knowledge_update_jobs, knowledge_candidates | SELECT, INSERT hoặc UPDATE theo thao tác trong manifest | Kho nghề, xét bài, chính sách hiển thị và hàng đợi ứng viên cũ. Các hàm nhập kho lịch sử đã nghỉ không cấp thêm quyền. |
| private_system_reports, private_report_reviews | SELECT/INSERT; báo lỗi có DELETE cho xóa, bản tổng hợp có UPDATE | `quick_incident_repository` và xóa tài khoản. |
| api_keys, weather_watch_points, hdvia_weather_gate, hdvia_weather_cache | SELECT/INSERT/UPDATE; cache có DELETE dọn TTL | API, điểm theo dõi thời tiết và lease/cache dùng chung. |
| hdvia_native_automation_tick | SELECT bốn cột `slot`, `status`, `weather_count`, `weather_failed` | `vercel_process_routing.read_receipts` phục vụ API tình trạng quản trị. Dấu thời gian và quyền ghi thuộc phạm vi bộ điều phối. |
| championship_attempts, championship_questions, championship_question_candidates | SELECT/INSERT; UPDATE trên attempts và candidates | Lấy câu, ghi/khóa lượt, tính điểm và duyệt câu hỏi. |
| championship_question_candidate_versions, championship_question_review_audit, championship_question_usage | Hai bảng lịch sử chỉ INSERT. Bảng usage chưa có mã đọc/ghi runtime. | Chụp phiên bản và nhật ký ứng viên trong `championship.py`. |
| sequence | Không cấp quyền riêng. | Cột identity tự sinh dùng quyền INSERT trên bảng, được thử trên PG16 và PG18. |
| hdvia_knowledge và quyền quản trị | Không cấp quyền ledger, membership, quyền DDL, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN hoặc quyền cấp lại. | Ledger và tác vụ quản trị database thuộc danh tính riêng. |

## Dừng và phục hồi

- Gặp lỗi trong migration thì transaction rollback cả DDL, ACL và cập nhật marker. Giữ snapshot trước đợt chạy để đối chiếu.
- Nếu cần quay lui sau commit, chặn traffic từ lớp vận hành, giữ STOP, giữ bản sao sau migration và mở một nhánh phục hồi riêng từ backup trước migration. Đối chiếu số phiên bản, marker, cấu trúc, admin và các thay đổi phát sinh kể từ backup. Không ghi đè kho hiện hữu có dữ liệu mới. Chỉ chuyển đích kết nối sau khi xác minh lại phạm vi dữ liệu, ACL và SHA.
- Bản nền vẫn thực thi DDL tại Thi kiến thức, nên quay lui mã nguồn đơn lẻ không khôi phục dịch vụ an toàn với role DML. Giữ website ở HOLD nếu còn cần bản nền. Có thể chạy lại delta trên ảnh 7+6 đã phục hồi hoặc trên ảnh B2 đúng fingerprint để khôi phục theo hướng tiến.
