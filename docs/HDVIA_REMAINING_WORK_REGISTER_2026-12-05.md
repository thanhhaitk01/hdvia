# HDVIA — Sổ công việc tổng hợp trước phát hành

Ngày rà soát: 05/12/2026  
Nhánh rà soát: `release/hdvia-public-launch-2026-12-07`  
PR tích hợp: #55  
Nguyên tắc: không thay đổi Production, không xóa dữ liệu cũ, không gộp schema khi chưa có dry-run/backup/rollback; không đánh dấu hoàn tất nếu thiếu commit và bằng chứng kiểm thử.

## 1. Mục tiêu đã thống nhất

- Mục tiêu mở công khai HDVIA: 07/12/2026.
- Mục tiêu cuộc thi đầu tiên: 08/12/2026.
- Giữ đầy đủ chức năng hiện có; hợp nhất cách điều phối và trình bày, không cắt module/capability.
- Hành Trình AI là điểm giao tiếp trung tâm, vẫn phải có thuyết minh/giới thiệu tuyến, bản đồ, thời tiết, cảnh báo, Plan B và tri thức điểm đến.
- PC và mobile đều phải có trải nghiệm hoàn chỉnh; tiếng Việt là mặc định.
- Dữ liệu thu thập tự động chỉ là candidate; không tự nâng thành VERIFIED/PUBLISHED.
- Chi phí thấp: tránh commit/triển khai lặp, tránh chạy stress test vô hạn và không dùng dịch vụ tính phí nếu chưa có ngân sách rõ.
- Chỉ hợp nhất và triển khai Production khi toàn bộ cổng phát hành đạt.

## 2. Tình trạng kỹ thuật quan sát được

- PR #55 đang mở dạng Draft; nhánh release hiện tại là `release/hdvia-public-launch-2026-12-07`.
- Vercel Preview cho commit `a7e74f408d58ea1eaabd414e51041a6f8d082b14` báo READY. Đây là Preview, không phải Production.
- Workflow `HDVIA 2.1 Self QA`: các bước release contract, compile, 2.1 smoke, 100 itinerary, weather/risk/route/Plan B đã thành công; bước stress matrix đang chạy tại thời điểm rà soát; answer contract và summary chưa có kết quả.
- Workflow `HDVIA Data Regression Tests` đã FAILED ở bước `Run focused regression tests`; warehouse self-audit bị skipped. Cần lấy log chi tiết và xác định test lỗi trước khi sửa. Không được kết luận QA xanh.
- Kiểm thử trình duyệt tự động chưa chạy được do hạn mức công cụ ngoài thiếu số dư; không được phát sinh thêm chi phí ngoài dự kiến.
- Không có thay đổi Production nào được thực hiện trong đợt này.

## 3. Danh mục việc còn phải xử lý

### A. Hợp nhất kiến trúc và dữ liệu
- [ ] Lập inventory toàn bộ nguồn dữ liệu, schema, API, job, UI và quyền truy cập.
- [ ] Đối chiếu schema legacy trong `warehouse.py` với 8 miền trong `data_core.py`; xác định canonical ID, natural key, alias, tên hành chính cũ/mới.
- [ ] Báo cáo duplicate, conflict, missing reference và dữ liệu không có nguồn.
- [ ] Thiết kế migration dry-run, backup, số liệu trước/sau và rollback; chỉ chuyển dữ liệu sau khi đối chiếu đạt.
- [ ] Đưa mọi luồng Hành Trình AI, Q&A, API, admin và learning qua repository/service chuẩn; không tạo truy vấn dữ liệu trùng.
- [ ] Chuẩn hóa hợp đồng giữa các engine/orchestrator, timeout, degraded mode, cache TTL và evidence.
- [ ] Không tự động gộp bản ghi mâu thuẫn hoặc xóa schema legacy khi chưa có kiểm chứng.

