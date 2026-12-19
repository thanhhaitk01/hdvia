# HDVIA 1.0 · Runbook khai sinh môi trường sạch

## Trạng thái và trách nhiệm

Phần kỹ thuật dùng PostgreSQL và Flask cách ly, dữ liệu tổng hợp, ứng viên đã được ghi SHA. Môi trường cũ chỉ được kiểm kê bằng metadata. Khi thực hiện thật, chủ dự án duyệt phạm vi và đích của từng thao tác, người vận hành ghi biên nhận và người rà soát độc lập đối chiếu trước khi chuyển cổng. Mỗi mục trong sổ thao tác riêng ghi đích, SHA, người thực hiện và phê duyệt, thời điểm, tác động, thời gian/quota dự kiến, chứng cứ trước/sau và điểm rollback. Các tên tài nguyên, mối nối và metadata cấu hình được giữ trong hồ sơ riêng. Secret store lưu giá trị xác thực.

| Cổng | Điều kiện vào | Điều kiện ra | Trách nhiệm |
|---|---|---|---|
| A · Ứng viên | Hồi quy và giao diện trên đúng SHA | Hai ref ứng viên cùng SHA, CI cách ly đạt, STOP được admission kiểm tra, ảnh và dữ liệu đóng gói sạch | Kỹ sư kiểm định, chủ dự án duyệt UX |
| G · Quản trị | Có quản trị viên được ủy quyền và lịch bảo trì | Rà soát quyền, bảo vệ ref, Dependabot, CI, danh sách writer và các điểm dừng đã ký nhận | Chủ dự án và người rà soát |
| B1 · Cô lập môi trường cũ | Có bản kiểm kê, kế hoạch khôi phục và cửa sổ bảo trì được duyệt | Writer cũ dừng, các lượt đang chạy được đối chiếu, ref đóng băng, bản sao phục hồi được | GitHub, Neon, Vercel và quản trị miền theo phạm vi được cấp |
| B2 · Kho trắng | Đích, phiên bản và ngân sách đã chốt | Schema và quyền đúng, chỉ có dữ liệu cấu hình nền đã duyệt | Quản trị cơ sở dữ liệu |
| B3 · Tích hợp và staging | B1, B2 và cây ứng viên được xác nhận | CI đúng commit tích hợp, deploy staged chính xác SHA, smoke test và phục hồi đạt | Người duyệt mã và người vận hành |
| B4 · Chuyển lưu lượng | Chủ dự án duyệt riêng tên miền và bản staged | HTTPS, redirect, phiên, quyền và giám sát đạt tiêu chí đã ký | Chủ dự án và quản trị miền |

Issue #59 giữ NO-GO đến quyết định phát hành. Giữ PR #62 draft cho tới khi chủ dự án xác nhận đường tích hợp. Riêng Giai đoạn 5, pilot và Project 180 có các quyết định mở độc lập.

## Quản trị GitHub và khóa writer cũ

1. Dùng tài khoản có quyền quản trị để kiểm tra Settings → Code security, bật Dependency graph và Dependabot Alerts nếu khả dụng trong gói hiện hành. Chỉ bật cảnh báo. Theo dõi việc xử lý theo commit đã review.
2. Áp quy tắc cho `main` theo đúng đích. Cấm force-push và xóa ref. Yêu cầu PR, review độc lập phù hợp và hạn chế quyền bypass. Xem một PR/dry-run đúng đích khi phải đặt status checks. Check cách ly ứng viên hiện chạy dispatch trên `1.0`/QA. Xác minh workflow có thể chạy và trả đúng ngữ cảnh trên PR hướng vào `main` trước khi bắt buộc check.
3. Lấy lại SHA remote của `main`, `1.0`, QA, nhánh tài liệu và các ref đang dùng. Bảo lưu ref `main` cũ bằng tag/archive có bảo vệ sau duyệt riêng. Lưu trạng thái giao dịch, lịch sử CI và cấu hình hệ thống cần phục hồi.
4. Lập danh mục writer từ `.github/workflows` của ref cũ, sự kiện chạy tay, `push`, PR, schedule, workflow chạy nối tiếp, lịch Vercel và webhook hoặc CI bên ngoài. Đối chiếu token scope, target và quyền ghi. Riêng `hdvia-b09-online-shadow.yml` có điều kiện `HDVIA_B09_SHADOW_PAUSED`; kiểm cả khóa này. Kiểm `HDVIA_AUTOMATION_STOP=1`, điều kiện nhận quyền native, bộ điều khiển sự cố và các cờ riêng của nguồn/worker. Admission cách ly chứng minh STOP ở workflow ứng viên.
5. Khi được duyệt, tắt trigger cũ từng đích và áp STOP theo từng môi trường. Dừng nhận tác vụ mới trước khi hủy/drain. So sánh lượt đang chạy, heartbeat và trạng thái giao dịch trước/sau. Tái kiểm SHA/mốc last-write sau một cửa sổ dài hơn chu kỳ schedule và độ trễ queue đã quan sát. HOLD nếu ref, dữ liệu hoặc lịch vẫn thay đổi.
6. Biên bản bảo mật quyền tài khoản yêu cầu chủ dự án hoặc quản trị viên xử lý khi tích hợp chỉ đọc bị từ chối. Ghi chính xác quyền còn thiếu và đích, tránh đưa hồ sơ cấu hình riêng lên PR/public artifact.