### B. Chất lượng dữ liệu du lịch Việt Nam
- [ ] Mở rộng quan hệ tỉnh/thành → xã/phường/đặc khu → thôn/làng → POI; lưu mã, tên cũ/mới, alias và hiệu lực thời gian.
- [ ] Kiểm tra dữ liệu lịch sử địa giới trước/sau 2025; không làm mất dữ liệu xã cũ khi sáp nhập.
- [ ] Kiểm tra tuyến nhiều điểm; không được chỉ trả ngày 1/điểm đầu.
- [ ] Kiểm tra thông tin văn hóa, lịch sử, con người, kinh tế, lễ hội, làng nghề, đặc sản và thuyết minh HDV.
- [ ] Weather, air quality, marine, routing, geocoding phải có timestamp, nguồn, trạng thái freshness và fallback.
- [ ] Thiếu dữ liệu phải nói rõ thiếu gì; không bịa khoảng cách, giờ mở cửa, giá, ảnh hoặc sự kiện.
- [ ] Quy tắc nhận diện Hoàng Sa và Trường Sa theo lập trường chủ quyền Việt Nam đã thống nhất; cần có test hồi quy.
- [ ] Ảnh phải gắn đúng entity/POI, kiểm tra quyền sử dụng và không thay ảnh chỉ vì từ khóa gần giống.
- [ ] Hệ thống tự đặt câu hỏi/tự QA chỉ tạo tín hiệu/candidate; không tự xuất bản tri thức đã xác minh.

### C. Hành Trình AI và trải nghiệm hợp nhất
- [ ] Hành Trình AI là điểm vào chính; giữ các capability của 4 module đã thống nhất, không bỏ chức năng.
- [ ] Một kết quả thống nhất cho thuyết minh, timeline, bản đồ, thời tiết, cảnh báo, Plan B, POI, nguồn và độ tin cậy.
- [ ] Xử lý lỗi anchor bản đồ, vùng nội dung trùng lặp và các thành phần bị ẩn bởi điều kiện từ khóa.
- [ ] Hỏi tiếp phải hiểu ngữ cảnh hành trình trước đó.
- [ ] Không hiển thị log, trace, trạng thái nội bộ hoặc thuật ngữ kỹ thuật cho khách.
- [ ] Responsive PC/mobile; kiểm tra menu, đăng nhập, hồ sơ, bản đồ, chatbot và các module đã giữ lại.
- [ ] Giữ logo Neon Cyan/Navy đã duyệt ở góc trái header; không tự redesign giao diện.

### D. Tài khoản, xác thực và phân quyền
- [ ] Kiểm tra đăng nhập email/điện thoại, Google/Facebook và phiên dùng chung giữa module.
- [ ] Đối chiếu cấu hình OAuth ở đúng Vercel project/domain; xác minh callback, secret và redeploy theo đúng môi trường. Không ghi secret vào repo/log.
- [ ] Kiểm tra HDV license verification, partner verification và quyền USER/GUIDE/PARTNER/ADMIN/SUPER_ADMIN.
- [ ] Pending/rejected/suspended phải bị từ chối quyền phù hợp; server-side permission là nguồn chuẩn.
- [ ] Kiểm tra luồng quên mật khẩu: không để liên kết placeholder; chỉ bật reset khi email delivery và token expiry/rate limit đã cấu hình.
- [ ] Kiểm tra xóa tài khoản/dữ liệu, session invalidation và audit log.
- [ ] Không để public leaderboard lộ email, số điện thoại, hồ sơ xác minh hay giấy phép.

### E. Cuộc thi tuần và Vinh danh
- [ ] Trang Cuộc thi & Vinh danh phải xem công khai không cần đăng nhập: thể lệ, lịch, trạng thái, kết quả đã công bố, lịch sử tuần/tháng/quý.
- [ ] Đăng nhập mới được đăng ký, dự thi và xem kết quả cá nhân.
- [ ] Công khai tên/avatar chỉ khi người dự thi opt-in; mặc định ẩn danh.
- [ ] Phân quyền admin cho nhập/duyệt câu hỏi, chấm/điều chỉnh, giải quyết khiếu nại và công bố.
- [ ] Giữ lịch tuần Chủ nhật 20:00–21:00; cấu hình riêng kỳ khai mạc 08/12/2026 mà không phá lịch tuần và không làm trùng khóa tuần.
- [ ] 200 câu VERIFIED theo cơ cấu FOUNDATION 60, SPECIALIST 60, SCENARIO 50, EXPERT 30; hiện chưa có bằng chứng kho câu đủ.
- [ ] Không mở kỳ chính thức nếu thiếu câu đã kiểm chứng.
- [ ] Một lượt/user/kỳ; khóa giờ thi, lưu đáp án server-side, chấm server-side, chống race condition và gian lận.
- [ ] Bảng tuần → tháng → quý, đồng điểm, khiếu nại, kết quả tạm thời/chính thức và audit trail.
- [ ] Tách điểm thi với điểm đóng góp tri thức; chỉ tính đóng góp đã duyệt.
- [ ] Không hardcode tiền thưởng nếu chưa có quy chế và ngân sách được xác nhận.

### F. An toàn vận hành và phát hành
- [ ] Lấy log và sửa nguyên nhân gốc của Data Regression FAILED.
- [ ] Chạy lại toàn bộ CI trên đúng head SHA; tất cả required checks xanh.
- [ ] Hoàn tất browser smoke PC/mobile, network/console và các luồng chính.
- [ ] Kiểm thử rate limit, abuse, tải, concurrency, PII, CSRF, quyền và lỗi degraded.
- [ ] Xác nhận persistent DB trên Vercel; backup/restore/rollback có bằng chứng.
- [ ] Kiểm tra health checks, monitoring, error alert, chi phí/tác vụ và giới hạn sử dụng.
- [ ] Điều khoản, quyền riêng tư, xóa dữ liệu, liên hệ hỗ trợ, phản hồi lỗi và quy trình sự cố.
- [ ] Pilot với HDV theo tuyến thực tế, xử lý lỗi nghiêm trọng trước khi mở rộng.
- [ ] Chỉ merge PR #55 và triển khai Production khi tất cả cổng phát hành đạt.

### G. Tăng trưởng sau phát hành
- [ ] SEO organic: sitemap, robots, canonical, metadata, JSON-LD, trang thông tin địa điểm và Google indexing.
- [ ] Không dùng quảng cáo Google/Facebook trả phí ở giai đoạn đầu; ưu tiên nội dung hữu ích, SEO và mạng xã hội tự nhiên.
- [ ] Theo dõi hàng tuần: active users, task completion, evidence rate, lỗi, latency, cost/task, phản hồi HDV, lỗi dữ liệu xác nhận/khắc phục.

## 4. Việc ưu tiên thực hiện theo thứ tự phụ thuộc

1. Chốt lỗi CI/Data Regression và kiểm tra chính xác head SHA.
2. Kiểm toán route/permissions/schema và kiểm kê dữ liệu cuộc thi trước khi migration.
3. Sửa luồng công khai Championship + quyền riêng tư + lịch kỳ khai mạc + lịch tuần.
4. Hoàn thiện dữ liệu câu hỏi đã xác minh; không tạo câu giả để đủ số lượng.
5. Chạy regression toàn hệ thống, PC/mobile, dữ liệu và security.
6. Pilot thực tế; tổng hợp lỗi và sửa theo nguyên nhân gốc.
7. Backup/rollback, monitoring, cost guardrails, tài liệu công khai.
8. Chỉ sau khi đạt tất cả mới bỏ Draft, merge và phát hành.

## 5. Điều kiện chuyển trạng thái DONE

Mỗi việc phải có đủ: commit SHA, test cụ thể, kết quả pass/fail, dữ liệu/route đã kiểm tra, và nếu liên quan migration thì có dry-run + backup + rollback. Tài liệu kế hoạch hoặc Vercel Preview READY không tự động chứng minh tính năng đã hoàn tất.