## Neon mới · Khởi tạo, quyền và phục hồi

- Xác nhận project mới, region Singapore nếu được duyệt, major PostgreSQL 18 nếu kết quả cách ly và hỗ trợ của nhà cung cấp phù hợp. Dùng project/database/role tách biệt. Kiểm quota, lưu trữ, compute, egress, backup và retention trước khi tạo. Mọi tài nguyên mang tên "QA" hoặc "Archive" vẫn cần đối chiếu phụ thuộc thực tế. Storage nhỏ không chứng minh dữ liệu rỗng.
- Chuẩn bị DSN trực tiếp có TLS cho migration/backup và DSN runtime giới hạn được duyệt. Cho app dùng đúng một nguồn DSN theo precedence trong `persistent_db.database_url`. `NEON_DATABASE_URL` và các biến Neon hỗ trợ ưu tiên hơn `DATABASE_URL`. Preview dùng `HDVIA_PREVIEW_DATABASE_URL` qua endpoint khác với mọi endpoint chung, kể cả biến thể -pooler. Kiểm `sslmode`, timeout, phiên qua pool thực và cổng chặn URL dùng lại.
- Khởi tạo project trắng, dùng migration owner chạy `app.init_db()` và các migration PostgreSQL trong `migrations/` theo danh mục đã kiểm. Sau khi khớp fingerprint cold start chỉ cần quyền và dữ liệu runtime thích hợp. Migration ledger và role chỉ đọc được dựng riêng; role mẫu trong `005_production_knowledge_reader.sql` là NOLOGIN. Nếu role đã tồn tại thì đối chiếu thuộc tính và quyền thực tế; một lỗi role trùng hoặc thiếu quyền phải được xử lý trước khi mở app. Các migrator và runtime role giữ phạm vi tách. App role được cấp DML đúng bảng và quyền sequence cần thiết. OIDC/secret store quản lý credential mới. Quyền `HDVIA_PRODUCTION_LEDGER_READ` giữ tắt đến khi qua cổng tri thức đã duyệt.
- Chụp `pg_dump --schema-only` và danh sách extension/index/migration, đếm tất cả bảng bằng quyền đối chiếu. Xác thực kho tri thức, tài khoản, hàng đợi, bài viết, cache, checkpoint, media và các bảng nghiệp vụ trống. Chỉ chấp nhận fingerprint bootstrap, ma trận quyền, phiên bản ledger và cấu hình tĩnh cần cho app. Kiểm khởi tạo lại giữ nguyên phiên bản và row counts, thử connection đúng quyền và từ chối kết nối đích cũ. Bootstrap admin riêng sau duyệt và ghi audit.
- Tạo bản sao mã hóa và giới hạn truy cập theo retention riêng của các đích cần bảo lưu. Kiểm SHA-256, version và khôi phục sang database riêng, ghi row counts/owner/schema/checkpoint và thời gian phục hồi. Thử mất kết nối và rollback migration rồi kiểm trạng thái. Bản sao hiện trạng cũ chỉ phục vụ lưu trữ và theo dõi riêng. Kho mới dựng từ migrations, không dùng dữ liệu nhánh hoặc snapshot cũ.
- Sau cutover, chỉ owner duyệt khóa hoặc thu hồi quyền từng đích khi đã chứng minh phụ thuộc mới, snapshot phục hồi được và không còn writer. Hủy/xóa là thao tác riêng sau thời gian ổn định và có danh sách đích đã duyệt.

## Tích hợp cây mã và Vercel

1. Do `main` và `1.0` phân kỳ, tạo commit tích hợp để review với cả hai parent, dùng nguyên tree của ứng viên. Trong bản diễn tập riêng, kiểm `git rev-parse APPROVED_SHA^{tree}` bằng tree commit tích hợp, `git diff --exit-code APPROVED_SHA INTEGRATION_SHA`, đủ hai parent và manifest dữ liệu sạch. Ghi SHA của rehearsal riêng ngoài các ref ứng viên. Mọi cập nhật thật phải fast-forward theo ref `main` đã khóa và theo cơ chế PR/review được GitHub hỗ trợ. Nếu GitHub tạo merge SHA khác, kiểm tree và CI trên SHA đó trước khi phát hành. Khi main đổi hoặc không có cách thực thi check trên SHA thực tế, dừng để tái kiểm.
2. Xác nhận ownership project Vercel Flask cũ, artifact Production đang phục vụ, ba binding và Git integration, cron, tên/scope env, protected URLs, webhook và quyền deploy. Xác nhận liên kết giữa các env key với project/branch/role Neon từ secret store riêng. Commit đang phục vụ và HEAD các nhánh là hai chứng cứ cần đối chiếu riêng.
3. Dựng project staging mới sau GO, có bảo vệ truy cập. Dùng runtime Flask, Python, region và env đúng nguồn được duyệt. Giữ `git.deploymentEnabled=false`, manifest chưa đăng ký cron, STOP=1, các quyền ghi/tác vụ đang khóa. Dùng env mới từ secret store. Tạm thời tách miền tùy chỉnh chỉ trong cửa sổ được duyệt khi cần, kiểm MX/TXT/email nằm ngoài thay đổi và giữ đường bảo trì. URL mặc định, webhook và preview cũ được cô lập theo phạm vi riêng.
4. Khi được phép, tạo đúng một deployment Production staged bằng quy trình Vercel không gắn domain tự động. Đối chiếu SHA, instance region, DSN, chính sách kho trắng và secret scopes. Thử qua URL tạm được bảo vệ gồm đăng nhập/đăng xuất, route Việt và alias, 11 màn hình, quyền, named DB, checkout dữ liệu rỗng, quota, restore, cache và API bảo mật. Kiểm asset và khả năng phục vụ Safari iPhone thật trên thiết bị hỗ trợ. [Vercel · Promoting a deployment](https://vercel.com/docs/deployments/promoting-a-deployment)
5. Sau GO riêng của owner, promote đúng artifact staged đã thử và gắn lại miền được duyệt. Xác minh HTTPS, redirect www/canonical, callback và cookie/session. Theo dõi lỗi và độ trễ. Rollback ưu tiên artifact mới sạch gần nhất hoặc trang bảo trì. Phương án rollback giữ khóa writer và xác minh từng kết nối trước khi chuyển traffic. Archive bản cũ được phục hồi cách ly nếu cần điều tra. [Vercel · Staging environment](https://vercel.com/kb/guide/set-up-a-staging-environment-on-vercel)

## Chi phí và cổng phát hành

### Biên nhận đóng writer và quản trị

| Người thực hiện | Đích xác minh trước khi mở môi trường mới | Biên nhận cần lưu |
|---|---|---|
| Chủ repository | Nhánh `main`, ruleset thực sự áp cho nhánh, quyền tạo/xóa nhánh, force-push và yêu cầu review. Đối chiếu tên check PR hoạt động trên commit tích hợp trước khi chọn check bắt buộc. | Ref sau freeze, ruleset áp dụng, SHA của lần thử check và người duyệt. Giữ workflow dispatch cách ly 1.0/QA cho phạm vi hiện hành. |
| Chủ repository | Dependency graph, Dependabot Alerts, quyền mặc định GitHub Actions, webhook và môi trường có quyền triển khai. | Trạng thái Graph và Alerts từ Settings, trường hợp không có quyền hoặc ngoài ngân sách, hợp đồng quyền ghi và người sở hữu từng webhook. |
| Người vận hành có quyền | Lịch Weather Watch, Continuous Learning, Knowledge & Media, Open Data, Self-Update, Self-QA; B09 shadow/review và mọi workflow nối tiếp. Kiểm cấu hình Vercel live cũ và writer có thể gọi API trực tiếp. | Trigger và đích từng writer, lượt cuối trước freeze, hàng đợi đã drain/hủy và mốc không còn ghi. Kiểm `main` lại ngay trước tích hợp. |
| Chủ dữ liệu và người vận hành | Đối chiếu Neon project → branch → endpoint → database/schema → role với GitHub environment và Vercel. Kiểm kê từ metadata được cấp quyền, giữ tên liên kết và quyền ở hồ sơ riêng. | Chứng cứ TLS/role/pool mới, sao lưu mã hóa kiểm tra checksum/restore, danh sách cần giữ và rollback đích mới. |
| Người vận hành và QA | Trên staged mới, đo cold/warm, mức dùng pool, tần suất timeout và health; kiểm phiên, ngoại tuyến và thao tác phục hồi. Chuẩn bị đường rollback đã thử và xác nhận quota. | SHA deployment, số liệu thiết bị thật, DB fingerprint, hạn mức và người duyệt trước mỗi lần đổi domain/rotation. |

Tách hồ sơ GitHub có quyền thật với biên nhận mô phỏng. Khi `main` thay đổi trước freeze, lấy lại merge-base, phân loại commit phát sinh, dựng lại commit tích hợp bằng tree đã duyệt và tái chạy check đúng SHA. Giữ `NO-GO` nếu writer còn chạy hoặc nguồn gốc quyền ghi chưa rõ.

Mục tiêu 40–60 USD/tháng và trần 100 USD/tháng trên toàn hệ thống. Dự toán ban đầu để owner duyệt gồm DB và backup 20–25, ứng dụng và giám sát 15–20, nguồn/mô hình đã duyệt 0–10, dự phòng 5 USD/tháng. Xác minh giá/quotas và khả năng scale-to-zero theo plan thực tế, theo dõi egress, connection và chi phí snapshot song song. Kiểm ngân sách cả môi trường cũ cho tới khi hết retention. Giữ staging khóa nếu chưa có giá, phạm vi hoặc chủ thể chịu trách nhiệm. Cron, nguồn thật, pilot, huấn luyện và phát hành là các phê duyệt sau.
