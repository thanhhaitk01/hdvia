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


## 6. Sổ bàn giao liên cuộc trò chuyện — 14 mốc bắt buộc

Đây là khung nghiệm thu cố định theo yêu cầu của chủ dự án ngày 05/12/2026. Mọi phiên làm việc tiếp theo phải đọc mục này và cập nhật trạng thái, không tự ý đổi thứ tự hoặc bỏ chi tiết.

1. **Bố cục giao diện đã chốt:** PC ba vùng (Điều khiển AI / Nội dung hành trình / Phân tích và hỗ trợ); Mobile một cột, thao tác cảm ứng.
2. **Quyết định UI/UX:** Navy–Neon Cyan; logo Neon Cyan/Navy đã duyệt; header, tiếng Việt, Hành Trình AI là điểm vào chính; không tự ý redesign hoặc xóa chức năng.
3. **Bản đồ:** giữ bản đồ tương tác, toàn bộ điểm hành trình, tuyến đường, khoảng cách/thời gian, chọn POI, nội dung, thời tiết/rủi ro/Plan B; PC và Mobile.
4. **Hành Trình AI:** hành trình nhiều ngày/điểm, thuyết minh, văn hóa/lịch sử/con người/kinh tế/ẩm thực/lễ hội, hội thoại theo ngữ cảnh, thời tiết và phương án dự phòng; không bịa dữ liệu.
5. **Kho dữ liệu và tri thức:** tỉnh/thành → xã/phường/đặc khu → làng/thôn → POI; ánh xạ địa giới cũ/mới, bảy lớp Journey Data Fusion, provenance, timestamp, freshness, confidence, status.
6. **Ảnh và đa phương tiện:** ảnh phải đúng POI, có nguồn/quyền sử dụng; không hiển thị ảnh sai hoặc coi tìm được ảnh là đã xác minh.
7. **Tự học/tự QA:** AI tự đặt câu hỏi, tự kiểm tra và thu thập; kết quả chỉ là candidate cho tới khi được duyệt, không tự xuất bản VERIFIED/PUBLISHED.
8. **Tài khoản và xác thực:** email/điện thoại, Google/Facebook, phiên thống nhất; xác minh giấy phép HDV và hồ sơ đối tác; kiểm thử OAuth/reset password.
9. **Phân quyền và quyền riêng tư:** USER/GUIDE/PARTNER/ADMIN/SUPER_ADMIN; server-side permission authoritative; kiểm thử pending/rejected/suspended; bảo vệ PII và xóa dữ liệu.
10. **Cuộc thi HDVIA:** cấu trúc 200 câu theo 4 nhóm; lịch tuần Chủ nhật 20:00–21:00 và kỳ khai mạc riêng 08/12/2026; chỉ dùng câu VERIFIED; một lượt/kỳ, chấm server-side.
11. **Bảng xếp hạng và Vinh danh:** công khai thể lệ/lịch/kết quả được phép; opt-in tên/avatar; lịch sử tuần/tháng/quý; tách điểm thi và điểm đóng góp đã duyệt; audit trail.
12. **Kiến trúc hợp nhất:** inventory module/API/engine/schema/route; chuẩn hóa service/repository; xử lý trùng schema và engine; migration dry-run/backup/rollback; không làm mất chức năng cũ.
13. **Chi phí và vận hành:** tránh project/dịch vụ trùng; giới hạn tần suất job, tải và stress; cache/rate-limit; monitoring, backup/restore/rollback, chi phí mỗi tác vụ.
14. **Kiểm thử và phát hành:** kiểm thử hồi quy toàn hệ thống sau thay đổi liên quan; PC/mobile, tuyến thực tế, security, pilot, điều khoản/chính sách; chỉ merge/Production khi mọi cổng phát hành đạt.

### Quy tắc phối hợp và báo cáo bắt buộc

- Không coi 14 mốc là 14 dự án rời. Chúng là một hệ thống tích hợp; mọi thay đổi phải đánh giá ảnh hưởng chéo.
- Khi có lỗi: truy nguyên nhân gốc → kiểm tra các luồng phụ thuộc → sửa theo nhóm → chạy lại bộ regression liên quan và rà soát tổng thể 14 mốc trước khi kết luận.
- Báo cáo theo từng mốc: việc đã làm, commit/PR, kiểm thử và kết quả, lỗi còn lại, ảnh hưởng chéo, bước kế tiếp.
- Chỉ ghi DONE khi có bằng chứng; ghi rõ NOT VERIFIED nếu chưa kiểm chứng.
- Không merge hoặc deploy Production nếu chưa đạt release gates và chưa có xác nhận kỹ thuật.

## 7. Nhật ký phiên làm việc và điểm tiếp tục — 05/12/2026

### Điểm tiếp tục được xác minh

- Branch: `release/hdvia-public-launch-2026-12-07`.
- PR tích hợp: #55 (Draft, chưa merge).
- Head SHA tại lúc kiểm tra: `4d592ea68805694f489dbe5bc978d184444f70d8`.
- Không thay đổi Production.
- Sổ công việc này là điểm bàn giao chính; trước khi tiếp tục phải xác minh lại head SHA và CI mới nhất.

### Phát hiện CI mới từ log thực tế

- Workflow run `47519408830`, job `145672148020`, commit `4d592ea...`: Championship QA thất bại ở bài test `JourneyChatContractTests.test_chat_displays_structured_travel_sections`.
- Workflow run `47518937278`, job `145670694451`, commit `a7e74f...`: Data Regression thất bại ở cùng bài test; 128 tests đã chạy, 1 failure.
- Nguyên nhân trực tiếp đã xác minh: test `tests/test_championship_rules.py:127` đọc riêng `templates/journey.html` rồi tìm chuỗi `function renderStructuredResult(result)`; nhưng template tải `static/hdvia-journey-chat.js` bằng script tag, và hàm thực tế nằm trong tệp JS đó.
- Đã xác minh `static/hdvia-journey-chat.js` có `renderStructuredResult`, `journey-briefing-section`, `journey-risk-list`, `journey-backup-list`. Chuỗi `Nguồn tham chiếu và căn cứ` không có trong template hoặc JS này; cần truy nguyên hợp đồng evidence ở API/engine trước khi thay đổi assertion. Không được xóa assertion này chỉ để làm CI xanh.
- Các test lịch thi, week key, scoring phía server, 1 lượt/user/tuần, payload không lộ answer key/source và trạng thái route trong suite Championship đều PASS trong run `47519408830`; chỉ bài test giao diện nêu trên FAIL.
- Run `47518937232` (2.1 Self QA) khi kiểm tra còn IN_PROGRESS: compile, smoke, 100 itinerary, weather/risk/route/Plan-B đều PASS; stress matrix đang chạy, answer contract và summary chưa hoàn tất.
- Việc tiếp theo: (1) kiểm tra luồng evidence/reference phrase và contract thực tế trong API/engine; (2) sửa test để kiểm tra đúng template + JS + hợp đồng evidence, không làm yếu yêu cầu; (3) chạy lại suite 9 test Championship và Data Regression 128 test; (4) tiếp tục kiểm tra toàn bộ 14 mốc, cập nhật trạng thái ở đây.


### Cập nhật tiếp theo trong phiên — 05/12/2026

- Đã lưu khung bàn giao 14 mốc vào sổ công việc trong commit `c415bd2d2b3079239bccb2fd7be899a6f22d0b57`.
- Đã xác minh test thất bại không phải do thiếu hàm dựng kết quả: `renderStructuredResult(result)` tồn tại trong `static/hdvia-journey-chat.js`, không nằm inline trong template. Test cũ chỉ đọc HTML nên kiểm tra sai file.
- Đã bổ sung hiển thị phần **“Nguồn tham chiếu và căn cứ”** trong kết quả hội thoại có dữ liệu `knowledge_evidence`/nguồn; nội dung dùng text node để tránh render HTML không an toàn, giới hạn số mục hiển thị và ghi rõ tài liệu tham khảo không tự động đồng nghĩa đã xác minh.
- Đã cập nhật test kiểm tra đúng cặp template + JavaScript và kiểm tra hợp đồng hiển thị evidence. Các commit code: `9c633c303a88f09eb4185214fa33af2e4ed6b66e` (JS), `55b9772cb255f763e92a15ec43700f8db8c44fb5` (test).
- Workflow mới `47520373441` (Championship QA) đang chạy trên commit JS tại thời điểm kiểm tra; chưa có kết quả cuối. Cần xác minh test commit mới nhất có được CI bao phủ hay không và chạy lại regression đầy đủ.
- Trạng thái thay đổi: chưa merge PR, chưa deploy Production. DONE chưa được cấp cho mốc nào chỉ dựa trên thay đổi này; cần kết quả CI xanh và kiểm thử UI thực tế.


### Bằng chứng CI bổ sung — 05/12/2026

- PR workflow trên commit test `55b9772...`: Data Regression run `47520378706` PASS; job `145675198051`.
  - `python -m unittest discover -s tests -p "test_*.py" -v`: **128 tests PASS**.
  - Warehouse self-audit: `passed=true`, `failure_count=0`, `warnings=[]`.
  - Snapshot kiểm toán: 10 verified knowledge records, 69 research memory records; không có failed records trong hai file đã kiểm tra. Một ledger có 4 repeated records nhưng audit hiện vẫn PASS; cần xem semantics/dedup của ledger trước khi kết luận dữ liệu không trùng.
  - Coordinate refresh trong job: 1 target checked, 1 new coordinate, 0 errors, 0 unresolved.
- PR workflow Championship run `47520378765`: PASS.
- Push workflow Championship run `47520399170`: PASS, gồm cả regression và release contract.
- PR workflow 2.1 Self QA run `47520378718`: tại lần kiểm tra tiếp theo, release contract, compile, 2.1 smoke, 100-itinerary matrix và weather/risk/route/Plan-B regression đều PASS; bounded 10,000-question stress test đang chạy; answer contract và summary còn pending.
- Như vậy, lỗi test đọc nhầm file HTML đã được khắc phục và suite 128 test + audit dữ liệu đã xanh trên commit test. Tuy nhiên, không suy rộng kết quả này thành xác nhận toàn bộ hệ thống hoặc dữ liệu Việt Nam đã đầy đủ.
- Mốc phát hành vẫn BLOCKED cho tới khi hoàn tất stress/answer contract, kiểm tra PR head cuối, UI thực tế, security/OAuth, dữ liệu/tuyến pilot và các cổng còn lại trong 14 mốc.


### Rà soát mốc 3 — Bản đồ và rà soát ledger — 05/12/2026

- Đã đọc trực tiếp `templates/journey.html`: phần tử `id="journey-map"` hiện bọc nội dung `journey-timeline` (timeline các ngày), không phải bản đồ tương tác.
- Đã rà soát `static/hdvia-journey-chat.js` và tìm kiếm các tích hợp Leaflet/Mapbox/Google Maps trong repository: chưa tìm thấy khởi tạo bản đồ hoặc lớp tile/marker trong luồng Hành Trình AI. Link điều hướng “Bản đồ” hiện trỏ tới `/journey#journey-map`, tức vị trí timeline.
- Đây là GAP chức năng thực tế so với mốc 3 đã thống nhất; không được đánh dấu bản đồ là hoàn thành chỉ vì có icon hoặc anchor. Cần bổ sung bản đồ tương tác cho toàn tuyến, marker từng POI, thứ tự tuyến, khoảng cách/thời gian, trạng thái thiếu tọa độ và responsive PC/mobile. Cần tái sử dụng tọa độ/routing đã có; không thêm dịch vụ trả phí nếu chưa cần.
- Về `research_completion_ledger.jsonl`: đã đọc `research_completion_ledger.py` và test `test_ledger_replay_ignores_observation_timestamp_but_checks_state`. Các dòng lặp cùng `record_id` và cùng `state_fingerprint`, chỉ khác `observed_at`, được thiết kế để audit nhận diện là replay hợp lệ; test yêu cầu `repeated_records=1` vẫn PASS. Audit đồng thời phải FAIL nếu cùng completion/record ID nhưng state fingerprint xung đột. Vì vậy 4 repeated records hiện tại không phải bằng chứng lỗi dữ liệu; không xóa chúng.
- QA 2.1 run `47520378718` vẫn đang ở bước stress 10.000 câu hỏi tại lần kiểm tra này; các bước trước đã PASS, answer contract và summary chưa chạy. Cần kiểm tra lại sau.
- Kết luận cho mốc 3: **NOT DONE / GAP CONFIRMED**. Công việc tiếp theo là rà soát nguồn tọa độ và routing, chọn cách tích hợp bản đồ miễn phí phù hợp với CSP/layout hiện tại, viết test contract cho marker/tuyến/no-coordinate và responsive, rồi mới triển khai một thay đổi tích hợp.


### Rà soát mốc 3 — Tái sử dụng định tuyến và tọa độ — bổ sung 05/12/2026

- Xác nhận `public_apis.route(coords, profile="driving")` đã có, dùng OSRM public demo server. Chú thích trong mã yêu cầu cache và giới hạn tần suất cho traffic production; không được gọi dồn dập theo từng render.
- `_safe_journey_analyze` đã chuẩn hóa `result.places`, tạo `destination_context`, và có nhánh bổ sung lat/lon từ Deep World Research. `_destination_context_for_places` có thể đưa `coordinates` vào thẻ địa điểm khi nghiên cứu thành công.
- `/api/v1/journey/analyze` đã trả JSON kết quả hành trình; đây là nguồn dữ liệu để giao diện bản đồ dùng lại, không cần thêm endpoint hay API trả phí trước khi chứng minh thiếu.
- Khoảng cách/thời gian cấp ngày hiện có thể có trong `result.days[].distance_km` và `estimated_drive_minutes`; chưa xác minh mọi tuyến đều có số liệu hoặc nguồn/cách tính nhất quán. Không được hiển thị số ước tính như số đo thực tế.
- Thiết kế xử lý bản đồ đề xuất: (1) dựng danh sách điểm theo đúng thứ tự itinerary; (2) chỉ nhận tọa độ có lat/lon hợp lệ và gắn nguồn; (3) gọi OSRM một lần cho chuỗi tọa độ đủ điều kiện, có cache/rate-limit/timeout; (4) nếu lỗi hoặc thiếu điểm thì hiển thị các marker hợp lệ và thông báo rõ phần tuyến chưa xác định; (5) không nối đường thẳng giả hoặc tự geocode mơ hồ; (6) map tiles dùng OpenStreetMap với attribution hiển thị đúng, kiểm tra chính sách tile/traffic trước public launch.
- Chưa sửa giao diện trong bước này vì cần kiểm tra CSP, bố cục PC/mobile, nguồn tọa độ, quyền dùng tile và hợp đồng dữ liệu trước khi thêm thư viện/bản đồ. Không thêm package backend; cần quyết định thư viện frontend tối thiểu hoặc giải pháp bản đồ nhẹ sau kiểm tra CSP.
- QA run `47520378718`: tại lần poll mới nhất vẫn ở bước stress 10.000 câu hỏi; các bước 1–9 PASS, answer contract và summary còn chờ. Không được báo run PASS cho tới khi job kết thúc.


### Kiểm tra CSP ảnh hưởng bản đồ — bổ sung 05/12/2026

- Đã đọc trực tiếp cấu hình `_response_hardening` trong `app.py`. CSP hiện đặt `img-src 'self' data: https://images.unsplash.com https://commons.wikimedia.org https://*.wikimedia.org https://*.cloudimg.io`; chưa có nguồn tile OpenStreetMap.
- Vì tile bản đồ thường được tải như ảnh từ máy chủ tile, nếu chọn OSM tile mà không cập nhật CSP theo đúng host được phép thì trình duyệt sẽ chặn tile. Đây là một phụ thuộc bảo mật cần xử lý cùng lúc với bản đồ, không phải lỗi tọa độ/OSRM.
- Chưa thay CSP hoặc thêm thư viện ở bước này: trước tiên phải chốt nhà cung cấp tile, chính sách sử dụng/attribution và kiểm tra network origins thực tế; chỉ mở đúng host cần thiết, không dùng wildcard rộng. Cũng phải kiểm tra CSP cho script/style nếu dùng thư viện ngoài; ưu tiên tự host asset để giữ CSP chặt.
- Trạng thái mốc 3 vẫn **NOT DONE / GAP CONFIRMED**. Bước tiếp theo: kiểm tra cấu trúc asset/template hiện có và nguồn tọa độ catalog, sau đó triển khai map frontend tối thiểu cùng CSP/attribution/cache/rate-limit và regression cho thiếu tọa độ, lỗi OSRM, PC/mobile.
- QA run `47520378718` tại lần kiểm tra gần nhất vẫn IN_PROGRESS ở stress matrix 10.000 câu hỏi; không suy diễn thành PASS.


### Rà soát Championship — công khai, riêng tư và quy tắc giải thưởng — bổ sung 05/12/2026

- Đã đọc trực tiếp `championship.py` và `templates/championship.html`; xác nhận có các GAP so với yêu cầu phát hành, không chỉ là thiếu giao diện:
  1. Route landing `/championship/` trả 404 ngoài khung giờ thi Chủ nhật 20:00–21:00; trong khung giờ lại chuyển người chưa đăng nhập sang trang đăng nhập. Vì vậy khách không thể xem thể lệ/lịch/kết quả công khai như yêu cầu.
  2. Leaderboard hiện truy vấn `users.name` và render tên trực tiếp, chưa thấy cơ chế opt-in tên/avatar trong luồng này. Không được công khai bảng xếp hạng chính thức trước khi có consent/ẩn danh mặc định.
  3. Template đang hiển thị giải nhất `200.000đ` hardcode; sổ bàn giao yêu cầu không công bố tiền thưởng nếu chưa có quy chế và ngân sách được xác nhận. Cần bỏ giá trị mặc định hoặc chỉ render từ cấu hình đã được duyệt.
  4. Màn landing hiện chỉ hiển thị leaderboard tuần hiện tại trong khung giờ; chưa có bằng chứng trang lịch sử tuần/tháng/quý và kết quả đã công bố công khai.
- Các kiểm soát server-side hiện có đã quan sát được: đề thi chỉ chọn câu `active=1 AND verified=1`; thiếu đủ 200 câu theo cơ cấu sẽ trả 409; attempt có unique(user_id, week_key); endpoint lấy câu hỏi không trả correct_index; lưu đáp án và chấm ở server. Các điểm này không thay thế kiểm thử concurrency, consent, lịch khai mạc và public visibility.
- Trạng thái mốc 10–11: **NOT DONE / BLOCKED** cho đến khi xử lý public landing, opt-in/ẩn danh, lịch sử kết quả, giải thưởng, và xác minh 200 câu VERIFIED + lịch khai mạc riêng. Không sửa nóng route/template chỉ để bỏ 404; cần thiết kế view công khai tách khỏi thao tác dự thi có đăng nhập, rồi viết test cho anonymous/authenticated/out-of-window/in-window.
- Rà soát xác thực: `effective_role()` đã hạ GUIDE/PARTNER chưa VERIFIED về USER và `role_required` dùng effective role. Tuy nhiên `ai_connect_guard` hiện lấy quyền từ `u["role"]` thô thay vì `effective_role(u)`; đây là sai lệch policy cần sửa đồng bộ và thêm test pending/rejected/suspended trước khi đánh dấu mốc 9 đạt.
- OAuth: `oauth.py` chỉ đăng ký provider khi có đủ cặp client ID/secret; chưa có bằng chứng môi trường Vercel/domain thực tế đang cấu hình đúng. Trạng thái Google/Facebook vẫn **NOT VERIFIED**, không được tuyên bố đã hoạt động.
- UI: base template đang nạp nhiều lớp CSS toàn cục chồng nhau; chưa có browser visual regression. Không xóa/consolidate CSS khi chưa có ảnh chụp PC/mobile và kiểm tra cascade, vì có nguy cơ phá giao diện đã duyệt.
- QA 2.1 run `47520378718` tại lần poll tiếp tục vẫn IN_PROGRESS ở stress matrix; answer contract và release summary còn pending.


### Sửa sai lệch phân quyền AI Connect — 05/12/2026

- Đã sửa `ai_connect_guard` trong `app.py` để lấy quyền từ `effective_role(u)`, thống nhất với `permission_required`. Không còn dùng trực tiếp `u["role"]` làm nguồn phân quyền cho endpoint AI Connect.
- Đã thêm test `test_ai_connect_uses_verified_effective_role_not_raw_user_role` vào `tests/test_identity_authorization_hardening_2_4_1.py`; test cô lập đúng block decorator và xác nhận vai trò đã xác minh là nguồn quyền.
- Commit code: `99c7c24102e73f215b68d1f1b03e212a7c6ad3be`; commit test: `4f8c68a9674e85244acf1495d051eb6bd87d7f8b`.
- Lưu ý: permission map hiện tại có `ai.assistant.use` ở cả USER và GUIDE; vì vậy thay đổi này là chuẩn hóa policy và ngăn sai lệch khi permission map thay đổi, không khẳng định đã tạo ra khác biệt truy cập cho mọi tài khoản ngay lúc này.
- Trạng thái: **CODE FIXED / TEST ADDED / CI NOT YET VERIFIED**. Chờ workflow chạy trên head mới; nếu fail phải đọc log, không nới test. Cần tiếp tục kiểm thử route với hồ sơ GUIDE/PARTNER PENDING, REJECTED, VERIFIED và trạng thái tài khoản SUSPENDED.


### Sửa luồng trang công khai Championship — 05/12/2026

- Đã sửa route `/championship/`: trang thông tin không còn trả 404 ngoài khung giờ thi và không chuyển khách chưa đăng nhập sang trang login. Trang thông tin công khai ở cả ngoài và trong khung giờ; các API dự thi vẫn giữ yêu cầu đăng nhập và kiểm tra giờ thi ở server.
- Đã tách rõ nội dung cho khách chưa đăng nhập: xem thông tin/lịch, đăng nhập riêng khi muốn dự thi. Người đã đăng nhập tiếp tục đi qua kiểm tra trạng thái đủ điều kiện.
- Đã ngừng truy vấn/render tên người dự thi trên landing cho tới khi có cơ chế đồng ý công khai (opt-in) được triển khai và kiểm thử. Hiện không hiển thị leaderboard công khai; đây là lựa chọn bảo vệ riêng tư, chưa phải chức năng lịch sử bảng xếp hạng hoàn tất.
- Đã bỏ số tiền thưởng hardcode `200.000đ`; không công bố tiền thưởng khi chưa có quy chế/ngân sách được duyệt. Dòng “Miễn phí” trong hero chỉ mô tả truy cập thông tin, không xác nhận giải thưởng hoặc quyền lợi tài chính.
- Đã cập nhật test cho truy cập anonymous ngoài giờ và trong giờ thi, đồng thời kiểm tra trang không còn chuỗi tiền thưởng cũ.
- Commit route: `dd01981e9bceec98d93a9a2c144bfa6dc8cac7b4`; template: `548b799e3268a511dd63637b563487dd24e99a91`; tests: `49204937fb99339b122572f023771f2b7faa474d`.
- Trạng thái: **CODE CHANGED / TEST ADDED / CI PENDING**. Cần chạy Championship regression và full suite trên head mới; kiểm thử cả authenticated + anonymous, giờ mở/ngoài giờ, route API dự thi, không rò tên/email. Chưa có leaderboard public/history/consent, chưa xác nhận 200 câu VERIFIED hoặc lịch khai mạc riêng 08/12/2026.


### Điều tra CI thất bại sau thay đổi Championship — 05/12/2026

- CI chạy trên commit tích hợp `76ea5430dd03c899f7e1a59181e1c02d65863a15` đã bắt được lỗi thật trong test fixture: hai test truy cập landing trả HTTP 500 vì Flask test app được tạo từ module trong thư mục `tests/`, khiến template loader tìm `tests/templates/championship.html` và báo `TemplateNotFound: championship.html`. Đây là lỗi cấu hình môi trường kiểm thử, không phải lỗi route production.
- Data Regression cũng fail đúng hai test trên (129 tests, hai failures); không có bằng chứng các test nghiệp vụ dữ liệu khác fail. Vì suite dừng trước bước warehouse self-audit, audit không được chạy trong lần này.
- Đã sửa fixture trong `tests/test_championship_rules.py`: trỏ rõ `template_folder` và `static_folder` về thư mục gốc repository. Commit sửa test: `2a88e1261448093bdc19aa50034ff8aef5e100fe`.
- Trạng thái: **ROOT CAUSE IDENTIFIED / TEST FIX COMMITTED / CI RETEST NOT YET OBSERVED**. Cần xác nhận CI trên commit mới; không đánh dấu Championship hoặc Data Regression PASS dựa trên commit cũ. Nếu connector chưa trả run mới, tiếp tục kiểm tra PR workflow và chạy lại khi có run; không sửa nới assertion.


### Tiếp tục truy nguyên CI Championship — 05/12/2026

- Sau khi sửa template/static path, CI lần kế tiếp đã đi sâu hơn và chỉ ra nguyên nhân kế tiếp: template gọi `url_for('login')`, nhưng Flask test fixture độc lập chưa đăng ký endpoint `login`. Log xác nhận `BuildError: Could not build url for endpoint 'login'`; đây là thiếu route mô phỏng trong fixture, không phải thiếu route của ứng dụng thật.
- Đã đối chiếu `app.py` trên đúng nhánh phát hành: endpoint `login` tồn tại tại route `/login` (hàm `login`).
- Đã bổ sung endpoint login giả lập trong test fixture Championship để phản ánh hợp đồng route của ứng dụng, không thay đổi login/auth production. Commit: `e0f51795516dc0c03b448defad3459597e32c2b4`.
- Trạng thái: **ROOT CAUSE #2 IDENTIFIED / FIX COMMITTED / CI RETEST PENDING**. Phải chờ run trên commit mới để xác nhận. Không được suy ra test pass từ việc endpoint có mặt ở production.


### CI retest sau sửa fixture lần 2 — 05/12/2026

- Đã có workflow push mới trên commit sổ bàn giao `8b8c466f5ffc8f05102e1e5d321d5ad2756a59bc`: Championship QA run `47521797685` đang chạy. Job `145679573088` đã qua checkout/setup Python, đang cài dependencies; test và release contract chưa chạy.
- Hai lần CI trước đó đã cho thấy chuỗi nguyên nhân của fixture: lần đầu thiếu template path; lần hai thiếu endpoint login giả lập. Cả hai đã được xử lý riêng; không có thay đổi auth/login production.
- Trạng thái hiện tại: **CI RUNNING / NO PASS CLAIM**. Sau khi job xong phải đọc toàn bộ log và tiếp tục sửa nếu phát hiện lỗi mới.


### Kết quả CI sau sửa fixture Championship — 05/12/2026

- Championship QA run `47521797685`: **SUCCESS**. Các bước cài dependencies, Championship regression tests và release contract đều PASS trên commit `8b8c466f5ffc8f05102e1e5d321d5ad2756a59bc`.
- Data Regression run `47521802060`: **SUCCESS**. Cả focused regression tests và actual warehouse self-audit đều PASS trên cùng head commit.
- 2.1 Self QA run `47521802119`: vẫn **IN_PROGRESS**; các bước trước stress matrix (release contract, compile, 2.1 smoke, 100 itinerary regression, weather/risk/route/Plan B) đã PASS; bounded 10,000-question stress matrix đang chạy, answer contract và release summary chưa chạy.
- Như vậy hai lỗi fixture đã được sửa và xác nhận bằng CI mới; không còn treo lỗi test Championship/Data Regression ở head trên. Điều này không đồng nghĩa toàn bộ release gates/ra mắt đã đạt.


### Rà soát sâu cơ chế vận hành kỳ thi nhiều tuần — bổ sung 05/12/2026

- Đã đọc trực tiếp `championship.py` và `tests/test_championship_rules.py` trên nhánh phát hành.
- **Phát hiện 1 — vòng đời câu hỏi có nguy cơ làm cạn ngân hàng sau kỳ đầu:** `championship_question_usage` khai báo `question_id TEXT PRIMARY KEY`; khi bắt đầu kỳ, mỗi câu được ghi vào bảng này. Truy vấn chọn câu loại trừ mọi `question_id` đã xuất hiện trong bảng, không giới hạn theo `week_key`. Vì vậy câu đã dùng ở kỳ trước không thể được chọn lại ở kỳ sau. Nếu ngân hàng chỉ có đúng 200 câu VERIFIED theo cơ cấu đang yêu cầu cho một đề, kỳ tiếp theo sẽ không đủ 200 câu. Chưa thay đổi schema hoặc logic trong bước rà soát này; cần chốt chính sách quay vòng câu hỏi, chống lặp trong cùng kỳ và lưu lịch sử sử dụng trước khi sửa.
- **Phát hiện 2 — mốc chuyển giai đoạn phụ thuộc thời điểm khởi tạo schema:** nếu không có `HDVIA_CHAMPIONSHIP_LAUNCH_AT`, `init_schema()` đặt `launch_at` bằng thời điểm khởi tạo schema lần đầu. `_phase()` chuyển trạng thái sau 6 tháng tính từ mốc này. Chưa có bằng chứng cấu hình biến môi trường trên Vercel Production/Preview, do đó mốc chuyển giai đoạn đang **NOT VERIFIED** và có thể không khớp ngày khai mạc đã thống nhất. Cần xác nhận cấu hình thực tế hoặc thiết kế mốc khởi chạy được quản trị rõ ràng; không suy đoán giá trị.
- **Phát hiện 3 — kỳ khai mạc 08/12/2026 chưa có lịch riêng trong mã được rà soát:** `event_open()` chỉ mở Chủ nhật 20:00–21:00 giờ Việt Nam; route API bắt đầu/lấy câu/lưu câu trả lời phụ thuộc trực tiếp vào hàm này. Ngày 08/12/2026 là thứ Ba, nên không thể dùng lịch tuần hiện tại cho kỳ khai mạc. Chưa có giờ mở/đóng cụ thể được xác nhận trong sổ; không tự đặt giờ. Cần cấu hình event riêng, timezone, khóa attempt riêng và test phân biệt với week_key Chủ nhật.
- Test hiện tại kiểm tra lịch Chủ nhật, week key, chấm điểm server-side, payload không lộ đáp án/nguồn, và unique(user_id, week_key); chưa có test cho tái sử dụng câu qua nhiều tuần, mốc launch cố định, hoặc kỳ khai mạc ngày thường.
- PR #55 vẫn đang mở dạng Draft theo kết quả tra cứu mới nhất; nội dung PR cũng ghi rõ lịch khai mạc, ngân hàng 200 câu, consent và chống gian lận chưa hoàn tất.
- Trạng thái các điểm mới: **GAP CONFIRMED / NO PRODUCTION CHANGE**. Bước tiếp theo: thiết kế và kiểm thử chính sách question rotation + event calendar trước khi sửa logic; xác minh cấu hình môi trường qua kênh an toàn, tuyệt đối không ghi secrets vào repo/log.


### Rà soát xác thực, OAuth và quyền dữ liệu tài khoản — bổ sung 05/12/2026

- Đã đọc trực tiếp các luồng `current_user()`, `effective_role()`, `role_required()`, `permission_required()`, `ai_connect_guard()`, đăng nhập cục bộ, OAuth callback, hồ sơ HDV/đối tác và xóa tài khoản trên nhánh phát hành.
- **Đã xác nhận bằng mã:** `current_user()` đọc người dùng từ kho dữ liệu bền vững ở mỗi request, yêu cầu trạng thái ACTIVE và `session_version` trùng session; khi không xác minh được thì không dùng browser snapshot làm fallback xác thực. `effective_role()` hạ GUIDE/PARTNER về USER nếu hồ sơ không VERIFIED hoặc không đọc được trạng thái xác minh. `ai_connect_guard()` đã dùng effective role như ghi nhận trước.
- **Đã xác nhận bằng mã:** gửi hồ sơ HDV/đối tác đặt `users.role='USER'` trong lúc chờ duyệt; quyền nghiệp vụ không được cấp chỉ vì người dùng tự chọn loại tài khoản. OAuth callback cũng tạo/đăng nhập danh tính USER đối với tài khoản mới; chỉ hồ sơ đã được xác minh mới giữ quyền GUIDE/PARTNER hiện có.
- **Đã xác nhận bằng mã:** xóa tài khoản yêu cầu đăng nhập + CSRF; tạo tombstone lưu bản ghi lịch sử, xóa liên kết social và ẩn danh email/điện thoại ở user live row. Đây là hành vi soft-delete/anonymization, không phải xóa vật lý toàn bộ dữ liệu liên quan. Cần đối chiếu data-deletion policy và các bảng có user_id để xác nhận thời hạn lưu, dữ liệu được giữ lại và khả năng thực hiện yêu cầu xóa theo chính sách.
- **GAP CONFIRMED:** trong các route đăng nhập/đăng ký và phần app.py đã rà soát không thấy luồng quên mật khẩu/reset token; hồ sơ trước cũng ghi placeholder reset chưa được xác minh. Không bật liên kết reset cho tới khi có token dùng một lần, expiry, rate-limit, email delivery và test chống dò tài khoản.
- **OAuth NOT VERIFIED:** mã callback tạo URL theo host allowlist và Authlib quản lý state, nhưng chưa có bằng chứng cấu hình Google/Facebook/Zalo client ID/secret và callback URI trong đúng Vercel project/domain. Không được kết luận đăng nhập OAuth hoạt động chỉ dựa vào code.
- **Điểm cần kiểm thử bổ sung:** GUIDE/PARTNER PENDING, REJECTED, SUSPENDED; user status SUSPENDED; mất kết nối DB; session version đổi; ngắt provider cuối cùng; account deletion và kiểm kê retention/tombstone. Test hiện có chủ yếu là source-level assertions, chưa thay thế integration tests với DB và request thực tế.
- Chưa sửa production code trong lượt rà soát này; không thay đổi Production. Trạng thái mốc 8–9: **PARTIALLY VERIFIED / INTEGRATION & PROVIDER CONFIG NOT VERIFIED**. Mốc privacy/data deletion: **NOT DONE** cho tới khi hoàn tất inventory retention và policy mapping.
- QA 2.1 run `47521802119` vẫn còn ở bước bounded 10,000-question stress matrix khi poll gần nhất; answer contract và QA release summary chưa chạy. Không kết luận run PASS.


### Phát hiện bổ sung — đối chiếu role với nhóm nghiệp vụ và API quản trị dữ liệu

- **GAP CONFIRMED — cần ưu tiên trước phát hành:** `effective_role()` hiện chỉ kiểm tra hồ sơ có `verification_status == VERIFIED`, sau đó trả lại raw role GUIDE/PARTNER; chưa kiểm tra `user_identity_profiles.account_type` có khớp role hay không.
- Trang quản trị xác minh cho phép cập nhật `account_type` độc lập với role; trang quản lý người dùng cho phép cập nhật role độc lập. Vì vậy trạng thái lệch dữ liệu (ví dụ role GUIDE nhưng account_type là PARTNER/HOTEL, hoặc ngược lại) có thể tạo quyền nghiệp vụ không khớp nhóm được xác minh nếu cả hai trường vẫn VERIFIED.
- **GAP CONFIRMED:** hai API ingestion/search dữ liệu (`/api/v1/data-acquisition/fetch` và `/api/v1/data-acquisition/google-search`) kiểm tra raw `current_user()['role']` thay vì `effective_role()`. Hiện luồng nộp đơn thường hạ role về USER và route quản trị được bảo vệ, nhưng đây vẫn là điểm không nhất quán trong hợp đồng phân quyền; cần chuẩn hóa một nguồn quyền duy nhất.
- Đã xác nhận route duyệt HDV cập nhật role GUIDE và identity account_type GUIDE/VERIFIED cùng transaction; từ chối/yêu cầu bổ sung hạ role USER, tăng session_version. Cần rà soát tương tự toàn bộ luồng duyệt đối tác và thao tác admin sửa role.
- **Hướng sửa đề xuất, chưa triển khai:** xác định allowlist account_type hợp lệ cho GUIDE và PARTNER; effective_role chỉ trả quyền tương ứng khi cả role, account_type, verification_status và user status nhất quán. Chuẩn hóa tất cả route/API kiểm tra quyền qua decorator/helper chung; thêm integration tests cho mismatch, PENDING/REJECTED/SUSPENDED, account_type null/không hợp lệ, DB lỗi và session revocation. Không sửa riêng một endpoint.
- **Không thay đổi code trong lượt này** vì cần rà soát hết các route quản trị/đối tác và test matrix trước khi sửa đồng bộ.


### Sửa đồng bộ sai lệch quyền theo nhóm nghiệp vụ — 05/12/2026

- Đã triển khai trên nhánh release:
  - `effective_role()` chỉ giữ quyền GUIDE khi identity profile là `GUIDE/VERIFIED`.
  - Chỉ giữ quyền PARTNER khi identity profile thuộc một trong các nhóm `TOUR_OPERATOR, TRANSPORT, HOTEL, RESTAURANT, SHOPPING` và trạng thái VERIFIED.
  - Trang quản trị đổi role GUIDE/PARTNER nay yêu cầu đúng nhóm nghiệp vụ đã VERIFIED, không chỉ kiểm tra một tập account_type chung.
  - Hai API data acquisition fetch/search dùng `effective_role(current_user())` thay vì raw role để thống nhất nguồn phân quyền.
- Commit code: `166fe0b4f06fd81560b660e9e19a911a33195988`.
- Commit test: `2659241299ab179b472c150ac71645e9ca2af24b`; bổ sung source-contract tests cho role/account_type mismatch, cấp quyền quản trị và hai API acquisition.
- **Giới hạn bằng chứng:** test mới là source-contract tests, chưa thay thế integration tests bằng DB/request thật cho toàn bộ ma trận GUIDE/PARTNER, pending/rejected/suspended, DB failure và session revocation. Chưa có kết quả CI trên commit test mới; connector chưa trả workflow run cho commit này tại lần kiểm tra.
- Không sửa Production, không merge PR. Trạng thái mốc 9: **CODE FIX + TEST ADDED / CI & INTEGRATION NOT VERIFIED**.
- QA 2.1 run `47521802119` vẫn IN_PROGRESS tại lần poll gần nhất: stress matrix 10.000 câu hỏi đang chạy; answer contract và release summary pending. Không tính là PASS.


### Rà soát lại toàn bộ điểm kiểm tra quyền thô sau bản sửa — 05/12/2026

- Sau khi áp dụng commit `166fe0b`, rà soát lại đúng file `app.py` trên nhánh release cho thấy còn sót **API Google Search** dùng `current_user().get("role")` trực tiếp. API ingestion fetch đã được chuyển sang effective role, nhưng endpoint search chưa được thay do lần thay thế trước chỉ khớp một occurrence.
- Đã sửa điểm sót này: cả hai endpoint `/api/v1/data-acquisition/fetch` và `/api/v1/data-acquisition/google-search` hiện kiểm tra `effective_role(current_user())`. Commit bổ sung: `a4b29892d57a6bad53822ce2cfd63d145370167c`.
- Test source-contract đã thêm ở commit `2659241...` kiểm tra cả hai endpoint cùng dùng effective role; workflow mới trên commit bổ sung đang chạy: Championship QA run `47522994865` IN_PROGRESS. Chưa có kết quả Data Regression hoặc kết quả cuối.
- Đây là lý do phải rà soát lại toàn bộ luồng sau mỗi thay đổi: không kết luận đồng bộ phân quyền đã xong chỉ từ một lần sửa. Mốc 9 vẫn **CODE FIXED / CI & INTEGRATION NOT VERIFIED** cho tới khi test pass trên head mới và kiểm thử request/DB thực tế.


### Cập nhật kết quả CI và rà soát phân quyền tiếp nối — 05/12/2026

- Đã poll lại 2.1 Self QA run `47521802119`: **SUCCESS**. Tất cả bước đều hoàn tất thành công: release contract, compile Python, 2.1 intelligence smoke, ma trận hồi quy 100 hành trình, weather/risk/route/Plan B, stress matrix giới hạn 10.000 câu hỏi, answer contract và QA release summary.
- Đã poll Championship QA run `47522994865`: **SUCCESS** trên commit code `a4b29892d57a6bad53822ce2cfd63d145370167c`.
- Commit cập nhật sổ `1808f17391d90a0d6644595049d25e5d2159f6c3` cũng có Championship QA run `47523014820`: **SUCCESS** (Championship regression tests + release contract).
- Rà soát lại đúng `app.py` trên nhánh release sau các sửa đổi: các lần xuất hiện raw role còn lại trong hai endpoint weather-watch và self-update chỉ dùng để giới hạn quyền gọi tác vụ cho ADMIN/SUPER_ADMIN; không phải luồng cấp quyền GUIDE/PARTNER. Hai API data acquisition fetch và Google Search dùng `effective_role(current_user())`.
- Đã đối chiếu `partner_apply()`: allowlist 5 nhóm đối tác `TOUR_OPERATOR, TRANSPORT, HOTEL, RESTAURANT, SHOPPING` trùng với allowlist của `effective_role()`; hồ sơ gửi mới được đặt PENDING và role người dùng về USER.
- **Giới hạn kiểm thử phân quyền:** test `test_identity_authorization_hardening_2_4_1.py` là source-contract test; chưa có `tests/conftest.py` hoặc bộ test app/DB fixture ở các đường dẫn đã kiểm tra. Chưa được coi là integration test request/DB thật. Cần xây test harness phù hợp trước khi đánh dấu mốc 8–9 DONE.
- **Việc tiếp theo theo thứ tự:** (1) kiểm kê các bảng liên quan user_id, tombstone và thời hạn lưu để hoàn tất privacy/data-deletion; (2) xây integration test auth/role/session trên DB test cô lập; (3) tiếp tục các gap Championship về question rotation, launch_at và event khai mạc riêng; (4) sau đó quay lại bản đồ tương tác và hợp nhất dữ liệu/engine. Không dùng dữ liệu thật hoặc secrets Production trong test.
- Trạng thái: QA 2.1 và Championship regression **PASS trên các commit/run nêu trên**; phân quyền tích hợp, OAuth Production, privacy/data deletion, Championship event/rotation, bản đồ tương tác và các release gate còn lại **CHƯA ĐẠT/CHƯA XÁC MINH**. Không merge PR #55, không deploy Production.


### Kiểm kê vòng đời dữ liệu tài khoản và giảm lưu credential — 05/12/2026

- Đã đối chiếu schema `init_db()`, hàm `delete_account()`, các route tự xóa/quản trị xóa và hai trang `privacy.html` / `data_deletion.html`.
- **Bản đồ bảng có dữ liệu/liên kết người dùng theo schema hiện tại:**
  - Danh tính và xác minh: `users`, `user_identity_profiles`, `user_profile_metadata`, `social_accounts`.
  - Hồ sơ nghiệp vụ: `guide_applications`, `partner_applications` (bao gồm số thẻ/ảnh thẻ HDV, thông tin liên hệ tổ chức).
  - Nội dung và hoạt động: `journeys`, `journey_feedback`, `knowledge_posts`, `notifications`.
  - Quyền/tài nguyên: `api_keys` (owner_id), `warehouse_records` (created_by), `audit_logs` (actor_id), `account_events`, `account_tombstones`.
  - Dữ liệu xác thực kỹ thuật: `auth_attempts` lưu identity/IP; không có user_id trực tiếp.
- **GAP CONFIRMED:** `delete_account()` hiện chỉ xóa liên kết `social_accounts`, ẩn danh email/phone và khóa user live row. Nó chưa xóa/ẩn danh các hồ sơ HDV/đối tác, hành trình, phản hồi, bài kinh nghiệm, thông báo, API key, audit log và các bản ghi khác gắn user_id. Vì vậy thao tác hiện tại là vô hiệu hóa/ẩn danh một phần, không phải xóa toàn bộ dữ liệu liên quan.
- **Rủi ro bảo mật đã xác nhận:** trước sửa, `original_profile_json` trong tombstone lưu `dict(users)` nguyên trạng, gồm cả `password_hash`. Hash xác thực không cần thiết cho xử lý cấm tái đăng ký và không nên được giữ trong hồ sơ xóa tài khoản.
- Đã sửa hẹp `delete_account()`: tạo snapshot user cho tombstone sau khi loại bỏ `password_hash`. Không đổi quy tắc lưu các dữ liệu khác, không xóa dữ liệu lịch sử và không thay đổi Production. Commit code: `947138f589c347b8effd612f201e32c5d9cb9386`.
- Đã thêm kiểm thử SQLite cô lập `tests/test_account_deletion_tombstone_privacy.py`: xác nhận tombstone không giữ password_hash, dữ liệu hồ sơ xác minh cần thiết vẫn được serialize, user live row đã xóa password_hash và chuyển DELETED. Commit test: `8cad45884eeff6ea92d332caf53e45c6bf547326`.
- **CI CHƯA CÓ RUN** cho commit test tại thời điểm ghi sổ; chưa được coi test đã chạy/pass. Cần đợi workflow trên head mới và xem log. Nếu workflow không tự kích hoạt, kiểm tra trigger trước khi chủ động chạy, tránh tạo CI trùng.
- **Chưa tự quyết định xóa/ẩn danh dữ liệu lịch sử còn lại:** cần chốt retention matrix theo mục đích, căn cứ pháp lý, thời hạn và yêu cầu kiểm toán; sau đó thiết kế xóa/ẩn danh theo nhóm dữ liệu, thu hồi API keys, xóa file thẻ riêng tư, bảo toàn audit tối thiểu khi có căn cứ. Chính sách hiện chỉ mô tả khái quát thời hạn lưu, chưa nêu thời hạn cụ thể hoặc ánh xạ từng bảng.
- Trang `data_deletion.html` hiện hướng dẫn gửi email; chưa có workflow tiếp nhận/ticket, xác minh danh tính, trạng thái xử lý và bằng chứng hoàn tất. Đây vẫn là GAP.
- Trạng thái mốc privacy/data deletion: **INVENTORY DONE / CREDENTIAL RETENTION FIX COMMITTED / CI PENDING / RETENTION POLICY & END-TO-END DELETION NOT DONE**. Không tuyên bố tuân thủ đầy đủ hoặc xóa vật lý toàn bộ dữ liệu.


### Hồi quy CI cho tombstone và sửa lỗi do chính kiểm thử phát hiện — 05/12/2026

- Poll các run trên PR #55 cho commit `8cad458...`: Championship QA **PASS**, nhưng Data Regression **FAIL** ở test mới `test_deleted_account_tombstone_does_not_retain_password_hash`.
- Log xác định nguyên nhân chính xác: `NameError: name 'tomb' is not defined`. Lỗi phát sinh do khối chú thích và câu lệnh snapshot được ghi với ký tự xuống dòng literal trong lần cập nhật trước, khiến các câu lệnh tạo `tomb` không được thực thi như dự kiến. Đây là lỗi code thực, không phải lỗi môi trường hay fixture.
- Đã sửa lại khối này bằng các dòng Python thực, kiểm tra lại nội dung file trên đúng nhánh release: `user_snapshot=dict(u)`, loại `password_hash`, sau đó tạo `tomb`. Commit sửa: `f9622767a76f35a09525fd4856088d13757d03c2`.
- CI trên commit sửa đang chạy: Championship QA run `47524000001` **PASS**; PR Championship QA `47524004089` **PASS**; Data Regression `47524004119` **IN PROGRESS**; 2.1 Self QA `47524004092` **IN PROGRESS** tại thời điểm cập nhật. Chưa kết luận test tombstone PASS cho tới khi Data Regression hoàn tất.
- Bài học kiểm soát: không coi một commit sửa bảo mật là hoàn tất chỉ vì diff nhìn hợp lý; phải đọc log hồi quy và xác nhận đường chạy thực tế. Không merge hoặc deploy Production.


### Kiểm thử DB thật cho phân quyền và kết quả hồi quy mới — 05/12/2026

- Data Regression run `47524004119` trên commit sửa tombstone: **SUCCESS**. Log xác nhận `Ran 130 tests ... OK`, trong đó test tombstone mới **PASS**. Lỗi `NameError` đã được sửa ở commit `f9622767a76f35a09525fd4856088d13757d03c2`.
- Championship QA run `47524000001` và PR run `47524004089`: **SUCCESS**.
- 2.1 Self QA run `47524004092`: các bước release contract, compile, smoke, 100 itinerary và weather/risk/route/Plan B đã PASS; stress matrix/answer contract/summary còn chạy tại thời điểm ghi.
- Đã bổ sung `tests/test_identity_authorization_db_integration.py` dùng SQLite file cô lập và gọi trực tiếp `effective_role()` qua kết nối DB thật. Ma trận gồm GUIDE VERIFIED/PENDING/REJECTED/SUSPENDED, PARTNER các loại HOTEL/TRANSPORT, account_type sai, thiếu identity, DB lỗi (fail-closed), và ADMIN/SUPER_ADMIN. Commit test: `eb049ce8d70c9f37c575de941db05c424e3a4ffb`.
- **CI của test phân quyền mới chưa được xác nhận** tại thời điểm ghi sổ. Chỉ đánh dấu PASS sau khi log của workflow chạy trên commit chứa test mới xác nhận số test và kết quả.
- Mốc 8–9 vẫn chưa DONE: kiểm thử hiện tập trung vào resolver phân quyền với DB; chưa thay thế kiểm thử đầy đủ request/session, route protection, session_version invalidation và xác minh OAuth provider trên cấu hình thực tế.


### Kết quả DB integration test phân quyền — 05/12/2026

- Data Regression run `47524120881` trên PR head `6b6e7aa99b6a2b33ff44055470a1e35e74d8c518`: **SUCCESS**.
- Log xác nhận `Ran 137 tests ... OK`; 7 kiểm thử mới trong `test_identity_authorization_db_integration.py` đều PASS, gồm GUIDE VERIFIED, PENDING/REJECTED/SUSPENDED, PARTNER HOTEL/TRANSPORT, role/account_type mismatch, thiếu identity, lỗi DB fail-closed và ADMIN/SUPER_ADMIN.
- Tombstone test cũng PASS trong cùng run. Như vậy credential-retention fix và bộ kiểm thử DB cho resolver phân quyền đã có bằng chứng CI trên PR head.
- Giới hạn còn lại: đây chưa phải end-to-end HTTP/session test. Chưa chứng minh các route protected trả 401/403 đúng theo mọi trạng thái, session_version cũ bị vô hiệu sau đổi role/trạng thái, hoặc OAuth Google/Facebook/Zalo hoạt động với credentials/callback Production.
- Championship QA run `47524120873`: **SUCCESS** trên PR head. 2.1 Self QA run `47524120913` vẫn **IN PROGRESS** tại thời điểm ghi; các bước cuối stress matrix, answer contract và summary chưa có kết luận.
- Cập nhật trạng thái mốc 9: **DB ROLE RESOLUTION TESTED / ROUTE-SESSION INTEGRATION PENDING**. Mốc privacy: **credential verifier excluded + CI PASS / full retention mapping and deletion workflow pending**.


### Championship — sửa vòng đời câu hỏi theo tuần — 05/12/2026

- Rà soát trực tiếp `championship.py` xác nhận lỗi: bộ chọn câu hỏi loại mọi câu đã từng xuất hiện trong `championship_question_usage`, không phân biệt tuần. Với ngân hàng chỉ có 200 câu theo cơ cấu 60/60/50/30, sau một kỳ sử dụng pool có thể cạn và các tuần sau bị chặn dù ngân hàng vẫn đủ 200 câu VERIFIED.
- Đã thay đổi logic chọn câu: chỉ loại câu đã được sử dụng trong **tuần hiện tại**; câu từ tuần trước được phép quay lại. Khi ghi ledger, dùng `ON CONFLICT(question_id) DO UPDATE` để cập nhật tuần sử dụng thay vì insert trùng khóa chính.
- Đã thêm test xác nhận câu dùng tuần trước được phép quay lại tuần mới và bị loại sau khi đã đánh dấu trong tuần hiện tại.
- Commit logic: `431f406aea5a5cffb26f91c3b019bd1050d51c3a`; commit test: `9c6793af2d2371f6accb94260b0b65d0c3f58b99`.
- CI trên head `9c6793a...`: Championship QA run `47524245836`, Data Regression run `47524245831`, 2.1 Self QA run `47524245786` đều **IN PROGRESS** tại thời điểm ghi. Chưa được đánh dấu PASS.
- Phạm vi sửa chỉ xử lý vòng đời sử dụng câu hỏi. Vẫn cần kiểm tra dữ liệu thực tế có đủ 200 câu VERIFIED theo từng nhóm, chống tranh chấp chọn câu khi nhiều người bắt đầu thi đồng thời, quy tắc tie-break, public leaderboard/consent, lịch sử tuần/tháng/quý và cấu hình mốc `launch_at`. Lịch khai mạc riêng ngày 08/12/2026 (Thứ Ba) chưa được xác nhận đã triển khai; lịch Chủ nhật 20:00–21:00 vẫn là lịch định kỳ độc lập.


### Kết quả CI cho vòng luân phiên câu hỏi Championship — 05/12/2026

- Championship QA run `47524245836`: **SUCCESS**; log xác nhận `Ran 11 tests ... OK`, test vòng luân phiên câu hỏi tuần mới PASS.
- Data Regression run `47524245831`: **SUCCESS** trên cùng PR head.
- 2.1 Self QA run `47524245786`: vẫn **IN PROGRESS** tại lần poll; stress matrix, answer contract và summary chưa hoàn tất.
- Vòng luân phiên được xác minh ở mức hàm truy vấn/ledger SQLite và workflow regression. Chưa xác nhận hành vi tải đồng thời nhiều tài khoản trong môi trường PostgreSQL/Production; không suy diễn từ test đơn luồng.


### Bổ sung yêu cầu: chuyển tri thức AI đã thu thập thành câu hỏi Championship — 05/12/2026

- Yêu cầu bổ sung của người dùng: tận dụng dữ liệu/tri thức mà các luồng AI của HDVIA khai thác, thu thập để hình thành câu hỏi cho ngân hàng HDVIA Championship; không để dữ liệu thu thập chỉ phục vụ trả lời hành trình rồi bị bỏ phí ở khâu đánh giá kiến thức.
- Đối chiếu mã nguồn nhánh release: `data_acquisition.py` hiện lấy nội dung nguồn web và đưa qua `LearningPipeline.ingest()` dưới trạng thái **CANDIDATE**; `LearningPipeline` có các bước validate/review và không tự publish. `self_qa_loop.py` tạo câu hỏi để tự kiểm tra hội thoại nhưng header/module contract nêu rõ không tự nâng câu trả lời tự sinh thành tri thức đã xác minh.
- Đối chiếu `championship.py`: ngân hàng câu hỏi chính thức lưu riêng trong `championship_questions`; route import hiện nhận JSON do admin cung cấp và chỉ đánh dấu verified khi payload có `verified: true`. Chưa thấy luồng tự động nối dữ liệu thu thập/tri thức đã duyệt sang quy trình đề xuất câu hỏi. Vì vậy đây là **GAP THỰC TẾ**, không phải tính năng đã có.
- Hướng triển khai đề xuất: (1) chỉ lấy bản ghi tri thức đã PUBLISHED/ACTIVE và có lineage/provenance; (2) sinh câu hỏi ở kho **QUESTION_CANDIDATE** tách biệt, giữ source record ID, URL, thời điểm thu thập, phiên bản và trích đoạn căn cứ; (3) phân loại theo 4 nhóm FOUNDATION/SPECIALIST/SCENARIO/EXPERT; (4) kiểm tra đáp án duy nhất, giải thích, nguồn hỗ trợ, dữ liệu thời sự hết hạn, câu trùng/ngữ nghĩa gần trùng và độ khó; (5) kiểm tra lại bằng nguồn độc lập với các dữ kiện quan trọng; (6) người có quyền duyệt mới chuyển sang `championship_questions` với verified=1. Không cho AI tự đặt verified=true hoặc tự xuất bản.
- Phạm vi đầu vào ưu tiên: địa lý/hành chính; lịch sử-di sản; văn hóa-con người; ẩm thực-lễ hội; tuyến điểm và nghiệp vụ thuyết minh; an toàn/rủi ro và xử lý tình huống. Dữ liệu thời tiết, giá, giờ mở cửa, sự kiện ngắn hạn phải có hạn sử dụng và không đưa vào đề thi kiến thức ổn định nếu đã hết hiệu lực.
- Cần bổ sung kiểm thử: lineage bị thiếu/không còn hiệu lực thì không sinh câu; câu hỏi không có căn cứ hoặc có nhiều đáp án hợp lý thì bị từ chối; trùng lặp giữa ngân hàng và candidate; phát hiện nguồn mâu thuẫn; phân bổ đúng 60/60/50/30; audit người duyệt; rollback câu hỏi khi nguồn bị đính chính.
- Trạng thái: **REQUIREMENT ACCEPTED / CODE NOT IMPLEMENTED / NOT RELEASE-READY**. Đây là hạng mục mới cần triển khai theo nguyên tắc tiết kiệm chi phí: tận dụng pipeline và kho tri thức hiện có, không mua thêm dịch vụ AI riêng nếu mô hình hiện tại đáp ứng được.


### Chốt quy trình duyệt ngân hàng câu hỏi do AI đề xuất — 05/12/2026

- Người dùng xác nhận sẽ trực tiếp duyệt ngân hàng câu hỏi trước khi câu được đưa vào cuộc thi chính thức.
- Quy trình bắt buộc: AI khai thác tri thức đã PUBLISHED/ACTIVE và có lineage → sinh QUESTION_CANDIDATE kèm nguồn/bản ghi căn cứ → tự kiểm tra chất lượng, đáp án, trùng lặp, độ khó và tính thời sự → hiển thị hàng đợi duyệt cho quản trị viên/người được ủy quyền → người duyệt chọn Duyệt / Yêu cầu sửa / Loại bỏ. Chỉ thao tác Duyệt của người có quyền mới tạo/đưa câu vào ngân hàng chính thức và đặt verified=1.
- Giao diện duyệt cần xem được câu hỏi, 4 lựa chọn, đáp án dự kiến, giải thích, nhóm/độ khó, nguồn gốc, trích đoạn căn cứ, thời điểm dữ liệu, kết quả kiểm tra và cảnh báo mâu thuẫn. Hỗ trợ duyệt từng câu hoặc duyệt theo lô có xem trước; không cho phép duyệt hàng loạt nếu còn cảnh báo nghiêm trọng.
- Bắt buộc lưu audit: candidate ID, phiên bản nội dung, người duyệt, thời điểm, quyết định, lý do sửa/loại, câu hỏi chính thức ID; hỗ trợ thu hồi/ngừng sử dụng khi nguồn bị đính chính. AI không có quyền tự phê duyệt, không được tự đặt verified=true.
- Trạng thái: USER APPROVAL WORKFLOW CONFIRMED / CODE NOT IMPLEMENTED. Cần triển khai cùng hạng mục Knowledge-to-Question Pipeline, không tạo một dịch vụ trả phí riêng.

### Ước lượng tiến độ theo sổ công việc tại thời điểm 05/12/2026

- Ước lượng tổng thể theo phạm vi 14 mốc bàn giao và các checklist A–G: khoảng 25% hoàn thành có bằng chứng. Đây là ước lượng quản trị dựa trên các phần đã được kiểm tra/sửa và có commit/CI; không phải tỷ lệ tính tự động theo số dòng checklist.
- Các phần có bằng chứng đáng kể: một số regression/2.1 smoke; sửa kiểm soát effective_role cho các endpoint data acquisition; kiểm thử DB resolver phân quyền; loại password_hash khỏi tombstone; sửa vòng quay câu hỏi theo tuần; bổ sung sổ tay và các yêu cầu mới. CI Data Regression 137 test và Championship 11 test đã PASS trên các run được ghi ở trên.
- Các phần còn thiếu lớn: kiến trúc/schema/engine chưa có migration dry-run + backup + rollback; độ phủ dữ liệu 3.321 xã/phường/POI và ánh xạ địa giới chưa nghiệm thu; bản đồ tương tác chưa được xác minh/hoàn thiện; PC/mobile browser QA chưa có bằng chứng; OAuth Production, reset password và route/session integration còn thiếu; privacy retention/xóa dữ liệu đầu-cuối còn thiếu; Championship chưa chứng minh đủ 200 câu VERIFIED, lịch khai mạc riêng, leaderboard/consent/lịch sử và luồng duyệt câu hỏi AI; backup/restore, monitoring, pilot thực địa và release gates chưa đạt.
- Mức sẵn sàng phát hành Production: CHƯA ĐẠT. Không đồng nhất 25% tiến độ với 25% chất lượng hay khả năng phát hành; các hạng mục chặn phát hành có trọng số/rủi ro cao vẫn còn.
- Workflow 2.1 Self QA run 47524245786 tại lần poll mới nhất vẫn IN_PROGRESS: release contract, compile, smoke, 100 itinerary, weather/risk/route/Plan B đã PASS; stress matrix, answer contract và summary chưa hoàn tất. Không ghi QA 2.1 tổng thể là PASS cho tới khi job kết thúc SUCCESS.


### Championship — sửa lỗi cạn ngân hàng câu hỏi giữa nhiều người dự thi — 05/12/2026

- Rà soát lại toàn bộ luồng `start_attempt()` và `_available_questions()` phát hiện lỗi nghiêm trọng hơn lỗi luân phiên tuần: hàm chọn câu loại mọi câu đã được ghi vào `championship_question_usage` trong tuần hiện tại. Sau khi người đầu tiên bắt đầu thi, các câu được đánh dấu đã dùng trên phạm vi toàn tuần, không phải phạm vi một bài thi.
- Hệ quả: nếu ngân hàng có đúng 200 câu theo cơ cấu 60/60/50/30, người đầu tiên có thể tiêu thụ toàn bộ pool; người dự thi tiếp theo trong cùng tuần không còn đủ 200 câu. Đây là lỗi chặn nhiều người tham gia, dù một người thi vẫn có thể chạy.
- Đã sửa root cause: `_available_questions()` trả về toàn bộ câu hỏi active + verified theo độ khó; mỗi attempt tự lấy mẫu ID duy nhất từ pool. Không ghi/reserve question ID toàn cục khi bắt đầu bài thi. Bảng `championship_question_usage` được giữ nguyên để tương thích dữ liệu cũ nhưng không còn quyết định khả năng lấy câu.
- Code commit: `b2c25b2bc3e22f61561bc356d70914b4b931380b`.
- Đã thay test cũ vốn xác nhận hành vi sai bằng test chứng minh: (1) câu vẫn khả dụng cho nhiều người trong cùng tuần dù có legacy usage row; (2) ngân hàng đúng 200 câu theo cơ cấu 60/60/50/30 vẫn đủ cho ba lượt chọn độc lập. Test commit: `782587a9d7cd812c46f81bc922770cfd1e4aeb23`.
- CI đã có bằng chứng thành công trên các commit kiểm thử và cập nhật sổ: `HDVIA Data Regression Tests` run `47525127335` (commit test `782587a...`) và run `47525153028` (commit sổ `93516c...`) đều SUCCESS; `HDVIA Championship QA` run `47525127366` và `47525153043` đều SUCCESS. Các job regression tương ứng hoàn tất với kết luận SUCCESS. Đây xác nhận bộ kiểm thử hiện có, không chứng minh dữ liệu Production đủ 200 câu hoặc concurrency trên PostgreSQL/Vercel.
- 2.1 Self QA run `47525153030` (run #506, trên commit cập nhật sổ `d1b8d77...`) đang IN_PROGRESS tại bước `Bounded Vietnam tourism question stress matrix`; release summary còn pending. Run trước `47524245786` đã hoàn tất SUCCESS với đủ 12 bước, bao gồm stress matrix, answer contract và release summary. Không chạy stress trùng lặp; chờ run #506 kết thúc.
- Trạng thái Championship: **ROOT CAUSE FIX COMMITTED / REGRESSION TEST ADDED / CI PENDING / LIVE QUESTION COUNT & CONCURRENCY NOT VERIFIED**. Không merge/deploy Production.

## 8. Mở rộng ngân hàng câu hỏi — yêu cầu bổ sung 10.000 câu

Quyết định của chủ dự án: mở rộng thêm **10.000 câu hỏi dự phòng** để tăng độ phủ kiến thức và giảm nguy cơ cạn ngân hàng câu hỏi. Đây là mục tiêu quy mô kho đề xuất, không phải 10.000 câu được mặc định đưa vào cuộc thi.

### Tên nhóm hiển thị bằng tiếng Việt

- `FOUNDATION` → **Kiến thức nền tảng** (60 câu).
- `SPECIALIST` → **Kiến thức chuyên sâu** (60 câu).
- `SCENARIO` → **Xử lý tình huống thực tế** (50 câu).
- `EXPERT` → **Nghiệp vụ chuyên gia** (30 câu).
- Giữ nguyên mã kỹ thuật trong cơ sở dữ liệu/API để tương thích; giao diện, trang duyệt và báo cáo dành cho người dùng phải hiển thị tiếng Việt.

### Phân lớp và điều kiện dữ liệu

- [ ] Tạo lô tối đa 10.000 `QUESTION_CANDIDATE` từ tri thức du lịch đã có trạng thái PUBLISHED/ACTIVE và có provenance; ưu tiên phủ rộng địa lý, lịch sử-văn hóa, di sản, địa danh, tuyến điểm, ẩm thực, lễ hội, quy tắc an toàn và nghiệp vụ HDV.
- [ ] Mỗi candidate phải lưu: câu hỏi, 4 lựa chọn, đáp án đề xuất, giải thích, chủ đề, độ khó, nguồn URL/định danh tri thức, trích đoạn căn cứ, thời điểm dữ liệu, phiên bản nguồn, mã lô và kết quả QA.
- [ ] Không bịa nguồn, không suy diễn chi tiết thiếu căn cứ; nếu nguồn mâu thuẫn/lỗi thời/không đủ chứng cứ thì gắn cờ để người duyệt xử lý.
- [ ] Khử trùng lặp theo nội dung và ý nghĩa; kiểm tra một đáp án đúng, tính rõ ràng, độ khó, thiên lệch, nội dung lỗi thời và mức độ phù hợp với từng nhóm.
- [ ] Duy trì cơ cấu chính thức 60 FOUNDATION / 60 SPECIALIST / 50 SCENARIO / 30 EXPERT cho mỗi lượt thi; 10.000 câu là nguồn dự phòng luân phiên, không làm thay đổi cấu trúc 200 câu/lượt.
- [ ] Tạo hàng đợi duyệt cho ADMIN/nhân sự được ủy quyền: xem căn cứ và cảnh báo, duyệt/sửa/từ chối; hỗ trợ duyệt từng câu và duyệt theo lô có kiểm tra, không cho duyệt hàng loạt khi còn cảnh báo nghiêm trọng.
- [ ] Chỉ người có quyền mới được chuyển candidate thành câu chính thức VERIFIED/ACTIVE. AI không có quyền tự duyệt hoặc tự đặt cờ VERIFIED.
- [ ] Ghi audit: candidate ID, phiên bản, người duyệt, thời gian, quyết định, lý do và ID câu chính thức; hỗ trợ thu hồi câu khi nguồn thay đổi.
- [ ] Nạp theo từng lô nhỏ có giới hạn chi phí/tốc độ; báo cáo số tạo, số trùng, số lỗi QA, số chờ duyệt, số được duyệt và số bị từ chối. Không chạy một lần tốn phí hoặc ghi ồ ạt vào Production.
- [ ] Chỉ công bố số lượng câu đã duyệt; không báo “đã có 10.000 câu đạt chuẩn” khi mới chỉ sinh candidate.

**Trạng thái:** QUY MÔ 10.000 CANDIDATE ĐÃ ĐƯỢC CHỦ DỰ ÁN YÊU CẦU; PIPELINE TẠO/DUYỆT CHƯA ĐƯỢC TRIỂN KHAI HOẶC KIỂM CHỨNG. Không thay đổi Production. Trước khi tạo dữ liệu cần hoàn thiện pipeline có provenance, deduplication, QA, human approval, batch/retry và cost guardrails.

## 9. Quy chuẩn ưu tiên Việt hóa toàn bộ HDVIA

Yêu cầu của chủ dự án: **ưu tiên tiếng Việt trong mọi thông tin hiển thị cho người dùng**.

- [ ] Việt hóa tên chức năng, mô-đun, nhóm câu hỏi, trạng thái, nút bấm, thông báo, hướng dẫn, biểu mẫu, trang quản trị, báo cáo, cảnh báo và nội dung trợ giúp.
- [ ] Dùng từ tiếng Việt dễ hiểu, nhất quán; tránh để nguyên thuật ngữ tiếng Anh nếu có cách diễn đạt tiếng Việt rõ ràng.
- [ ] Với mã kỹ thuật, tên biến, khóa dữ liệu, API, tên bảng và giá trị giao tiếp nội bộ: giữ nguyên khi cần bảo đảm tương thích; không dịch làm hỏng hợp đồng kỹ thuật.
- [ ] Nếu thuật ngữ chuyên ngành bắt buộc cần giữ, ưu tiên giải thích bằng tiếng Việt ở lần xuất hiện đầu tiên và trong phần trợ giúp.
- [ ] Tiếng Việt là ngôn ngữ mặc định trên PC, điện thoại, trang công khai và trang quản trị; rà soát cả thông báo lỗi và trạng thái đang tải/rỗng.
- [ ] Kiểm tra dấu tiếng Việt, cách viết, thuật ngữ thống nhất và độ dễ hiểu; không để sót nhãn tiếng Anh trong luồng người dùng.
- [ ] Không tự ý thay đổi cấu trúc/chức năng hoặc mã kỹ thuật chỉ để Việt hóa; thực hiện theo từng nhóm giao diện và chạy kiểm thử hồi quy.

**Trạng thái:** ĐÃ GHI NHẬN QUY ƯỚC SẢN PHẨM; CHƯA KIỂM TOÁN/VIỆT HÓA TOÀN BỘ GIAO DIỆN.

### Rà soát luồng duyệt câu hỏi hiện tại — phát hiện cần xử lý

- Đã đọc toàn bộ các route chính trong `championship.py`, gồm bắt đầu thi, lấy đề, lưu đáp án, nộp bài, trang quản trị và nhập câu hỏi.
- Trang quản trị hiện đếm câu VERIFIED/ACTIVE; route nhập câu nhận JSON có trường `verified=true`, chỉ cho ADMIN/SUPER_ADMIN và có CSRF. Tuy vậy, đây là **cổng nhập câu do quản trị viên kiểm soát**, chưa phải hàng đợi candidate có các bước Duyệt / Yêu cầu sửa / Loại bỏ, xem căn cứ và nhật ký quyết định như yêu cầu 10.000 câu.
- Chưa thấy cơ chế riêng lưu candidate, phiên bản nguồn, trích đoạn căn cứ, kết quả tự kiểm tra, người duyệt và lịch sử quyết định trong module Championship. Không được coi route nhập hiện tại là đã đáp ứng quy trình duyệt AI.
- Rủi ro cần khép lại: trường `verified` từ JSON là dữ liệu do người gửi cung cấp. Dù route đang giới hạn ADMIN, trạng thái xác minh vẫn cần được quyết định rõ ràng ở thao tác duyệt phía máy chủ, không được kế thừa mù quáng từ payload.
- Việc tiếp theo: thiết kế bảng candidate riêng và route duyệt có phân quyền/CSRF/audit; khi duyệt, máy chủ tự chuyển candidate hợp lệ thành câu chính thức. Route nhập cũ cần được giữ tương thích có kiểm soát hoặc chuyển thành công cụ nhập vào hàng đợi, không tự bật VERIFIED chỉ từ JSON.
- Trạng thái ban đầu: GAP CONFIRMED. Đã triển khai bước đầu trên nhánh release: bảng candidate riêng, bảng nhật ký duyệt, nhập câu vào trạng thái chờ duyệt, trang quản trị hiển thị hàng đợi và ba quyết định Duyệt / Yêu cầu chỉnh sửa / Loại bỏ. Trường `verified=true` do người gửi truyền lên bị bỏ qua; chỉ thao tác Duyệt của ADMIN/SUPER_ADMIN mới tạo bản ghi chính thức `verified=1`. Yêu cầu lý do khi chỉnh sửa/từ chối. Chưa có cơ chế sửa nội dung candidate ngay trên trang, chưa có công cụ duyệt theo lô, và chưa có kiểm chứng PostgreSQL/Production. Regression mới đang chạy; không đánh dấu DONE.

### Bằng chứng CI mới — 05/12/2026

- `HDVIA Data Regression Tests`: run `47525127335` và `47525153028` — SUCCESS.
- `HDVIA Championship QA`: run `47525127366` và `47525153043` — SUCCESS.
- `HDVIA 2.1 Self QA`: run `47525153030` (run #506) — IN_PROGRESS tại bước kiểm thử ma trận câu hỏi du lịch; chưa có kết luận tổng thể.
- Các kết quả này không thay thế kiểm thử browser PC/mobile, dữ liệu Production, PostgreSQL concurrency, backup/restore hay pilot thực địa.

### Triển khai bước đầu hàng đợi duyệt câu hỏi — 05/12/2026

- `championship.py` commit `8369dda1eb4274f1b76bfe68b455376adc2695c6`: thêm bảng `championship_question_candidates` và `championship_question_review_audit`; luồng nhập không còn ghi thẳng câu vào ngân hàng chính thức.
- `championship.py` commit `9256febee3fa13d5be60b757962c802c06500ce4`: trang quản trị tải candidate cùng lựa chọn đã giải mã; yêu cầu lý do khi đề nghị sửa hoặc loại bỏ.
- `templates/championship.html` commit `0e1ce7687336aa40bc2ffe68b455376adc2695c6`, sửa render commit `f68ac83d102c95c4297162d204d66b21759cd868`: Việt hóa nhóm câu hỏi và thêm giao diện xem căn cứ, duyệt/sửa/từ chối.
- `tests/test_championship_rules.py` commit `89037c3d0fb24b571b2d9b0fc0aa17d0dfa455e0`: thêm kiểm thử nhập không tự VERIFIED dù payload gửi `verified=true`, chỉ duyệt thủ công mới tạo câu chính thức và ghi audit, yêu cầu lý do khi sửa/từ chối.
- CI `HDVIA Championship QA` run `47525981916` đang chạy tại bước cài dependencies khi kiểm tra; chưa có kết quả test. Cần poll đến khi hoàn tất và sửa mọi lỗi trước khi coi là đạt.
- Đã bổ sung chỉnh sửa candidate ngay trên hàng chờ; mỗi lần sửa lưu snapshot phiên bản trước, người sửa, lý do và nhật ký EDIT, sau đó tăng version và đưa candidate về PENDING để duyệt lại. Đã bổ sung chặn duyệt khi QA có `blocking=true`, trạng thái FAIL/BLOCKED/REJECT hoặc danh sách `critical_warnings` không rỗng. Cần tiếp tục hoàn thiện duyệt theo lô; kiểm tra phân tích cảnh báo theo cấu trúc QA chuẩn; kiểm thử browser PC/mobile và xác minh PostgreSQL/Vercel.

### Cập nhật kết quả kiểm thử hàng đợi duyệt — 05/12/2026

- Run `47525981916` / `HDVIA Championship QA` — **SUCCESS**.
- Các bước đã hoàn tất: cài dependencies, chạy toàn bộ `tests/test_championship_rules.py`, chạy release contract.
- Các test mới về candidate không tự VERIFIED, duyệt thủ công mới đưa câu vào ngân hàng chính thức, audit quyết định và yêu cầu lý do khi chỉnh sửa/từ chối đều nằm trong bộ test đã chạy thành công.
- Chưa kiểm chứng giao diện trình duyệt thực tế, PostgreSQL production adapter, phân quyền trên môi trường triển khai, tải/concurrency và quy trình chỉnh sửa candidate có versioning.
- 2.1 Self QA run `47525153030` vẫn IN_PROGRESS ở stress matrix tại lần kiểm tra này; không kết luận toàn bộ HDVIA 2.1 đã PASS.

### Hoàn thiện thêm hàng đợi duyệt — chỉnh sửa có phiên bản và chặn cảnh báo — 05/12/2026

- `championship.py` commit `ca7731d5de09902a3ec459843a8a39905d3520a0`: thêm bảng lưu lịch sử phiên bản candidate và logic chặn duyệt khi QA báo cảnh báo nghiêm trọng.
- `championship.py` commit `d1024ee6ea3362026a55c36c935dfd0a2c74ee5d`: bổ sung migration cộng thêm cột version cho bảng candidate đã tồn tại; adapter persistent DB chuyển `PRAGMA table_info` sang `information_schema.columns` cho PostgreSQL.
- `templates/championship.html` commit `dcac21ede63de856b84a130bbf31e5e931b75d90`: thêm biểu mẫu chỉnh sửa bằng tiếng Việt, hiển thị phiên bản và cảnh báo.
- `tests/test_championship_rules.py` commit `1fccfc37505e95228b9967fdad5e5262868a66f0`: thêm test lưu snapshot phiên bản cũ/audit chỉnh sửa và test chặn phê duyệt khi có cảnh báo nghiêm trọng.
- CI `HDVIA Championship QA` run `47526226899` / run #146 đã được tạo và đang QUEUED tại lần kiểm tra; chưa có kết quả.
- Lưu ý kỹ thuật: migration là bổ sung cột/bảng, không xóa hay ghi đè dữ liệu cũ. Cần xác nhận qua CI cả SQLite lẫn PostgreSQL adapter trước khi coi migration sẵn sàng triển khai.
- Duyệt theo lô vẫn chưa triển khai; không cho duyệt hàng loạt cho tới khi quy tắc cảnh báo và kiểm tra từng candidate được ổn định.

### Phát hiện và khóa lỗi QA cũ sau khi chỉnh sửa candidate — 05/12/2026

- Rà soát lại luồng chỉnh sửa phát hiện: candidate có kết quả QA PASS trước đó vẫn giữ nguyên `qa_json` sau khi người quản trị sửa nội dung. Khi đó có nguy cơ dùng kết quả QA cũ để duyệt nội dung mới.
- Đã sửa `championship.py` commit `f4c7fd5fc35ff008d8014549e2467c7f83c1df67`: mỗi lần sửa candidate sẽ đặt QA về `PENDING_RECHECK`, bật `blocking=true` và ghi cảnh báo bắt buộc kiểm tra lại. Máy chủ từ chối duyệt cho đến khi có kết quả QA mới hợp lệ.
- Đã thêm kiểm thử `test_candidate_edit_invalidates_previous_qa_and_blocks_approval` trong commit `e72848cd7c6d4aef2ae1b13e41785aea0ff240fd`.
- CI cho commit test mới chưa xuất hiện trong lần truy vấn ngay sau commit; cần kiểm tra lại. Không đánh dấu PASS cho thay đổi này cho đến khi run hoàn tất.
- Đây là khóa an toàn có chủ ý: hiện chưa có nút/chức năng chạy lại QA candidate, nên câu sau khi sửa sẽ ở trạng thái chờ kiểm tra lại và không thể duyệt cho đến khi pipeline QA được triển khai.

### Xác nhận kiểm thử khóa QA cũ và ma trận Self QA 2.1 — 05/12/2026

- Championship QA run `47526386196` — **SUCCESS**. Đã chạy đủ bước cài dependencies, regression tests và release contract. Test mới xác nhận candidate sau chỉnh sửa không thể được duyệt bằng kết quả QA cũ.
- HDVIA 2.1 Self QA run `47525153030` — **SUCCESS**; job QA hoàn tất. Kết quả này xác nhận workflow QA 2.1 thành công, nhưng không thay thế kiểm thử browser, PostgreSQL production, pilot thực địa hoặc kiểm tra toàn bộ release gates.
- PR #55 vẫn Draft, chưa merge; nhánh Production không thay đổi.
- Việc cần làm tiếp theo theo đúng thứ tự: cung cấp thao tác chạy lại QA có lưu phiên bản và audit; chuẩn hóa hợp đồng QA (phân biệt kiểm tra cấu trúc tự động với xác minh nội dung/căn cứ); sau đó mới mở rộng duyệt theo lô. Không được cho phép QA cấu trúc tự động tự thay thế thẩm định nội dung của người duyệt.

### Bổ sung thao tác kiểm tra lại candidate theo phiên bản — 05/12/2026

- `championship.py` commit `e61c2165fed0e7201deb7936b6d99a729fdca03b`: thêm route QA recheck cho ADMIN/SUPER_ADMIN, có CSRF; kiểm tra trường bắt buộc, 4 lựa chọn không trùng, đáp án hợp lệ, giải thích, HTTPS và dấu vết nguồn (trích đoạn hoặc mã tri thức).
- Kết quả QA lưu schema version, phạm vi `STRUCTURAL_ONLY`, phiên bản candidate, người chạy, thời điểm và cảnh báo. Kết quả này chỉ xác nhận cấu trúc/truy xuất nguồn, **không xác minh tính đúng sai thực tế**; người duyệt vẫn phải đối chiếu nguồn.
- Cổng APPROVE nay yêu cầu QA schema hợp lệ, trạng thái PASS, blocking=false, candidate_version khớp phiên bản hiện tại, có người chạy/thời điểm và không có critical warnings. QA cũ không thể dùng cho phiên bản mới.
- `templates/championship.html` commit `01622cabf339c52f68aabbcfd6b851d78c58de76`: thêm nút chạy kiểm tra cấu trúc lại và hiển thị phạm vi/phiên bản QA.
- `tests/test_championship_rules.py` commits `906d6b3cf51db58e1df6f557759cdf1aeb449480` và `4c3c5f9ad75a4a405630f4d8a0711a7aaeb5b443`: cập nhật luồng duyệt cần QA recheck; thêm test thiếu dấu vết nguồn phải FAIL và không thể duyệt.
- Tại thời điểm ghi sổ, chưa thấy workflow run gắn với commit test mới; chờ CI. Chưa coi thay đổi đạt cho đến khi test và release contract PASS.
- Phạm vi còn thiếu: xác minh sự thật nội dung bằng đối chiếu nguồn độc lập, tự động QA lại bằng mô hình AI, và browser QA. Không gắn nhãn QA cấu trúc là “đã xác minh nội dung”.

### Chặn QA giả mạo từ payload nhập câu hỏi — 05/12/2026

- Rà soát sâu hơn phát hiện route nhập candidate vẫn nhận trường `qa` do payload gửi lên và lưu trực tiếp. Dù chỉ ADMIN được gọi route, dữ liệu QA phía client không phải bằng chứng do máy chủ tạo; có thể tạo đường vòng để candidate mới mang trạng thái PASS giả.
- `championship.py` commit `e24bae1cdf88a199f8b11f5b52a254393c2625c1`: bỏ qua hoàn toàn QA trong payload; mọi candidate nhập mới luôn ở `PENDING_RECHECK`, blocking=true, phải chạy route QA trên máy chủ. Đồng thời kiểm tra URL nguồn HTTPS có hostname hợp lệ, không chấp nhận chuỗi giả dạng `https://`.
- `tests/test_championship_rules.py` commit `297ec06085056c1c829b908a0ea92bb006b660c5`: thêm test payload tự khai PASS nhưng vẫn bị khóa, và test URL nguồn sai định dạng bị loại.
- CI cho test mới chưa được xác nhận tại thời điểm ghi sổ; cần chờ run. Không đánh dấu hoàn tất cho tới khi CI PASS.


### Triển khai 5 đợt — cập nhật phiên làm việc tiếp theo

- **CI Championship #173:** PASS trên commit `e8a0f484fe3cbbee80e47984dd59ec6960801020`; bước kiểm thử hồi quy và release contract đều thành công. Bài test audit đã được chỉnh để truy vấn đúng sự kiện `APPROVE`, không nhầm sự kiện `QA_RECHECK`.
- **Đợt 1 — kiểm kê dữ liệu bước đầu (chưa hoàn tất):**
  - `warehouse.py` còn mô hình legacy 5 collection: destinations, knowledge, guide_scripts, experiences, media.
  - `data_core.py` khai báo 8 miền và `DataCoreBridge` đọc các record trạng thái ACTIVE/PUBLISHED trong `warehouse_records`; bridge hiện nối điểm đến bằng tên/slug/alias, chưa có ánh xạ chắc chắn theo mã hành chính cũ/mới.
  - Seed v2 được đếm trực tiếp: administrative 34, destinations 3, knowledge 3, experiences 2, weather_risk 2, journeys 1, market 2, lineage 47. Các dòng seed đều có ID theo trường ID_FIELDS; 47 lineage tương ứng tổng 47 bản ghi thuộc 7 miền còn lại. Đây chỉ là số lượng seed, không chứng minh độ phủ hay độ chính xác dữ liệu.
  - Seed legacy có destinations 3, knowledge 3, guide_scripts 3, experiences 3, media 0. Chưa có bằng chứng đối chiếu/di trú legacy sang 8 miền; không được gộp hoặc xóa seed cũ.
  - Phát hiện lỗi metadata schema: `schema_v2.json` khai báo nhầm `knowledg_id` trong danh sách fields của knowledge, trong khi ID chuẩn và required là `knowledge_id`. Đã sửa đúng metadata field thành `knowledge_id` tại commit `a2b6d9ba2908793df9a012f6daa13b6419298521`. Cần kiểm tra CI Data Regression và các consumer đọc metadata sau thay đổi.
  - Mốc coverage 3.321 xã/phường/đặc khu, lịch sử địa giới, provenance, duplicate/conflict và đối chiếu legacy/v2 vẫn **NOT VERIFIED**.
- **Trạng thái 5 đợt:** Đợt 1 đang kiểm kê và sửa lỗi metadata có phạm vi rõ; Đợt 2–5 chưa nghiệm thu. Chưa migration, chưa merge PR #55, chưa thay đổi Production.
- **Bước kế tiếp:** xác minh CI trên commit schema mới; kiểm tra nơi dùng schema fields/ID và hợp đồng đọc/ghi `warehouse_records`; lập báo cáo duplicate/missing refs và phương án dry-run/backup/rollback trước bất kỳ migration nào.


### Đợt 1 — xử lý lỗi định danh hành chính và khôi phục cổng Data Regression

- Rà soát `data_core.py` xác nhận lỗi gốc: `validate("administrative", ...)` tự sinh `admin_id` theo `slug` (ví dụ `adm:ha-noi`), trong khi bản ghi con sinh `admin_id` theo `province_code` (ví dụ `adm:01`). Hai phía không thể liên kết dù cùng một tỉnh.
- Đã sửa `data_core.py` để bản ghi hành chính ưu tiên mã hành chính `code` khi tự sinh ID; giữ slug làm phương án dự phòng. Commit `52f43bf5d14ba82558d9369bd81216d22d13adb1`.
- Đã thêm `tests/test_administrative_identity_contract.py` kiểm tra ID cha và `admin_id` của bản ghi điểm đến phải khớp. Commit `67beb5971610c3e8da764c9d17b9f40ff4abccd8`.
- Phát hiện workflow Data Regression trước đó không theo dõi thay đổi `app.py`, `warehouse.py`, `data_core.py`, `data_core_bridge.py` và `data/warehouse/**`; đồng thời push trigger không bao gồm nhánh release đang tích hợp. Đã bổ sung các đường dẫn và nhánh release vào workflow để thay đổi kho dữ liệu có thể kích hoạt regression. Commits `71edca89515fd7cb872f520156171522c37ebe43` và `4ae47bf9f05df3b596e5f37e13e30d81b7cc4224`.
- Xác minh sau cập nhật: PR #55 vẫn Draft, chưa merge; Vercel Preview được tạo tự động nhưng không được xem là bằng chứng QA; Championship QA run #183 PASS nhưng không bao gồm Data Regression.
- Data Regression run `47528006459` / run #215 trên commit `4ae47bf9f05df3b596e5f37e13e30d81b7cc4224` — **SUCCESS**. Đã xác nhận cả bước `Run focused regression tests` và `Run actual warehouse self-audit` đều PASS; test định danh hành chính mới nằm trong bộ `tests/test_*.py` được chạy.
- **Kết luận:** lỗi tự sinh ID hành chính không khớp `province_code` đã được sửa và CI Data Regression + warehouse self-audit PASS. Đây chỉ là một lỗi trong Đợt 1, chưa đủ điều kiện nghiệm thu toàn bộ Đợt 1. Không migration, không thay đổi Production.
- Bước tiếp theo: mở rộng kiểm tra duplicate natural key, broken references, missing lineage, mapping legacy/v2 và lịch sử địa giới; xác minh dữ liệu thật đang lưu trên môi trường persistent DB trước khi thiết kế dry-run.


### Đợt 1 — rà soát liên kết tự động, persistent DB và địa giới cấp xã — cập nhật 05/12/2026

**Đã xác minh thêm**
- `auto_seed.json` có 110 bản ghi knowledge. Trước sửa có 98 khóa ngoại destination không tồn tại. Sau sửa: 12 bản ghi có destination ID chuẩn, 91 bản ghi chỉ có admin ID chuẩn, 7 bản ghi chưa đủ căn cứ liên kết; 0 khóa ngoại sai. Bảy bản ghi chưa rõ vẫn để null, không tự đoán.
- Bootstrap trước đây có thể chèn legacy mirror trước core copy cho cùng generated knowledge ID; do ID đã tồn tại, core copy có liên kết bị bỏ qua. Đã sửa để ưu tiên core copy, chỉ sửa hai trường liên kết của bản `kn:auto:` đang tồn tại khi thiếu/sai; giữ nguyên nội dung và trường biên tập khác.
- `DataCoreBridge` trước đây có thể ghi đè alias trùng theo thứ tự duyệt. Đã sửa chuẩn hóa Unicode và chỉ resolve alias duy nhất; alias mơ hồ không được tự chọn.
- `persistent_db.connect()` trước đây có thể dùng SQLite `/tmp` trên Vercel khi thiếu database URL. Đã chuyển sang fail-closed để không ghi dữ liệu người dùng vào ổ đĩa tạm; SQLite vẫn được dùng trong local/test.
- Workflow Data Regression đã được bổ sung path filter cho `persistent_db.py`, `data_core_link_repair.py`, `app.py`, `data_core.py`, `data_core_bridge.py`, `warehouse.py`, `data/warehouse/**` trên cả push và pull request.
- Báo cáo kiểm toán chi tiết: `docs/HDVIA_PHASE1_DATA_AUDIT_2026-12-05.md`.

**Bằng chứng CI**
- Data Regression run `47528987207` trên commit `709a817a45a95d581463774bd9ec43de1ae80bcf`: SUCCESS; focused regression tests và warehouse self-audit đều PASS.
- Championship QA run `47528987206` trên cùng commit: SUCCESS.
- Sau đó đã bổ sung path filter pull request ở commit `cf55d9ea93846114e80b582b438c74d4b6fe464c`; CI trên commit này và commit tài liệu tiếp theo đang cần xác nhận lại, không lấy kết quả SHA cũ thay cho head mới.
- Self QA 2.1 trên commit `709a817...`: release contract, compile, smoke, 100 itinerary và weather/risk/route/Plan-B PASS; stress matrix, answer contract và summary chưa có kết quả cuối tại lần kiểm tra.

**Phát hiện chặn nghiệm thu**
- `province_catalog_2025.json`: 34 tỉnh/thành, trường `formed_from` chứa 63 tên tỉnh trước sắp xếp, 63/63 tên duy nhất. Đây chỉ là ánh xạ cấp tỉnh.
- Manifest Hành Trình AI xác nhận 3.321 xã/phường/đặc khu mới chỉ là phạm vi tham chiếu; `commune_level_seeded_records=0`. Cây tệp nhánh release chưa có bộ danh mục cấp xã riêng.
- Quyết định 19/2025/QĐ-TTg là căn cứ chính thức cho danh mục/mã cấp tỉnh và cấp xã từ 01/07/2025; không suy ra quan hệ xã cũ → xã mới từ tên. Cần thu thập dữ liệu gốc và nghị quyết tương ứng để lập ánh xạ có provenance.
- Không có quyền đọc secret môi trường Vercel trong phiên làm việc; chưa xác nhận được biến PostgreSQL đã cấu hình và chưa chạy read-only audit trực tiếp trên DB persistent. Chưa có dry-run, backup/rollback trên bản sao dữ liệu thật.

**Trạng thái:** Đợt 1 tiếp tục **IN PROGRESS**, chưa nghiệm thu. Không migration, không merge PR #55, không Production, không xóa schema legacy. Tiêu chí còn lại: CI trên head mới; xác minh PostgreSQL thực tế; kiểm toán read-only DB thật; nạp/kiểm chứng 3.321 đơn vị cấp xã; ánh xạ lịch sử xã cũ → xã mới theo nghị quyết; đối chiếu legacy/Core có bằng chứng; migration dry-run + backup + rollback.


### Cập nhật CI tiếp theo — commit fa7b2b7 — 05/12/2026

- Head đang được rà soát: `fa7b2b737eb223332c6af4d047bc00379cb8ea35`.
- Data Regression push run `47529222687`: **SUCCESS**; focused regression tests và warehouse self-audit đều PASS.
- Data Regression PR run `47529227114`: **SUCCESS**; focused regression tests và warehouse self-audit đều PASS.
- Championship QA push run `47529222626`: **SUCCESS**; regression tests và release contract PASS.
- Championship QA PR run `47529227094`: **SUCCESS**; regression tests và release contract PASS.
- HDVIA 2.1 Self QA PR run `47529227038`: **IN_PROGRESS** tại lần cập nhật; release contract, compile, 2.1 smoke, 100-itinerary matrix và weather/risk/route/Plan-B regression đã PASS; bounded tourism question stress matrix, answer contract và QA release summary chưa có kết quả.
- **Kết luận:** CI Data Regression và Championship đã xanh trên head nêu trên; Self QA tổng thể vẫn chờ. Đợt 1 vẫn **IN PROGRESS** do chưa có danh mục 3.321 xã/phường/đặc khu và ánh xạ lịch sử có nguồn chính thức, chưa xác minh DB persistent thực tế/read-only audit, chưa có dry-run/backup/rollback và đối chiếu đầy đủ legacy/Core. Không merge PR #55, không migration và không thay đổi Production.


### Cập nhật xác minh mới nhất — head e3e7875 — 05/12/2026

- PR #55 hiện tại ở head `e3e787514fabe2ab714f5084ec32d870090afc5a`; vẫn Draft, chưa merge.
- Data Regression PR run `47529696471`: **SUCCESS**; cả focused regression tests và actual warehouse self-audit đều PASS.
- Championship QA PR run `47529696505`: **SUCCESS**; regression tests và release contract PASS.
- HDVIA 2.1 Self QA PR run `47529696438`: **SUCCESS**; release contract, compile, 2.1 smoke, 100-itinerary matrix, weather/risk/route/Plan-B, bounded tourism question stress matrix, answer contract và QA release summary đều PASS.
- Đã kiểm tra danh sách cấu hình Vercel (không đọc/giải mã giá trị bí mật): các biến Neon như `NEON_DATABASE_URL`, `NEON_POSTGRES_URL`, `NEON_AUTH_BASE_URL` và các biến kết nối liên quan có mục cấu hình cho Preview + Production. Điều này xác nhận cấu hình biến đã được tạo, **không chứng minh giá trị secret còn hợp lệ, DB kết nối được hoặc dữ liệu persistent đang đúng**. Chưa thực hiện kết nối DB read-only vì không lấy/hiển thị secret trong phiên này.
- Nguồn chính thức Quyết định 19/2025/QĐ-TTg đã được truy xuất lại; công cụ trích xuất PDF hiện trả về bảng thiếu dòng so với tổng số công bố. Không dùng bản trích xuất thiếu làm seed. Cần lấy bản dữ liệu đầy đủ có thể kiểm đếm hoặc chia trang/chương theo đúng 34 phụ lục tỉnh để xác minh đủ 3.321 mã.
- **Kết luận:** các cổng CI trên head mới đều PASS, nhưng Đợt 1 vẫn **IN PROGRESS**. Còn thiếu: danh mục đủ 3.321 đơn vị có mã/tên/đơn vị cấp tỉnh; ánh xạ xã cũ → xã mới theo nghị quyết; kiểm toán read-only dữ liệu PostgreSQL thực tế; đối chiếu legacy/Core có biên bản; migration dry-run trên bản sao cùng backup/rollback. Chưa chuyển sang Đợt 2 vì điều kiện vào Đợt 2 là Đợt 1 được nghiệm thu; không merge PR #55, không migration, không thay đổi Production.


### Tiếp tục Đợt 1 — cập nhật CI, kiểm toán seed và nguồn địa giới — 05/12/2026

- Head PR #55 hiện tại sau cập nhật tài liệu: `e3e787514fabe2ab714f5084ec32d870090afc5a`; PR vẫn Draft, chưa merge.
- CI trên head hiện tại: Data Regression run `47529696471` SUCCESS; Championship QA run `47529696505` SUCCESS; HDVIA 2.1 Self QA run `47529696438` SUCCESS. Self QA đã hoàn tất stress matrix, answer contract và release summary.
- Kiểm toán seed bổ sung: 0 duplicate ID trên 8 miền Core; 47/47 bản ghi Core có lineage; 0 lineage trỏ tới bản ghi không tồn tại. Natural-key audit không phát hiện duplicate khi dùng đúng khóa; weather_risk cần bao gồm destination_id vì location_code=48 được dùng chung cho hai destination khác nhau.
- Auto-seed: 110 knowledge; 12 có destination_id, 91 chỉ có admin_id, 7 không đủ căn cứ liên kết; 0 broken foreign keys; 110 lineage. Không tự gán bảy bản ghi chưa rõ.
- Đã xác định nguồn nhà nước: bài Cổng TTĐT Chính phủ về danh sách 3.321 đơn vị cấp xã và 34 nghị quyết; Quyết định 19/2025/QĐ-TTg có Phụ lục II mã 5 chữ số. Trích xuất PDF đủ 143 trang cho 3.321 dòng bảng; hai mã OCR nhiễu đã được xác nhận trực tiếp từ PDF là 06994 (Đặc khu Vân Đồn) và 14500 (Xã Đại Hoàng). Tuy nhiên OCR cũng sai một số tên riêng; chưa nhập dữ liệu cho đến khi đối chiếu tên và tỉnh cha chính xác.
- Vercel env metadata (không giải mã secret) xác nhận các biến Neon, bao gồm NEON_DATABASE_URL, có target Preview và Production. Tên biến khớp thứ tự ưu tiên trong persistent_db.py. Endpoint persistence của Preview hiện trả login_required do lớp bảo vệ; runtime logs không có thông báo fail-closed trong cửa sổ truy vấn, nhưng chưa chứng minh DB thực tế kết nối thành công. Không đọc secret và chưa chạy read-only DB audit.
- Báo cáo audit chi tiết vừa cập nhật tại `docs/HDVIA_PHASE1_DATA_AUDIT_2026-12-05.md`, commit `b9ad5aa82e4ac05208a4e6f0b652ef1ee75f36df`.
- **Kết luận Đợt 1: IN PROGRESS, chưa nghiệm thu.** Còn phải xác minh và nạp đủ 3.321 đơn vị với mã/tên/tỉnh cha, dựng quan hệ lịch sử theo 34 nghị quyết (đặc biệt các trường hợp nhập một phần), thực hiện read-only audit DB persistent, đối chiếu Legacy/Core đầy đủ và chứng minh migration dry-run + backup + rollback.
- Không merge PR #55, không migration, không thay đổi Production. Chỉ chuyển sang Đợt 2 sau khi toàn bộ điều kiện Đợt 1 được chứng minh.


### Tiếp tục xử lý các cổng còn thiếu Đợt 1 — 05/12/2026 (phiên kết nối tiếp theo)

- PR #55 head được kiểm tra lại: `0d4e0c47898ba1ae4374624065e1e3ac8e9fe840`; PR vẫn OPEN/DRAFT, chưa merge.
- CI trên đúng head này: 
  - HDVIA Data Regression run `47532100614`: **SUCCESS**; focused regression tests và actual warehouse self-audit đều PASS.
  - HDVIA Championship QA run `47532100577`: **SUCCESS**; Championship regression và release contract PASS.
  - HDVIA 2.1 Self QA run `47532100592`: **IN_PROGRESS**; release contract, compile, 2.1 smoke, 100-itinerary matrix, weather/risk/route/Plan-B đều PASS; bounded tourism question stress matrix đang chạy; answer contract và release summary chưa chạy. Không được đánh dấu Self QA tổng thể PASS.
- Nguồn địa giới cấp xã đã được đối chiếu lại trực tiếp qua hai nguồn nhà nước:
  1. Quyết định 19/2025/QĐ-TTg, Phụ lục II trên PDF của Cục Thống kê: `https://www.nso.gov.vn/wp-content/uploads/2025/07/19_2025_qd-ttg_30062025-signed-6-143-da-nen.pdf`. Bản PDF có bảng mã 5 chữ số và tên đơn vị cấp xã theo từng tỉnh; cấu trúc trích xuất web thể hiện đầy đủ các bảng và tổng số theo tỉnh.
  2. Bài tổng hợp chính thức của Cổng TTĐT Chính phủ về 3.321 đơn vị và 34 nghị quyết: `https://xaydungchinhsach.chinhphu.vn/danh-sach-3321-don-vi-hanh-chinh-cap-xa-tai-34-tinh-thanh-sau-sap-xep-sap-nhap-119250710102358656.htm`. Nội dung có các điều khoản mô tả xã/phường cũ, phần diện tích nhập một phần và tên đơn vị mới; đây là nguồn quan trọng để xây quan hệ lịch sử, không chỉ là danh sách tên.
- Phát hiện tiến triển: có thể dùng PDF để lấy mã/tên/tỉnh cha, và dùng bài 34 nghị quyết để tạo quan hệ cũ → mới có nguồn. Tuy nhiên, chưa nhập hoặc commit bộ dữ liệu vì phải kiểm tra đủ 3.321 dòng, mã duy nhất, tổng theo 34 tỉnh, tên OCR, và xử lý đúng các trường hợp nhập một phần/đơn vị không sắp xếp. Không được suy diễn một-một từ tên giống nhau.
- Vercel API liệt kê deployment của project trả 403 forbidden trong lượt này; truy cập HTTP trực tiếp endpoint persistence qua công cụ web cũng không truy xuất được. Do đó **không có bằng chứng mới về kết nối PostgreSQL hoặc nội dung DB thật**. Không đọc/giải mã secret, không thực hiện thao tác ghi.
- Firecrawl connector không thể thực hiện lượt scrape mới do hạn mức tín dụng của connector đã hết; không thử lại bằng cách đổi tham số. Nguồn nhà nước vẫn truy xuất được qua công cụ tìm kiếm/mở trang, nhưng không dùng kết quả OCR chưa kiểm định để nạp dữ liệu.
- Việc tiếp theo có thể làm an toàn: (1) tạo quy trình trích xuất có kiểm đếm và kiểm tra chéo từ PDF/34 nghị quyết, chỉ xuất dữ liệu candidate; (2) kiểm thử parser bằng tổng phụ từng tỉnh, mã 5 chữ số duy nhất và đối chiếu toàn bộ tên; (3) thiết kế read-only DB audit chạy bằng kết nối đã cấu hình phía môi trường, không in secret; (4) chỉ sau đó mới làm migration dry-run trên bản sao, backup và thử rollback.
- **Trạng thái Đợt 1: IN PROGRESS / NOT ACCEPTED.** Không merge PR #55, không migration, không thay đổi Production, không chuyển sang Đợt 2.



### Phát hiện nguồn đối chiếu lịch sử cấp xã chính thức — 05/12/2026

- Đã tìm thấy hệ thống tra cứu của Cục Thống kê tại `https://danhmuchanhchinh.nso.gov.vn/`:
  - `Lich_Su_Moi.aspx`: Lịch sử đơn vị hành chính; trang hiển thị danh sách theo ngày và chức năng xuất Excel.
  - `Doi_Chieu_Moi.aspx`: Đối chiếu đơn vị hành chính; trang hiển thị **Page 1 of 5 (3321 items)** và các cột cấp xã gồm mã/tên xã, nghị quyết, ngày hiệu lực, tên/mã xã đối chiếu, tỉnh đối chiếu và ghi chú.
- Kiểm tra trực tiếp phần dữ liệu hiển thị xác nhận ghi chú có thể mô tả quan hệ hợp nhất, đổi tên và nhập một phần địa giới; đây là nguồn phù hợp để đối chiếu lịch sử hơn việc suy đoán từ tên xã.
- Đây mới là **xác định được nguồn và cấu trúc dữ liệu**, chưa phải đã tải/thu thập đủ 3.321 dòng. Các trang có phân trang và nút xuất Excel tương tác; trong lượt này chưa lấy được tệp Excel hoàn chỉnh qua giao diện tra cứu.
- Hướng xử lý: ưu tiên dữ liệu xuất trực tiếp từ Cục Thống kê; kiểm tra số dòng, mã xã duy nhất, tổng theo tỉnh và các ghi chú; sau đó mới đối chiếu với 34 nghị quyết. Giữ riêng quan hệ “toàn bộ đơn vị cũ” và “một phần địa giới” để tránh biến ghi chú diện tích thành quan hệ ánh xạ một-một.
- Không dùng OCR chưa kiểm chứng làm seed; không ghi dữ liệu vào DB; không thay đổi Production.
- CI sau sửa kiểm toán hai khóa ngoại độc lập: Data Regression run `47532863971` **SUCCESS**; Championship QA run `47532863988` **SUCCESS**. HDVIA 2.1 Self QA run `47532863990` còn chạy stress matrix, chưa kết luận tổng thể.
- Commit code sửa kiểm toán và test: `35de4c2c248b1a33883fc59066fadf9b651c1194`, `294be8e99417617e956800770be2d14074879d38`.
- PR #55 vẫn Draft, chưa merge. Đợt 1 tiếp tục **IN PROGRESS / NOT ACCEPTED**.



### Rà soát sâu Legacy/Core và khóa định danh — 05/12/2026

- Đối chiếu trực tiếp hai seed hiện hành cho thấy không thể hợp nhất theo thứ tự hoặc theo tên gần giống:
  - Legacy destinations: 3; Core destinations: 3; chỉ có khóa slug trùng rõ ràng là `hoi-an`.
  - Legacy `son-tra` và `dai-noi-hue` không tương đương 1:1 với Core `da-nang` và `hue`; đây là khác biệt cấp độ địa danh (điểm tham quan so với đô thị/tỉnh-thành), không tự động chuyển đổi.
  - Legacy knowledge 3 bản ghi không trùng khóa tự nhiên title/place với Core knowledge 3 bản ghi.
  - Legacy experiences 3 bản ghi không trùng khóa tự nhiên title/place với Core experiences 2 bản ghi.
  - Legacy guide_scripts có 3 bản ghi và Core không có miền tương ứng; media hiện 0 bản ghi. Giữ nguyên miền legacy cho đến khi có quy tắc chuyển đổi được duyệt.
- Phát hiện rủi ro định danh khi tạo bản ghi mới: Core trước đây sinh ID knowledge/experience từ title đơn lẻ. Hai bản ghi cùng tiêu đề nhưng khác địa điểm/mùa có thể nhận cùng ID, khiến bootstrap dựa trên ID bỏ qua bản ghi đến sau.
- Đã sửa `data_core.validate()` để sinh ID xác định từ natural key đầy đủ theo từng miền (ví dụ knowledge: title/place/topic; experiences: title/place/season; weather_risk: destination/admin/location/time/type). ID hành chính vẫn giữ theo mã chính thức để tương thích tham chiếu `adm:<code>`; ID do caller cung cấp vẫn được giữ nguyên.
- Đã thêm regression tests cho knowledge cùng tiêu đề khác địa điểm và experiences cùng tiêu đề khác địa điểm/mùa; đồng thời giữ test khóa admin và dual-FK.
- Commits: `437f1864746caf5a0902232ec71c35db07498cf9` (composite IDs), `98d564c3f1338d172d55f5227ffbb373f9bfda8d` (tests), `739ae7a3d067acc9e53680021be0358a0582d408` (sửa import để nhánh sinh ID hành chính an toàn).
- CI cho head `739ae7a3d067acc9e53680021be0358a0582d408`: Data Regression run `47533197174`, Championship QA run `47533202264`, HDVIA 2.1 Self QA run `47533202271` đều đã được tạo và đang chạy; chưa kết luận PASS.
- Nguồn địa giới chính thức bổ sung: hệ thống Cục Thống kê `https://danhmuchanhchinh.nso.gov.vn/Doi_Chieu_Moi.aspx` hiển thị 5 trang / 3.321 mục với cột mã/tên xã, nghị quyết, ngày hiệu lực, xã đối chiếu, tỉnh đối chiếu và ghi chú. Trang lịch sử riêng có chức năng xuất Excel. Đây là đầu mối ưu tiên để lấy dữ liệu đầy đủ; chưa tải được tệp Excel trong lượt này, vì vậy chưa có dữ liệu candidate để import.
- **Kết luận:** các sửa đổi mới chỉ ở nhánh kiểm thử và chờ CI. Phase 1 vẫn IN PROGRESS; chưa có 3.321 dòng đã trích xuất/kiểm đếm, chưa có read-only audit DB persistent, chưa có migration dry-run/backup/rollback. Không merge, không triển khai Production.


### Kiểm tra hiệu lực địa giới cấp tỉnh năm 2026–2027 — 05/12/2026

- Đối chiếu danh mục hiện hành của Cục Thống kê với Cơ sở dữ liệu văn bản Chính phủ cho thấy danh mục 2025 cần được giữ như một phiên bản lịch sử, không dùng làm nhãn/loại hình hiện hành duy nhất:
  - Nghị quyết 30/2026/QH16 thành lập thành phố Đồng Nai, hiệu lực 30/04/2026.
  - Nghị quyết 36/2026/QH16 thành lập thành phố Quảng Ninh, hiệu lực 01/09/2026.
  - Nghị quyết 39/2026/QH16 thành lập thành phố Bắc Ninh, hiệu lực 20/09/2026.
- Nghị quyết 62/2026/QH16 về điều chỉnh địa giới giữa thành phố Hà Nội và tỉnh Phú Thọ có hiệu lực 01/01/2027; tại ngày rà soát 05/12/2026 đây là thay đổi đã ban hành nhưng chưa đến ngày hiệu lực.
- Vì vậy, mô hình dữ liệu cần phân biệt: mã/định danh ổn định; tên và loại hình theo thời điểm; địa giới hiện hành; địa giới tương lai đã ban hành; lịch sử thay đổi có ngày hiệu lực. Không sửa đè province_catalog_2025.json và không áp dụng thay đổi 2027 trước ngày hiệu lực.
- Nguồn tra cứu: hệ thống danh mục/lịch sử của Cục Thống kê https://danhmuchanhchinh.nso.gov.vn/Lich_Su_Moi.aspx; CSDL văn bản Chính phủ cho Nghị quyết 30/2026/QH16, 36/2026/QH16, 39/2026/QH16 và 62/2026/QH16.
- Đây là phát hiện yêu cầu bổ sung kiểm thử theo mốc thời gian (as-of date) cho tra cứu hành chính và địa chỉ lịch sử. Chưa có cập nhật schema hoặc seed cấp tỉnh trong lượt này; cần rà soát tác động lên toàn bộ destination/admin references trước khi thay đổi.


### Thu thập và kiểm định danh mục hành chính — bổ sung 05/12/2026

- Đã tìm được nguồn chính thức NSO có chức năng xuất Excel:
  - Đối chiếu: https://danhmuchanhchinh.nso.gov.vn/Doi_Chieu_Moi.aspx — trang hiển thị 3.321 mục, mã/tên xã, nghị quyết, ngày hiệu lực, đơn vị đối chiếu và ghi chú.
  - Lịch sử: https://danhmuchanhchinh.nso.gov.vn/Lich_Su_Moi.aspx — trang công bố danh sách đến 05/12/2026 và có chức năng xuất Excel.
  - Hướng dẫn NSO mô tả xuất Excel danh sách hiện hành và danh sách đối chiếu.
- Đã xác định nguồn tham chiếu cộng đồng có thể dùng để chuẩn bị đối chiếu: Địa Chỉ Việt, CC BY 4.0, upstream commit `17bc7dd44aa71b1aff671664c6ccb2bd21ed5e32`, dữ liệu pháp lý đến 20/09/2026. Đây không phải dữ liệu chính thức; văn bản pháp lý và NSO vẫn là chuẩn cuối.
- Đã tải và kiểm tra cấu trúc snapshot tham chiếu:
  - 34 tỉnh/thành, 34 mã duy nhất.
  - 3.321 xã/phường/đặc khu, 3.321 mã duy nhất.
  - Tổng chỉ tiêu xã cấp tỉnh cộng lại = 3.321; không có xã trỏ tới mã tỉnh ngoài danh mục.
  - 10.618 dòng ánh xạ cũ–mới; 10.032 mã xã cũ không rỗng; 32 dòng không có mã xã cũ.
  - 464 mã xã cũ có nhiều dòng ánh xạ; cần giữ quan hệ một-nhiều/địa giới một phần.
  - Không có mã xã mới đích bị thiếu và không có dòng ánh xạ trùng hoàn toàn.
  - Có 22 ghi chú phạm vi không theo ba nhãn chuẩn; cần rà soát thủ công.
- Đã thêm:
  - `scripts/validate_admin_reference.py`: tải dữ liệu từ upstream commit đã ghim, kiểm tra số lượng, mã duy nhất, tổng theo tỉnh, liên kết đích, dòng trùng và cảnh báo trường hợp cần rà soát. Chỉ xuất snapshot trạng thái `CANDIDATE_UNVERIFIED`, không nhập vào DB.
  - `tests/test_admin_reference_validator.py`: test số lượng, mã trùng, tổng tỉnh sai, liên kết đích hỏng, quan hệ một-nhiều và trạng thái candidate.
  - `docs/ADMINISTRATIVE_REFERENCE_INGESTION_2026-12-05.md`: ghi nguồn, giấy phép, số liệu kiểm tra, giới hạn và các cổng nghiệm thu.
- Commit script: `d59d9f0459b8528c9cb443360ef7d9e32de9774b`; test: `a4442eb23f520a5a343e1dfe869108baa4431b27`; tài liệu: `7faeaf3a28cb791cffef1baf48b5f73d8cd33851`.
- Giới hạn còn mở:
  1. Chưa lấy được file Excel đầy đủ trực tiếp từ NSO; trang NSO mới xác nhận có chức năng xuất và tổng 3.321 mục, chưa có snapshot chính thức để so sánh từng dòng.
  2. Snapshot cộng đồng có dữ liệu đến 20/09/2026, nên chưa thể khẳng định bao phủ mọi thay đổi NSO công bố đến 05/12/2026.
  3. 32 dòng thiếu mã xã cũ, 22 ghi chú phạm vi không chuẩn và khác biệt giữa 10.032 mã xã cũ có mã với số liệu baseline khác phải được đối chiếu; không tự điền mã.
  4. Chưa tạo candidate runtime seed, chưa chạy migration dry-run, chưa backup/restore, chưa nhập DB.
- Workflow Data Regression được kích hoạt bởi thay đổi trong `tests/**`; cần đọc log của run mới trước khi kết luận test PASS. 2.1 Self QA run `47533202271` tại lần kiểm tra gần nhất vẫn IN_PROGRESS ở bounded stress matrix; answer contract và release summary pending.
- Trạng thái Đợt 1: **REFERENCE SNAPSHOT INTERNALLY VALIDATED / OFFICIAL NSO RECONCILIATION NOT VERIFIED / NO DB IMPORT / NO PRODUCTION CHANGE**. PR #55 vẫn Draft, chưa merge.


### Chạy validator dữ liệu tham chiếu trong CI và hiệu chỉnh số liệu kiểm toán — 05/12/2026

- Đã bổ sung workflow Data Regression:
  - Theo dõi thay đổi trong `scripts/**`.
  - Chạy trực tiếp `python scripts/validate_admin_reference.py` trước warehouse self-audit, không chỉ chạy unit test giả lập.
- CI trên commit code/workflow `000587c3e1fca776478eeea5cccee70c02a47d21`:
  - Data Regression run `47534201010`: **SUCCESS**. Log xác nhận validator tải snapshot upstream và chạy thực tế, sau đó warehouse self-audit PASS.
  - Championship QA run `47534200809`: **SUCCESS**.
  - Validator output: 34 tỉnh/mã duy nhất; 3.321 xã/mã duy nhất; 10.618 dòng mapping; 10.031 mã xã cũ không rỗng; 32 dòng không có mã cũ; 1.020 dòng có mô tả một phần/phần còn lại; 132 ghi chú phạm vi ngoài ba nhãn chuẩn; 0 mapping đích thiếu; 0 dòng mapping trùng hoàn toàn. Nguồn có hiệu lực đến 20/09/2026, giấy phép CC BY 4.0.
- Đã sửa số liệu trong tài liệu intake: lần đếm thủ công trước ghi 10.032 mã cũ/22 ghi chú; kết quả chạy validator trực tiếp là 10.031 mã cũ/132 ghi chú không theo nhãn chuẩn. Tài liệu đã được cập nhật theo kết quả CI, không giữ số liệu ước tính cũ.
- 2.1 Self QA run `47533920152` tại lần poll gần nhất vẫn **IN_PROGRESS** ở bounded stress matrix; answer contract và release summary chưa hoàn thành. Các bước release contract, compile, smoke, 100 itinerary và weather/risk/route/Plan B đã PASS.
- Đã kiểm tra lại PR #55: vẫn Draft, chưa merge.
- Thử thực hiện thao tác xuất Excel trên website NSO bằng trình duyệt tự động nhưng không thể khởi chạy do ví TinyFish báo số dư không đủ; không phát sinh phiên trình duyệt hay tải file. Không yêu cầu người dùng nạp thêm tiền. Web NSO vẫn xác nhận trang Đối chiếu có 3.321 mục và có nút Excel; trang Lịch sử công bố dữ liệu đến 05/12/2026. Vì chưa có file Excel chính thức nên đối chiếu từng dòng với NSO vẫn **NOT VERIFIED**.
- Trạng thái Đợt 1: **LOCAL/CANDIDATE REFERENCE VALIDATION PASS / CI PASS / OFFICIAL NSO EXPORT GAP / PERSISTENT DB READ-ONLY AUDIT GAP / MIGRATION DRY-RUN GAP**. Chưa nhập DB, chưa merge, chưa deploy Production.


### Rà soát mô hình hành chính theo thời gian và phát hiện Web Service NSO — 05/12/2026

- Đã kiểm tra schema `data/warehouse/schema_v2.json` và seed:
  - Collection administrative hiện có `effective_from/effective_to`, nhưng chưa có entity/version/event/relation model đủ để biểu diễn lịch sử phiên bản, ngày hiệu lực tương lai, quan hệ một-nhiều và địa giới một phần.
  - Seed hiện có 34 tỉnh/thành cấp tỉnh, không có 3.321 xã/phường/đặc khu.
  - Catalog `province_catalog_2025.json` là snapshot hiệu lực 01/07/2025, không phải danh mục hiện hành sau các thay đổi năm 2026.
- Đã tạo tài liệu thiết kế `docs/ADMINISTRATIVE_TEMPORAL_MODEL_DESIGN_2026-12-05.md`: đề xuất entity ID ổn định, version theo khoảng hiệu lực, legal events và relations có scope; chưa sửa schema hoặc dữ liệu.
- Phát hiện thêm Web Service chính thức của NSO:
  - Trang dịch vụ: https://danhmuchanhchinh.nso.gov.vn/DMDVHC.asmx
  - Có các thao tác `DanhMucTinh`, `DanhMucQuanHuyen`, `DanhMucPhuongXa`.
  - `DanhMucTinh` nhận tham số `DenNgay`; `DanhMucPhuongXa` nhận `DenNgay`, mã/tên tỉnh và huyện.
  - Tài liệu NSO mô tả khả năng xuất XML qua Web Service. Đây là hướng truy cập dữ liệu chính thức tiềm năng thay cho phụ thuộc vào Excel UI; chưa gửi SOAP request và chưa nhận payload dữ liệu thực tế, do đó chưa được tính là đã trích xuất.
- Trang đối chiếu NSO hiện xác nhận 3.321 mục, có Excel export; trang lịch sử hiển thị dữ liệu đến 05/12/2026. Tuy nhiên thao tác trình duyệt để tải Excel không thực hiện được vì wallet trình duyệt tự động không đủ số dư; không yêu cầu người dùng nạp tiền.
- Bước kế tiếp ưu tiên: kiểm chứng hợp đồng SOAP qua metadata/WSDL và thực hiện một truy vấn read-only cấp tỉnh trước; sau khi xác định định dạng ngày, cấu trúc XML và giới hạn dịch vụ mới chạy truy vấn toàn bộ cấp xã. Không gọi endpoint không rõ schema, không gửi request ghi dữ liệu.
- Trạng thái: **TEMPORAL MODEL GAP DOCUMENTED / OFFICIAL SOAP INTERFACE DISCOVERED / DATA PAYLOAD NOT YET RETRIEVED**.


### Phát hiện độ lệch 3 tỉnh/thành trong seed 2025 so với danh mục hiện hành — bổ sung 05/12/2026

- Đã đối chiếu 34 mã tỉnh trong seed Core với snapshot tham chiếu cập nhật đến 20/09/2026; chuẩn hóa chữ hoa/thường ở trường loại hình trước khi so sánh.
- Kết quả có đúng **3 độ lệch thực chất**:
  - Mã 22: Core đang ghi Tỉnh Quảng Ninh; danh mục cập nhật ghi Thành phố Quảng Ninh.
  - Mã 24: Core đang ghi Tỉnh Bắc Ninh; danh mục cập nhật ghi Thành phố Bắc Ninh.
  - Mã 75: Core đang ghi Tỉnh Đồng Nai; danh mục cập nhật ghi Thành phố Đồng Nai.
- 31 mã còn lại khớp tên và loại hình trong phép đối chiếu này.
- Đã bổ sung vào `scripts/validate_admin_reference.py` bước so sánh candidate với `seed_v2.json`, báo drift theo mã nhưng không tự sửa seed hoặc làm CI thất bại chỉ vì phát hiện khác biệt có chủ đích theo thời gian.
- Đã thêm test `test_current_province_name_and_type_drift_is_reported` để bảo đảm trường hợp Quảng Ninh được phát hiện.
- Commit script: `a406eeae9dea53dce512e05cfc5c5e734f2b455c`; test: `fdda77a3c4c6392e5339f135074c304b04f62620`.
- Championship QA run `47534463348`: **SUCCESS**. Data Regression run `47534463366`: đang cài dependencies tại lần poll gần nhất, test và validator chưa chạy. Chờ kết quả để xác nhận test mới.
- 2.1 Self QA run `47533920152` vẫn đang ở bounded stress matrix; answer contract và release summary chưa chạy.
- Trạng thái Đợt 1: **CANDIDATE DATA QA PASS / 3 PROVINCE DRIFTS IDENTIFIED / TEMPORAL MODEL DESIGNED / OFFICIAL NSO PAYLOAD, LIVE DB AUDIT AND MIGRATION DRY-RUN STILL OPEN**. Không tự sửa ba tỉnh trong seed 2025 vì phải giữ snapshot lịch sử và chuyển đổi theo thời gian.


### Xác nhận hồi quy sau khi bổ sung kiểm tra độ lệch danh mục — 05/12/2026

- Lần chạy đầu của test drift fail do fixture dùng mã tỉnh 22 nhưng các xã fixture vẫn tham chiếu tỉnh 01. Đã đọc log, xác định đúng nguyên nhân test fixture, không sửa nới logic kiểm tra.
- Đã chỉnh fixture để các xã tham chiếu mã tỉnh 22 và chạy lại.
- Data Regression run `47534592124`: **SUCCESS**. Log xác nhận:
  - Toàn bộ focused regression tests PASS (169 tests).
  - Validator snapshot tham chiếu chạy thật PASS.
  - Warehouse self-audit PASS, `failure_count=0`, `warning_count=0`.
- Championship QA run `47534596156`: **SUCCESS**.
- Championship QA push run `47534592120`: regression và release contract PASS; trạng thái hoàn tất cleanup chưa cần suy diễn thêm vì PR QA run đã SUCCESS.
- HDVIA 2.1 Self QA run `47534596165`: vẫn **IN_PROGRESS** ở Journey weather/risk/route/Plan-B regression; stress matrix, answer contract và summary chưa chạy.
- Trạng thái: **DATA REGRESSION + ADMIN REFERENCE VALIDATOR + WAREHOUSE SELF-AUDIT PASS / CHAMPIONSHIP QA PASS / 2.1 SELF QA PENDING**.


### Xác nhận CI cuối cho validator hành chính — 05/12/2026

- Sau khi sửa fixture, Data Regression run `47534592124` trên commit `77ae4adeefd5abcea765f03fd7227d90971f8dab`: **SUCCESS**.
- Championship QA PR run `47534596156`: **SUCCESS**.
- Log Data Regression xác nhận focused regression tests, validator snapshot tải từ upstream, và warehouse self-audit đều PASS.
- 2.1 Self QA PR run `47534596165` tại lần poll gần nhất vẫn **IN_PROGRESS** ở bounded Vietnam tourism question stress matrix; answer contract và release summary chưa chạy.
- PR #55 head hiện tại là `b8ba5f4b7d306f895db63a06c9c0bf33fecd380d`, vẫn Draft, chưa merge.
- **Đợt 1 chưa thể đóng** vì ba cổng nghiệm thu còn thiếu bằng chứng thực tế:
  1. Chưa tải/đối chiếu đủ dữ liệu xuất chính thức NSO (đã phát hiện SOAP service nhưng chưa nhận payload; Excel browser automation không chạy được do công cụ tự động không đủ số dư).
  2. Chưa có kết nối tài khoản DB chỉ đọc để kiểm kê trực tiếp dữ liệu persistent Neon/PostgreSQL; không dùng quyền ghi hoặc đọc/ghi secrets để thay thế.
  3. Chưa có migration dry-run trên snapshot DB thật, backup/restore và rollback được kiểm chứng.
- Các việc đã đạt: legacy/core key audit; seed integrity và lineage audit; dangling-link repair; deterministic ID collision fix; alias collision handling; persistent DB fail-closed policy; validator tham chiếu 3.321 đơn vị; phát hiện 3 tỉnh thay đổi loại hình; temporal model design; CI Data Regression/Championship xanh.
- Không tự hạ tiêu chí để đóng đợt. Không nhập DB, không merge PR #55, không deploy Production.

## 10. Bổ sung phạm vi Đợt 1 — Kho tri thức cấp xã, lịch sử Việt Nam và tự cập nhật

Quyết định phạm vi của chủ dự án: đưa các hạng mục dưới đây vào Đợt 1. Đây là yêu cầu bổ sung vào sổ công việc, **không đồng nghĩa dữ liệu đã được thu thập, nạp hoặc nghiệm thu**. Phải tận dụng Data Core, warehouse, pipeline và hạ tầng hiện có; không tạo kho dữ liệu độc lập hoặc mua dịch vụ mới nếu chưa có đánh giá chi phí và phê duyệt.

### 10.1. Kho dữ liệu du lịch theo xã/phường/đặc khu

- [ ] Mỗi đơn vị hành chính có hồ sơ chuẩn: mã định danh, tên hiện hành, tỉnh/thành, hiệu lực thời gian, tên/địa giới lịch sử và liên kết các đơn vị tiền thân/kế thừa.
- [ ] Thiết kế quan hệ tỉnh/thành → xã/phường/đặc khu → thôn/làng (nếu có nguồn phù hợp) → địa điểm/POI; địa điểm có ID bền vững, không phụ thuộc tên hoặc địa giới xã.
- [ ] Chuẩn hóa danh mục POI theo nhóm: điểm du lịch/danh lam; đình, đền, chùa, miếu và cơ sở tín ngưỡng; di tích lịch sử, bảo tàng, địa chỉ đỏ; điểm check-in và trải nghiệm; làng nghề, lễ hội, ẩm thực; nhà hàng/quán ăn; khách sạn/homestay và dịch vụ du lịch; giao thông/điểm đón trả khách.
- [ ] Với địa bàn biên giới/chủ quyền: chỉ lưu thông tin và vị trí được phép công khai, có nguồn thẩm quyền; không suy đoán tọa độ hoặc đưa dữ liệu nhạy cảm vào kho công khai.
- [ ] Hồ sơ mỗi địa điểm gồm tên chuẩn/alias, loại hình, địa chỉ, xã hiện tại và địa danh cũ, tọa độ kèm nguồn, mô tả, trạng thái hoạt động nếu xác minh được, ảnh/tư liệu có quyền sử dụng, nguồn, thời điểm thu thập/cập nhật, mức tin cậy và trạng thái xác minh.
- [ ] Phân biệt dữ liệu chính thức, dữ liệu tham khảo và dữ liệu do cộng đồng/đối tác cung cấp; không biến dữ liệu chưa xác minh thành VERIFIED/PUBLISHED.
- [ ] Xây quy trình import theo lô, kiểm tra mã địa bàn, tọa độ, trùng lặp, quan hệ địa giới, nguồn và lineage; có báo cáo số bản ghi mới/cập nhật/trùng/lỗi/chưa xác minh.
- [ ] Kiểm thử mẫu đa dạng địa bàn và tuyến thực tế; đo độ phủ và nêu rõ xã/nhóm POI còn thiếu. Không tuyên bố đã phủ đủ 3.321 địa bàn nếu chưa có báo cáo kiểm chứng từng bản ghi.

### 10.2. Kho tri thức lịch sử – văn hóa – địa lý Việt Nam đến năm 2026

- [ ] Tạo mô hình tri thức theo thời kỳ, sự kiện, nhân vật, địa danh, triều đại/thiết chế, di tích, di sản và nguồn tư liệu.
- [ ] Bao quát các giai đoạn phù hợp với bằng chứng tư liệu: tiền sử/sơ sử; Văn Lang–Âu Lạc; thời kỳ Bắc thuộc và đấu tranh giành quyền tự chủ; các nhà nước/triều đại độc lập; thời cận đại và Pháp thuộc; giai đoạn 1945–1975; giai đoạn 1975–1986; thời kỳ Đổi mới và hội nhập đến 2026.
- [ ] Mỗi mệnh đề/sự kiện cần nguồn, tác giả/cơ quan phát hành, thời điểm, phạm vi áp dụng, trích đoạn căn cứ (khi được phép), trạng thái xác minh và ghi chú nếu còn tranh luận.
- [ ] Phân biệt sự kiện được giới sử học xác lập, cách diễn giải/nhận định, giả thuyết và vấn đề còn tranh luận; không tự bịa niên đại, nhân vật, nguyên nhân hoặc lời dẫn.
- [ ] Liên kết tri thức lịch sử với xã/phường, địa danh cũ/mới, POI, bảo tàng và tuyến thuyết minh; giữ quan hệ thời gian để tránh gán một sự kiện vào sai địa giới hiện tại.
- [ ] Tạo bộ câu hỏi kiểm thử lịch sử và thuyết minh: câu trả lời phải truy xuất được căn cứ; khi nguồn không đủ hoặc có mâu thuẫn, AI phải nêu giới hạn thay vì khẳng định chắc chắn.

### 10.3. Cơ chế tự phát hiện thiếu hụt, tự tìm kiếm và cập nhật có kiểm soát

- [ ] Tận dụng pipeline acquisition/learning và Data Core hiện có; không tạo thêm hệ thống crawler hoặc kho tri thức song song nếu chưa chứng minh được thiếu hụt kiến trúc.
- [ ] AI định kỳ phát hiện hồ sơ địa bàn/POI thiếu trường, thiếu nguồn, thiếu ảnh hợp lệ, thiếu thuyết minh, thiếu liên kết tuyến hoặc dữ liệu đã quá hạn.
- [ ] Thu thập nội dung mới vào vùng CANDIDATE/REVIEW; lưu URL/định danh nguồn, thời gian thu thập, phiên bản, trích đoạn căn cứ, checksum và quan hệ với bản ghi hiện có.
- [ ] Đối chiếu nhiều nguồn khi cần; phát hiện trùng, thay đổi, mâu thuẫn và nội dung lỗi thời; không ghi đè bản ghi đã xác minh khi chưa có quy trình xét duyệt.
- [ ] Chỉ dữ liệu đạt chính sách kiểm chứng mới được người/quy trình có thẩm quyền chuyển sang PUBLISHED/ACTIVE; AI không tự cấp VERIFIED hoặc tự phê duyệt dữ liệu nhạy cảm.
- [ ] Lưu lịch sử phiên bản, người/quy trình phê duyệt, lý do thay đổi, thời điểm hiệu lực và khả năng khôi phục; hỗ trợ thu hồi khi nguồn bị đính chính.
- [ ] Có giới hạn tần suất, timeout, retry, cache, quota, ngân sách và công tắc dừng; không chạy vòng lặp thu thập liên tục gây phát sinh chi phí.
- [ ] Tách freshness theo loại dữ liệu: thời tiết/sự kiện/giờ hoạt động/giá cần hạn sử dụng ngắn; di tích/lịch sử/địa giới cập nhật theo nguồn chính thức và thay đổi có căn cứ, không áp dụng một chu kỳ chung.
- [ ] Kiểm thử end-to-end từ phát hiện thiếu → tìm nguồn → candidate → QA → phê duyệt → publish → truy xuất trong Hành Trình AI; xác nhận dữ liệu mới không phá dữ liệu cũ.

### 10.4. Kiến trúc lưu trữ và kiểm soát chi phí

- [ ] GitHub chỉ lưu mã nguồn, schema/migration, cấu hình mẫu, tài liệu, test và dữ liệu seed nhỏ không nhạy cảm; không commit dump cơ sở dữ liệu, ảnh/video hoặc tập dữ liệu vận hành lớn.
- [ ] Dữ liệu cấu trúc vận hành lưu trong PostgreSQL/Neon hiện có sau khi xác minh kết nối, dung lượng, giới hạn, backup/restore và chi phí; không mặc định rằng biến môi trường tồn tại đồng nghĩa DB đã sẵn sàng.
- [ ] Ảnh, video và tệp tư liệu lớn lưu ở object storage phù hợp; PostgreSQL chỉ lưu metadata, quyền sử dụng, nguồn và tham chiếu. Chưa mua/thêm dịch vụ cho tới khi đo nhu cầu và so sánh chi phí.
- [ ] Vector/embedding chỉ tạo cho nhóm dữ liệu có nhu cầu tìm kiếm ngữ nghĩa đã chứng minh; đánh giá khả năng tận dụng PostgreSQL hiện tại trước khi thêm dịch vụ.
- [ ] Có thống kê dung lượng, tốc độ tăng trưởng, truy vấn chậm, chi phí theo tác vụ, quota/cảnh báo và phương án sao lưu/phục hồi.
- [ ] Không đầu tư máy chủ riêng trong Đợt 1; chỉ lập tiêu chí đánh giá khi tải, chi phí hoặc yêu cầu kiểm soát dữ liệu chứng minh cần thiết.

### 10.5. Điều kiện nghiệm thu bổ sung của Đợt 1

- [ ] Schema và quan hệ địa giới/POI/lịch sử được rà soát cùng Data Core hiện tại; không tạo dữ liệu trùng hoặc làm mất các miền dữ liệu đang dùng.
- [ ] Có bộ dữ liệu mẫu đại diện, nguồn truy xuất được, báo cáo chất lượng và kiểm thử import/re-import/idempotency; có thể chạy thử mà không ghi vào Production.
- [ ] Có pipeline candidate → kiểm chứng → phê duyệt → publish với audit/version/rollback; chứng minh AI không thể tự nâng dữ liệu chưa xác minh thành dữ liệu chính thức.
- [ ] Có kiểm thử truy xuất dữ liệu theo xã và sử dụng trong hành trình/thuyết minh; có tình huống thiếu nguồn, mâu thuẫn, địa giới cũ/mới và dữ liệu hết hạn.
- [ ] Có đánh giá dung lượng/chi phí trên hạ tầng hiện tại và phương án lưu media; không yêu cầu GitHub chứa toàn bộ kho dữ liệu.
- [ ] Báo cáo rõ phần nào đã triển khai, phần nào mới có schema/pilot, độ phủ thực tế và phần mở rộng sau ra mắt. **Không đặt điều kiện phải nhập xong toàn bộ POI của 3.321 xã hoặc toàn bộ tư liệu lịch sử Việt Nam trước khi được phép kết thúc Đợt 1**; điều kiện bắt buộc là nền tảng, quy trình kiểm soát, dữ liệu mẫu đủ đại diện và các luồng tích hợp đạt kiểm thử. Mở rộng độ phủ toàn quốc tiếp tục theo kế hoạch sau khi nền tảng được nghiệm thu.

**Trạng thái:** REQUIREMENT ACCEPTED / ADDED TO PHASE 1 REGISTER / IMPLEMENTATION AND ACCEPTANCE NOT YET VERIFIED. Việc bổ sung phạm vi không làm thay đổi các release gates cũ và không tự động cho phép merge PR #55 hoặc deploy Production.


### 10.6. Danh mục nguồn tri thức và thuyết minh thông minh theo tuyến

- [ ] Tạo registry nguồn dữ liệu theo lĩnh vực: lịch sử/sử liệu; văn hóa và di sản vật thể/phi vật thể; dân tộc học; địa lý/địa danh/địa giới; danh nhân; bảo tàng/hiện vật; POI và dịch vụ du lịch.
- [ ] Ưu tiên đánh giá và tích hợp nguồn cơ quan nhà nước, viện nghiên cứu, bảo tàng, thư viện và tổ chức khoa học: Kho dữ liệu Văn hóa số Quốc gia (cdt.gov.vn/dt.gov.vn); Cục Di sản Văn hóa và CSDL Di sản; Viện Sử học và Thư viện Viện Sử học; Viện Dân tộc học; Bảo tàng Dân tộc học Việt Nam; Bảo tàng Lịch sử Quốc gia; Cổng thông tin không gian địa lý Việt Nam (VNSDI); Thư viện số Quốc hội và CSDL Việt Nam – Đất nước, Con người.
- [ ] Với từng nguồn, ghi rõ cơ quan sở hữu, loại dữ liệu, phạm vi địa lý/thời kỳ, cách truy cập (API/tải dữ liệu/trang web), tần suất cập nhật, điều khoản/quyền sử dụng, trường metadata, độ tin cậy, giới hạn truy cập và trạng thái tích hợp. Không mặc định trang web có thể crawl hàng loạt hoặc nội dung được phép tái sử dụng thương mại.
- [ ] Kiểm tra bản ghi và metadata mẫu trước khi nhập: nguồn gốc, tác giả/cơ quan, mã định danh, ngày tạo/cập nhật, địa điểm, tọa độ, giấy phép/quyền sử dụng, trạng thái xác minh, trích dẫn và liên kết ngược về tài liệu gốc.
- [ ] Dùng nguồn chính thức/chuyên môn làm căn cứ chính; nguồn báo chí, cộng đồng, doanh nghiệp và nền tảng bản đồ dùng bổ trợ/đối chiếu. Với tài liệu lịch sử, phân biệt tư liệu gốc, công trình nghiên cứu, diễn giải và nội dung phổ thông; lưu ý bối cảnh và thiên lệch nguồn.
- [ ] Không sao chép toàn văn sách, bài báo, ảnh, bản đồ hoặc tư liệu có bản quyền vào kho huấn luyện/hiển thị nếu chưa có quyền. Ưu tiên metadata, trích dẫn ngắn hợp lệ, liên kết nguồn, tóm tắt do hệ thống biên soạn theo phạm vi được phép và lưu điều kiện sử dụng.

### 10.7. Phân tích tuyến và tạo nội dung thuyết minh theo hành trình

- [ ] Khi HDV nhập tuyến (điểm đầu, điểm cuối, các điểm dừng, thời gian/ngày đi nếu có), chuẩn hóa địa danh và dựng tuyến đường thực tế bằng routing hiện có; không dùng đường thẳng giữa hai điểm thay cho tuyến đường.
- [ ] Chia tuyến thành các đoạn/đoạn đường và tạo vùng tìm kiếm POI theo hành lang tuyến có cấu hình; ưu tiên các địa điểm gần tuyến, không mặc định mọi điểm gần về đường chim bay đều thuận tiện ghé thăm.
- [ ] Không giới hạn tri thức thuyết minh trong hành lang/bán kính gần tuyến: xây dựng lớp liên hệ theo địa lý, hành chính, lịch sử, văn hóa, kinh tế và chủ đề vùng; cho phép gợi ý một địa danh/câu chuyện ở xa tuyến (kể cả hàng chục hoặc hàng trăm km) nếu có quan hệ nội dung được nguồn chứng minh. Ví dụ xe đi QL1 vẫn có thể được gợi ý thuyết minh về Đường Hồ Chí Minh và dãy Trường Sơn như chủ đề liên hệ, nhưng phải ghi rõ đây không phải địa điểm xe đang đi qua.
- [ ] Ghép POI với xã/phường hiện hành và địa danh lịch sử; truy xuất lớp tri thức liên quan: địa lý tự nhiên, lịch sử địa phương, danh nhân, di tích, dân tộc học, kiến trúc, làng nghề, ẩm thực, lễ hội, cảnh quan và câu chuyện văn hóa.
- [ ] Xếp hạng điểm gợi ý theo độ lệch tuyến/thời gian đi vòng, tính xác thực, mức độ hấp dẫn theo nhóm khách, khả năng tiếp cận, giờ hoạt động đã xác minh, thời lượng tham quan và sự phù hợp với lịch trình.
- [ ] Phân biệt rõ: điểm nhìn thấy/được giới thiệu khi xe đi qua; điểm cần rẽ vào; điểm cần dừng tham quan; điểm có thể gợi ý tùy thời gian. Không khẳng định có thể nhìn thấy từ xe nếu chưa xác minh tầm nhìn.
- [ ] Mỗi gợi ý phải nêu tên, vị trí/đoạn tuyến, lý do đáng chú ý, độ lệch tuyến và thời gian đi vòng nếu routing có dữ liệu, thời lượng tham quan ước tính có căn cứ, tình trạng hoạt động/nguồn kiểm chứng và mức tin cậy.
- [ ] Tạo nội dung thuyết minh theo ngữ cảnh: bản ngắn 30–60 giây; bản tiêu chuẩn 2–3 phút; bản chuyên sâu; phiên bản cho khách gia đình/trẻ em/khách quốc tế khi có yêu cầu. Nội dung phải dễ nói, đúng địa danh, có mở–thân–kết và không biến truyền thuyết thành sự kiện lịch sử.
- [ ] Hỗ trợ HDV chọn điểm muốn đưa vào lịch trình, bỏ qua điểm không phù hợp, điều chỉnh thời lượng và tạo lại lời thuyết minh; AI không tự thay đổi lịch trình đã xác nhận.
- [ ] Mỗi đoạn thuyết minh cần có nguồn/căn cứ ở chế độ HDV; tách phần thông tin đã xác minh, giai thoại/truyền thuyết, nhận định và thông tin chưa chắc chắn. Không hiển thị log hoặc metadata kỹ thuật cho khách.
- [ ] Nếu thiếu tọa độ, tuyến đường, giờ hoạt động hoặc nguồn lịch sử thì nêu rõ giới hạn; không bịa khoảng cách, thời gian, vị trí, câu chuyện hay khả năng tiếp cận.
- [ ] Phân biệt tối thiểu bốn quan hệ tri thức: (a) nằm trên tuyến/đoạn tuyến; (b) thuộc địa phương hoặc vùng đang đi qua; (c) có liên hệ lịch sử-văn hóa-địa lý/chủ đề với vùng dù ở xa; (d) kiến thức mở rộng. Mỗi quan hệ phải có căn cứ phù hợp; không dùng khoảng cách đơn thuần để kết luận có liên hệ và không diễn đạt nội dung ở xa như thể xe đang đi ngang qua.
- [ ] Kiểm thử tuyến nhiều tỉnh/thành và nhiều ngày, bao gồm tuyến đi qua nhưng không dừng tại POI; kiểm tra không bỏ sót ngày/điểm, không gợi ý vòng xa vô lý, không trùng lặp và hoạt động tốt trên PC/mobile.

**Trạng thái:** REQUIREMENT ACCEPTED / SOURCE DISCOVERY STARTED / SOURCE INGESTION, ROUTE INTELLIGENCE AND NARRATION NOT YET IMPLEMENTED OR VERIFIED.

### 10.8. Vị trí hiển thị và trải nghiệm bài thuyết minh trong Hành Trình AI

Quyết định bổ sung của chủ dự án: bài thuyết minh, truyện dân gian và chuyện kể lịch sử phải được tích hợp trực tiếp vào Hành Trình AI theo từng chặng/địa phương; không tạo module độc lập làm phân tán thao tác hoặc thay thế chức năng hiện có.

- [ ] Hành Trình AI là điểm hiển thị trung tâm: mỗi hành trình có mục thuyết minh gắn với từng ngày, từng chặng và từng địa phương; nội dung liên kết với timeline, bản đồ, POI, thời tiết, cảnh báo và Plan B hiện có.
- [ ] Phân tích và chuẩn bị hành trình dựa trên tuyến/điểm đón/điểm đến/điểm dừng do HDV nhập, không phụ thuộc vị trí GPS hiện tại của HDV. HDV có thể ở Đà Nẵng để chuẩn bị trước tour đón khách tại Quảng Trị đi Hà Nội; định vị chỉ là ngữ cảnh bổ trợ khi HDV chủ động bật.
- [ ] Mỗi chặng có nhóm nội dung dễ nhận biết: (a) thuyết minh chính về địa phương/tuyến; (b) chuyện kể lịch sử; (c) truyện dân gian/truyền thuyết/giai thoại; (d) văn hóa, di sản và đời sống cộng đồng; (e) câu hỏi/gợi mở tương tác với khách.
- [ ] Phân biệt trực quan và bằng ngôn từ giữa sự kiện đã kiểm chứng, tư liệu/hồi ức, nhận định nghiên cứu, giai thoại và truyền thuyết; không để khách hiểu truyền thuyết là sự kiện lịch sử.
- [ ] Cung cấp các phiên bản lời kể: móc mở đầu 10–15 giây; bản nhanh 30–60 giây; bản tiêu chuẩn 2–3 phút; bản chuyên sâu 5–7 phút; có thể tạo cách dẫn dắt khác nhau nhưng không làm thay đổi dữ kiện nền tảng.
- [ ] Có gợi ý “Chuyện kể tiếp theo” theo vị trí/đoạn tuyến thực tế: phân biệt nội dung kể khi xe đi qua, nội dung chỉ phù hợp khi dừng, và nội dung cần HDV chủ động chọn; không giả định khách nhìn thấy địa điểm nếu chưa xác minh.
- [ ] Gợi ý chuyện kể theo cả tiến trình tuyến và mạch liên hệ tri thức vùng; không bắt buộc đối tượng thuyết minh phải nằm sát đường hoặc đúng vị trí GPS của HDV. Cho phép HDV chủ động chọn chuyện mở rộng ở xa tuyến, đồng thời hiển thị rõ mối liên hệ và vị trí thực tế.
- [ ] Xếp hạng câu chuyện theo mức liên quan địa phương/tuyến, độ tin cậy nguồn, phù hợp nhóm khách, thời lượng và khả năng kể tự nhiên; không xếp theo mức độ giật gân hoặc khai thác yếu tố nhạy cảm.
- [ ] HDV có thể mở bài, đổi phiên bản, rút gọn/kéo dài, yêu cầu cách dẫn khác, lưu yêu thích, chọn/bỏ gợi ý; AI không tự ý thay đổi lịch trình đã xác nhận hoặc tự phát nội dung nhạy cảm cho khách.
- [ ] Chế độ HDV hiển thị nguồn, loại tư liệu, mức xác minh, lưu ý biên tập và điểm còn tranh luận; giao diện dành cho khách chỉ hiển thị nội dung thuyết minh tự nhiên, không lộ log, trace, prompt hoặc metadata kỹ thuật.
- [ ] PC: giữ bố cục ba vùng đã chốt; vùng nội dung hành trình hiển thị timeline và bài thuyết minh theo chặng; vùng phân tích/hỗ trợ chứa nguồn, câu chuyện liên quan và gợi ý; vùng điều khiển giữ nhập tuyến/chọn chặng. Không tự redesign tổng thể.
- [ ] Mobile: bố cục một cột; bài thuyết minh truy cập được ngay từ chặng đang chọn; thao tác chọn chuyện, đổi thời lượng và xem nguồn rõ ràng, không che bản đồ hoặc các chức năng hiện có.
- [ ] Không tạo kho truyện hoặc engine thuyết minh song song: tái sử dụng Data Core, registry nguồn, pipeline candidate/review/publish, POI, routing và hội thoại Hành Trình AI hiện có; chỉ bổ sung schema/service/UI khi inventory chứng minh thiếu.
- [ ] Kiểm thử tích hợp: tuyến nhiều ngày/nhiều địa phương; xe đi qua không dừng; nhiều câu chuyện cùng một địa phương; dị bản; thiếu nguồn; nguồn mâu thuẫn; nội dung 54 dân tộc; lịch sử Việt Nam hiện đại; đổi phiên bản không làm sai dữ kiện; PC/mobile.
- [ ] Nghiệm thu bằng commit, test tự động, kết quả kiểm thử UI PC/mobile và mẫu nội dung được rà soát. Tài liệu/thiết kế không được tính là tính năng đã triển khai.

**Tài liệu tiêu chuẩn biên tập liên quan:** `docs/HDVIA_NARRATION_EDITORIAL_STANDARDS_2026-12-05.md`.

**Trạng thái:** REQUIREMENT ACCEPTED / ADDED TO PHASE 1 / UI PLACEMENT AND INTEGRATION NOT YET IMPLEMENTED OR VERIFIED. Không thay đổi release gates; PR #55 vẫn phải ở trạng thái chưa merge cho tới khi đạt đủ nghiệm thu.

### Cập nhật kiểm thử trên head release hiện tại — 05/12/2026 22:46 +07

- Đã xác minh branch release và PR #55 cùng trỏ tới head `c102e2584e547cc60dd2d861695750a07f97e166`; PR #55 vẫn OPEN/DRAFT, chưa merge.
- Trên đúng head này, Data Regression run `47537685210`: SUCCESS; các bước `Run focused regression tests`, `Validate pinned administrative reference snapshot` và `Run actual warehouse self-audit` đều SUCCESS.
- Championship QA run `47537685280`: SUCCESS.
- Vercel commit status: SUCCESS cho Preview deployment; đây không phải xác nhận Production.
- HDVIA 2.1 Self QA run `47537685233`: IN_PROGRESS tại lần kiểm tra 22:46 +07. Release contract, compile, 2.1 smoke, 100-itinerary matrix và weather/risk/route/Plan-B regression đều SUCCESS; bounded Vietnam tourism question stress matrix còn RUNNING; answer contract và release summary chưa chạy. Không tính Self QA là PASS.
- Không có migration, ghi DB, merge PR hoặc thay đổi Production trong lần rà soát này.
- Các cổng còn thiếu bằng chứng vẫn giữ nguyên: đối chiếu chính thức NSO và quan hệ lịch sử cũ/mới; read-only audit trên PostgreSQL persistent thực tế; migration dry-run trên snapshot có pre/post counts, backup/restore và rollback; browser smoke PC/mobile và pilot tuyến thực tế.

**Kết luận cập nhật:** CI Data Regression và Championship xanh trên head hiện tại; Self QA tổng thể chưa hoàn tất. Đợt 1 tiếp tục IN PROGRESS, không hạ tiêu chí nghiệm thu và không merge/deploy Production.

## 11. Quyết định hợp nhất phạm vi bổ sung và điều kiện đóng Đợt 1

**Quyết định của chủ dự án:** Toàn bộ hạng mục bổ sung tại Mục 10 (10.1–10.9), bao gồm kho dữ liệu hành chính cấp xã, lịch sử–văn hóa–địa lý, nguồn tư liệu, pipeline học tập có kiểm soát, phân tích tuyến, Story Intelligence và định vị chủ động phục vụ thời tiết/cảnh báo, được thực hiện trong cùng Đợt 1. Không tách thành một đợt độc lập và không chuyển các hạng mục đã cam kết sang Đợt 2 chỉ vì thay đổi cách tổ chức công việc.

### 11.1. Cách tổ chức thực hiện

- [ ] Gộp Mục 10 vào bảng theo dõi tổng thể của Đợt 1; mỗi hạng mục phải có đầu ra, phụ thuộc, bằng chứng, trạng thái và người/quy trình nghiệm thu.
- [ ] Rà soát toàn bộ luồng liên quan trước khi sửa: nguồn → acquisition → candidate/review → xác minh/phê duyệt → Data Core/DB → API/truy xuất → Hành Trình AI → PC/mobile → quan sát lỗi và rollback.
- [ ] Ưu tiên hoàn tất các phụ thuộc nền tảng trước: nguồn chính thức và quyền sử dụng; định danh/địa giới theo thời gian; schema/lineage; persistent DB; import idempotent; audit/version/rollback; sau đó mới mở rộng POI, lịch sử và thuyết minh.
- [ ] Tận dụng repo, Data Core, pipeline, PostgreSQL/Neon và các API hiện hữu. Không tạo kho/engine/crawler song song; không thêm dịch vụ trả phí nếu chưa có phân tích lợi ích–chi phí và chấp thuận.
- [ ] Thực hiện theo lô tích hợp có ý nghĩa, hạn chế commit nhỏ liên tục; sau mỗi lô chạy focused tests và regression liên quan, cuối Đợt 1 chạy full release gates.
- [ ] Không thay đổi UI đã duyệt ngoài phạm vi tích hợp cần thiết; giữ nguyên các chức năng Hành Trình AI, thời tiết, cảnh báo, bản đồ, tuyến, Plan B, POI và thuyết minh.
- [ ] Tích hợp định vị chủ động theo yêu cầu của HDV: lấy vị trí mới khi người dùng bấm cập nhật; đối chiếu tọa độ với ranh giới xã/phường có nguồn và phiên bản; chuyển kết quả sang thời tiết/cảnh báo; không theo dõi GPS liên tục, không dùng vị trí cũ như vị trí hiện tại và không phát sinh dịch vụ Google tính phí.
- [ ] Không dùng vị trí GPS hiện tại làm điều kiện để phân tích tuyến hoặc truy xuất thuyết minh; itinerary do HDV nhập là nguồn ngữ cảnh chính. Khi vị trí hiện tại khác điểm đón/tuyến dự kiến, phải giữ nguyên hành trình đã nhập và chỉ hiển thị hai ngữ cảnh riêng biệt.

### 10.9. Định vị chủ động phục vụ nghiệp vụ HDV (bổ sung vào Đợt 1)

**Mục tiêu:** HDVIA biết thiết bị/HDV đang ở khu vực nào để hỗ trợ nhận diện địa phương, thời tiết, cảnh báo và tri thức du lịch. Đây không phải hệ thống dẫn đường như Grab/Google Maps và không thay thế bác tài.

**Hiện trạng đã rà soát ở nhánh release:** `templates/base.html` đang gọi `navigator.geolocation.getCurrentPosition()` cho mục đích ngữ cảnh/ảnh nền tại các trang được bật; cấu hình `enableHighAccuracy: false`, `maximumAge: 3600000`, `timeout: 5000`. API `/api/v1/location-context` trong `app.py` tìm điểm đến gần nhất trong catalog, không phải phép xác định xã/phường bằng polygon. Chưa tìm thấy `watchPosition` trong các tệp đã rà soát. Vì vậy không được coi hiện trạng này là theo dõi GPS trực tiếp hoặc xác định địa giới hành chính chính xác.

**Phạm vi cần hoàn thiện:**
- [ ] Thêm thao tác rõ ràng **“Cập nhật vị trí hiện tại”** trong Hành Trình AI; chỉ xin quyền vị trí khi người dùng chủ động sử dụng chức năng, giải thích ngắn gọn mục đích trước khi xin quyền.
- [ ] Lấy một lần tọa độ mới qua Geolocation API; ưu tiên `enableHighAccuracy: true` khi thiết bị hỗ trợ, đặt timeout hợp lý và không tái sử dụng vị trí cache cũ để tuyên bố đó là vị trí hiện tại. Hiển thị thời điểm lấy, độ chính xác `accuracy` (mét) và trạng thái lấy vị trí.
- [ ] Không dùng `watchPosition`, không chạy nền và không gửi tọa độ định kỳ. Chỉ lấy lại vị trí khi HDV bấm cập nhật hoặc chủ động yêu cầu chức năng cần vị trí.
- [ ] Đối chiếu tọa độ với polygon ranh giới hành chính xã/phường/đặc khu có nguồn, mã định danh, phiên bản và hiệu lực thời gian. Không suy ra xã/phường chỉ bằng điểm đến gần nhất hoặc tâm xã.
- [ ] Nếu thiếu polygon, tọa độ có sai số lớn, nằm sát ranh giới hoặc nhiều vùng cùng phù hợp: trả trạng thái **chưa xác định chắc chắn** / **khu vực lân cận**, không tự gán xã/phường.
- [ ] Dùng tọa độ vừa lấy hoặc tọa độ đại diện có ghi rõ nguồn để truy vấn thời tiết/cảnh báo. Phân biệt “thời tiết tại vị trí thiết bị” với “dự báo đại diện cho xã/địa phương”; lưu timestamp, nguồn, freshness và độ tin cậy.
- [ ] Kết nối kết quả định vị với Hành Trình AI, thời tiết, cảnh báo và tri thức địa phương theo luồng hiện có; không tạo engine/kho dữ liệu song song và không làm mất các chức năng tuyến, bản đồ, POI, Plan B, thuyết minh.
- [ ] Xử lý rõ các trường hợp người dùng từ chối quyền, trình duyệt/thiết bị không hỗ trợ, GPS tắt, timeout, mất mạng, tọa độ ngoài vùng Việt Nam, dữ liệu địa giới thiếu hoặc API thời tiết lỗi.
- [ ] Tối thiểu hóa dữ liệu cá nhân: không lưu lịch sử tọa độ hoặc gửi tọa độ lên server nếu không cần cho tác vụ; nếu cần xử lý phía server thì chỉ gửi khi người dùng yêu cầu, dùng cho đúng mục đích và không lưu lâu hơn chính sách đã công bố.
- [ ] Không sử dụng Google Maps Platform hoặc API tính phí trong luồng mặc định; giữ cấu hình ngân sách Google bằng 0 đồng/tháng. Tận dụng dữ liệu địa giới và dịch vụ hiện có trong giới hạn điều khoản/quotas.

**Kiểm thử và nghiệm thu:**
- [ ] Kiểm thử trên iOS Safari và Android Chrome, PC browser có/không có thiết bị định vị; xác nhận hành vi xin quyền, từ chối quyền và cập nhật lại.
- [ ] Kiểm thử tọa độ trong nội bộ xã, sát ranh giới, ngoài polygon, sai số lớn và dữ liệu địa giới lịch sử/hiện hành; không kết luận sai xã/phường.
- [ ] Kiểm thử vị trí cache cũ, timeout, GPS không khả dụng, mất mạng, API lỗi và thời tiết thiếu dữ liệu; giao diện phải hiển thị trạng thái dễ hiểu, không lộ log kỹ thuật.
- [ ] Kiểm thử dữ liệu tọa độ đi xuyên suốt từ trình duyệt → API/đối chiếu địa giới → thời tiết/cảnh báo → Hành Trình AI; xác nhận không lưu tọa độ ngoài chủ đích và không có lời gọi Google tính phí.
- [ ] Chạy regression các luồng Hành Trình AI, bản đồ/tuyến tham khảo, POI, thời tiết, cảnh báo, Plan B và giao diện PC/mobile.

**Tiêu chí nghiệm thu:** vị trí chỉ được lấy khi HDV chủ động yêu cầu; tọa độ mới có timestamp/accuracy; xã/phường chỉ hiển thị khi phép đối chiếu địa giới đủ căn cứ; trường hợp không chắc chắn phải nói rõ; dữ liệu vị trí không bị theo dõi liên tục; không phát sinh phí Google; có commit SHA và bằng chứng test.

**Trạng thái:** REQUIREMENT ACCEPTED / ADDED TO PHASE 1 / IMPLEMENTATION AND ACCEPTANCE NOT YET VERIFIED. Đây là bổ sung phạm vi Đợt 1, không phải xác nhận tính năng đã hoàn thành.
 
### 10.10. Khám phá điểm du lịch từ lịch trình tour tham khảo và HDVIA tự nghiên cứu

- [ ] Lập danh mục 100 website doanh nghiệp lữ hành đã rà soát; chỉ đọc lịch trình tour công khai để phát hiện và ghi nhận tên POI/địa danh xuất hiện.
- [ ] Không sao chép nội dung giới thiệu, văn bản lịch trình, giá tour, ảnh, bản đồ, đánh giá hoặc nội dung tiếp thị vào HDVIA.
- [ ] Lưu URL nguồn, doanh nghiệp/domain, tên lịch trình, tên địa điểm được nhắc nguyên văn, ngữ cảnh tối thiểu, thời điểm thu thập và nguồn gốc trích xuất.
- [ ] Chuẩn hóa và khử trùng lặp tên nhưng giữ đơn vị hành chính, POI, tên lịch sử và các điểm trùng tên thành những thực thể riêng.
- [ ] Chỉ dùng tần suất xuất hiện trong lịch trình làm tín hiệu khám phá, không coi đó là xác minh hoặc xếp hạng phổ biến chính thức.
- [ ] HDVIA tự nghiên cứu từng candidate bằng nguồn chính thức/địa phương, ban quản lý di sản/vườn quốc gia, văn bản pháp lý, học thuật và nguồn mở đáng tin cậy; tự xây hồ sơ tri thức với chứng cứ theo từng nhận định.
- [ ] Chỉ liên kết POI với xã/phường hiện hành khi có địa chỉ chính thức, tọa độ/ranh giới xác minh hoặc chứng cứ có thẩm quyền; giữ nguyên trường hợp chưa rõ hoặc trải qua nhiều xã.
- [ ] Chạy thử nhóm website nhỏ, đo độ chính xác trích xuất, quyền truy cập và chi phí; sau đó mở rộng theo lô có giới hạn đến 100 domain.
- [ ] Bổ sung test cho xung đột tên xã/POI, không xác minh chỉ từ tour mention, giữ thực thể trùng tên khác địa bàn, chứng cứ độc lập và không sao chép nội dung lịch trình được bảo hộ.

Detailed design: `docs/TOUR_REFERENCE_DISCOVERY_SPEC.md`.


### 11.2. Phân biệt điều kiện đóng Đợt 1 và công việc mở rộng sau ra mắt

**Bắt buộc để đóng Đợt 1:**
- [ ] Tất cả lỗi nghiêm trọng và các release gates hiện hành được xử lý; Data Regression, Championship QA và HDVIA 2.1 Self QA hoàn tất PASS trên cùng head được đề nghị nghiệm thu.
- [ ] Có nguồn tham chiếu hành chính đại diện đã đối chiếu NSO/văn bản pháp lý; xác minh được 3.321 mã hiện hành hoặc công bố rõ phạm vi/ngoại lệ chưa thể đối chiếu. Quan hệ xã cũ → mới phải có căn cứ pháp lý, thể hiện được whole/partial/remainder/unresolved; không suy đoán.
- [ ] Có kiểm kê read-only trên persistent PostgreSQL thật, báo cáo counts, duplicate/natural keys, broken references, lineage, provenance và trạng thái dữ liệu.
- [ ] Có migration dry-run trên snapshot/fixture đại diện, pre/post counts, checksum, backup/restore và rollback đã thực thi thành công; không yêu cầu chạy migration Production để chứng minh.
- [ ] Có pipeline dữ liệu mẫu end-to-end candidate → review → approval → publish → retrieval, audit/version/rollback và quyền hạn; AI không thể tự nâng candidate thành VERIFIED/PUBLISHED.
- [ ] Có dữ liệu đại diện ở các miền hành chính, POI, lịch sử–văn hóa và tuyến; báo cáo coverage, nguồn, quyền sử dụng, chất lượng, freshness và các khoảng trống còn lại.
- [ ] Có kiểm thử hành trình nhiều ngày/nhiều địa phương, tuyến đi qua/đi vòng/dừng, nguồn thiếu/mâu thuẫn, thuyết minh nhiều độ dài, và hồi quy các chức năng cũ.
- [ ] Có browser smoke PC/mobile và ít nhất một pilot tuyến thực tế được đánh giá theo checklist; lỗi còn lại phải được phân loại và có phương án xử lý chấp nhận được.
- [ ] Có đánh giá chi phí/vận hành, giám sát, cảnh báo, khôi phục và kế hoạch rollback; không còn rủi ro nghiêm trọng chưa có phương án.

**Tiếp tục sau khi đóng Đợt 1 (không phải điều kiện chặn đóng đợt):**
- [ ] Mở rộng dần toàn bộ POI và nội dung chuyên sâu tới tất cả xã/phường/đặc khu theo thứ tự ưu tiên và khả năng xác minh nguồn.
- [ ] Mở rộng kho chuyện kể toàn quốc, dị bản dân gian, đa ngôn ngữ, audio và cá nhân hóa sâu.
- [ ] Tăng quy mô thu thập/QA và độ phủ nội dung theo dữ liệu sử dụng thực tế, trong quota và ngân sách đã duyệt.

### 11.3. Quy tắc chuyển sang Đợt 2

- [ ] Chỉ mở Đợt 2 khi có biên bản nghiệm thu Đợt 1, danh sách release gates PASS, báo cáo rủi ro còn lại được chấp nhận, và quyết định rõ phần mở rộng nào được chuyển tiếp.
- [ ] Không dùng việc đổi tên, chia lại milestone hoặc cập nhật tài liệu để tuyên bố Đợt 1 hoàn thành nếu các điều kiện kỹ thuật chưa có bằng chứng.
- [ ] PR #55 tiếp tục Draft; không merge và không triển khai Production trước khi chủ dự án duyệt kết quả nghiệm thu cuối.

**Trạng thái:** DECISION ACCEPTED / SCOPE CONSOLIDATED INTO PHASE 1 / IMPLEMENTATION AND ACCEPTANCE IN PROGRESS. Mục này là quyết định tổ chức và tiêu chí nghiệm thu, không phải bằng chứng các tính năng đã hoàn thành.


## 8. Đợt 1 — kết quả truy nguyên luồng Hành Trình AI (05/12/2026)

Phạm vi rà soát: `app.py`, `journey_engine/engine.py`, `api_adapters.py`, `public_apis.py`, `journey_data_fusion.py`, `data_core.py`, `data/warehouse/seed_v2.json`, `data/hanh_trinh_ai_coverage_manifest_2026.json`, `templates/journey.html`, `static/hdvia-journey-chat.js`.

### 8.1 Các nguyên nhân gốc đã xác minh

1. **Nghiên cứu sâu bị giới hạn cứng ở 2 địa điểm/hành trình:** `app.py::_destination_context_for_places` mặc định `HDVIA_SMART_KNOWLEDGE_MAX_PLACES=2`, giới hạn tối đa 8. Vì vậy hành trình dài không thể được nghiên cứu sâu đồng đều. `JourneyDataFusion` có giới hạn riêng mặc định 4 địa điểm. Đây là hai tầng giới hạn độc lập, cần hợp nhất chính sách ưu tiên/cache và ngân sách; không đơn giản tăng số để tránh tăng thời gian/chi phí.
2. **Thuyết minh hiện chỉ là câu mẫu:** `JourneyIntelligenceEngine.analyze` tạo `talking_points` dạng “Giới thiệu bối cảnh và điểm nổi bật của …”. Cả `templates/journey.html` và `static/hdvia-journey-chat.js` chỉ hiển thị danh sách này. Chưa có hợp đồng nội dung cho bài thuyết minh ngắn / 2–3 phút / chuyên sâu gắn với nguồn chứng cứ.
3. **Không thể xác định xã/phường thực sự đi qua bằng dữ liệu hiện tại:** `public_apis.route` gọi OSRM với `overview=false`, `steps=false`, nên không lấy hình học/polyline tuyến đường. `geo_temporal_intelligence` chỉ dùng hành lang gần đúng từ các điểm tọa độ. Muốn phân loại “đi qua” phải lấy tuyến hình học thật và giao cắt với polygon địa giới có phiên bản/thời hạn hiệu lực; nếu thiếu polygon thì chỉ được ghi “gần tuyến/ước tính”, không được kết luận “đi qua”.
4. **Dữ liệu cấp xã chưa được nạp:** `data/hanh_trinh_ai_coverage_manifest_2026.json` ghi rõ `commune_level_seeded_records=0`, trạng thái `REFERENCE_ONLY_AT_COMMUNE_LEVEL`. `seed_v2.json` hiện có bộ bản ghi hành chính cấp tỉnh/thành, không chứng minh có đủ 3.321 polygon cấp xã/phường/đặc khu.
5. **Luồng Data Core hiện liên kết điểm đến qua destination/admin ID:** `DataCoreBridge` lấy các bản ghi ACTIVE/PUBLISHED và liên kết theo `destination_id`; chưa thấy bằng chứng rằng luồng này truy vấn giao cắt tuyến với hình học đơn vị hành chính.
6. **CI hiện tại:** trên head `e55d019600f9ff1423571cdd19ad5fce9faf52b1`, Championship QA và Data Regression đã SUCCESS; Self QA run `47542028731` vẫn IN_PROGRESS. Các bước compile, smoke, 100 itinerary, weather/risk/route/Plan B đã PASS; stress matrix đang chạy, answer contract và summary chưa chạy xong.

### 8.2 Phương án xử lý tích hợp — không phát sinh dịch vụ tính phí mặc định

- Lấy OSRM route geometry ở định dạng GeoJSON/polyline trong cùng lần gọi routing hiện có; giữ distance/duration và cache, không gọi thêm dịch vụ tính phí. Thêm kiểm thử bảo đảm fallback không giả làm tuyến đường thật.
- Thiết kế lớp dữ liệu địa giới có mã đơn vị, tên hiện hành, alias/tên lịch sử, hiệu lực từ/đến, nguồn, license và polygon. Trước khi có polygon hợp lệ, UI/API phải phân biệt rõ “đi qua” với “gần tuyến/ước tính”.
- Chạy đối chiếu tuyến-polyline với polygon địa giới; trả về danh sách xã/phường theo thứ tự tuyến, chiều dài đoạn giao cắt và độ tin cậy. Không dùng tâm xã hoặc khoảng cách đường chim bay để kết luận xe đi qua.
- Hợp nhất hai giới hạn nghiên cứu thành một bộ điều phối: ưu tiên địa điểm trên tuyến và điểm HDV dự kiến dừng; cache-first; nghiên cứu theo nhóm miền kiến thức còn thiếu; giới hạn tổng request/thời gian; hiển thị rõ mục nào chưa có dữ liệu. Không tăng trần mặc định khi chưa đo chi phí và latency.
- Chuẩn hóa thuyết minh thành dữ liệu có cấu trúc: chủ đề, điểm/đoạn tuyến liên quan, phiên bản ngắn và 2–3 phút, dữ kiện có nguồn, mức tin cậy, nội dung cần HDV kiểm tra. Chỉ tạo bài dựa trên evidence; nếu không đủ chứng cứ phải báo thiếu, không tự bịa.
- Giữ toàn bộ nội dung trong Hành Trình AI hiện hữu; bổ sung phần hiển thị vào cùng timeline/chat PC và mobile, không tạo module mới.

### 8.3 Kiểm thử bắt buộc trước khi đánh dấu hoàn tất

- GPS hiện tại khác tuyến được nhập: kết quả vẫn phải phân tích đúng tuyến nhập.
- Tuyến có nhiều chặng/ngày, đổi chiều và điểm mới chưa có trong cache.
- OSRM geometry hợp lệ, geometry thiếu, provider timeout và fallback ước tính.
- Địa giới polygon có phiên bản; tuyến cắt qua, chỉ đi gần, chạm ranh, đi ngoài vùng dữ liệu; không được nhầm các trạng thái.
- Đối chiếu tên xã cũ/mới trước/sau thay đổi địa giới; không gộp sai hai đơn vị trùng tên.
- Thuyết minh ba mức độ dài, kiểm tra nguồn/citation, không có nguồn, dữ liệu mâu thuẫn và nội dung liên quan nhưng ở xa tuyến.
- Kiểm tra số lần gọi nghiên cứu sâu, cache hit, timeout, chi phí, và toàn bộ regression hiện có.
- Kiểm tra cùng một hợp đồng kết quả trên template và JavaScript chat, cả PC/mobile.

### 8.4 Trạng thái

- Đã hoàn tất truy nguyên và xác nhận các điểm nghẽn nêu trên bằng mã nguồn/manifest.
- **Chưa sửa code, chưa nạp polygon cấp xã, chưa tuyên bố đã xác định được xã đi qua, chưa hoàn tất thuyết minh chuyên sâu.**
- Bước kế tiếp: xác định provider/format polygon có license phù hợp và đường dẫn dữ liệu có thể kiểm chứng; sau đó triển khai route geometry + bộ phân loại địa giới + hợp đồng thuyết minh theo một thay đổi tích hợp, kèm regression. Không merge/Production.


### 8.5 Bước triển khai kỹ thuật đầu tiên — hình học tuyến đường

- Tài liệu OSRM chính thức xác nhận hỗ trợ geometry=geojson và overview=full trong chính Route API; không cần thêm request routing thứ hai. Tham chiếu: https://project-osrm.org/docs/v26.6.1/http.html.
- Thay đổi kỹ thuật: adapter yêu cầu geometry GeoJSON trong request OSRM hiện có; Journey Engine giữ geometry khi provider trả về LineString hợp lệ; nếu thiếu geometry thì đánh dấu GEOMETRY_UNAVAILABLE, nếu chỉ có ước tính thì ESTIMATE_ONLY.
- Bổ sung regression cho geometry hợp lệ và trường hợp provider thiếu geometry. Chưa kết luận xã/phường đi qua vì chưa có polygon địa giới hợp lệ.
- Không thay đổi khoảng cách/thời gian, không thêm API tính phí, không đổi UI và không triển khai Production.

### 10.10.1. Nền tảng ghi nhận quan sát tour — trạng thái lịch sử đã được siết lại

- [x] Có module `tour_reference_discovery.py` làm ranh giới nhận tên địa điểm dạng chuỗi và tạo observation `CANDIDATE_OBSERVATION / UNVERIFIED`.
- [x] Giới hạn tối đa 200 tên/trang; khử lặp tên chuẩn hóa trong cùng URL; giữ quan sát cùng tên ở URL khác.
- [ ] Chưa có extractor đọc trang tour; chưa có crawler; chưa có persistence observation trong kho dữ liệu.
- [ ] Không dùng các trường title, context, fingerprint hoặc snippet. Các tiêu chí cũ từng ghi nhận các trường này đã bị thay thế bởi quy tắc name-only ở mục 10.10.2.

Trạng thái: NAME-ONLY RECORD BUILDER IMPLEMENTED / TRANSIENT PAGE READER, PERSISTENCE AND PILOT NOT IMPLEMENTED.

### 10.10.2. Siết nguyên tắc chỉ lấy tên địa điểm — thay thế cách ghi nhận cũ

- [x] Bỏ hoàn toàn tiêu đề lịch trình, ngữ cảnh/trích đoạn, fingerprint nội dung và phương thức trích xuất khỏi bản ghi.
- [x] Hàm ghi nhận chỉ nhận danh sách chuỗi tên địa điểm; từ chối object/dictionary có thể chứa ngữ cảnh hoặc dữ liệu trang.
- [x] Bản ghi chỉ chứa tên gốc, tên chuẩn hóa và metadata truy nguyên do HDVIA tạo: mã công ty trong registry, domain/URL nguồn, thời điểm ghi nhận, phiên bản và trạng thái.
- [x] URL nguồn được giữ làm locator kiểm toán; loại query và fragment, không lưu tiêu đề hoặc nội dung trang.
- [ ] Chứng minh body trang không bị lưu, cache, log hoặc chuyển tiếp qua reader, middleware, proxy và telemetry; audit mã hiện tại mới xác định được các đường ghi nội dung cần tránh.
- [x] Rà soát bước đầu reader/middleware/cache trong mã nguồn: xác định `fetch_url` trả body, `candidate_from_web` đưa content vào LearningPipeline/warehouse, `_web_topic` giữ title/snippet/extract và self-healing có cache Smart Knowledge; không dùng các đường này cho tour. Chưa có bằng chứng đủ để kết luận proxy/hosting telemetry không ghi body.
- [ ] Tích hợp lưu bền vững quan sát tên-only vào kho hiện có; không tạo kho song song.
- [ ] Chọn và tích hợp extractor địa danh chạy nội bộ/được duyệt (hiện dependencies không có NER offline); test body chỉ tồn tại tạm thời và lỗi không lộ nội dung.
- [ ] Pilot đo độ chính xác nhận diện tên địa điểm; chỉ mở rộng lên 100 website khi đạt ngưỡng.

**Quy tắc bắt buộc:** website tour chỉ là tín hiệu phát hiện tên địa điểm. HDVIA tự nghiên cứu và tự viết mọi thông tin khác từ nguồn độc lập.


**Kết quả truy nguyên 06/12/2026:** `data_acquisition.fetch_url()` là primitive trả toàn bộ body cho caller; `candidate_from_web()` đưa title/text vào `LearningPipeline.ingest()` và API quản trị ghi record vào `warehouse_records`; `SmartKnowledgeAcquirer._web_topic()` lưu title/snippet/page_title/extract trong profile, có thể đi vào `smart_knowledge_cache.json`. Đây là các đường phải loại trừ hoàn toàn khỏi tham khảo tour. Chưa có NER offline trong dependencies và chưa xác minh telemetry hạ tầng; vì vậy chưa triển khai crawler/pilot, không được đánh dấu hoàn thành phần “chỉ lấy tên”.


### Hiệu chỉnh phạm vi triển khai — 06/12/2026

Phát hiện khi đối chiếu lại kế hoạch 14 mốc và 5 đợt: phần tự học đã phát sinh một miền nghiên cứu độc lập `RELIGION_BELIEF` và một workflow riêng `hdvia-autonomous-place-research.yml`. Đây là sai lệch về phạm vi/tổ chức, không phải thay đổi mục tiêu sản phẩm. Đã đưa về đúng hợp đồng ban đầu:

- Chỉ giữ 5 miền nội dung đã chốt trong pipeline hiện tại; provenance/xuất xứ là lớp bắt buộc xuyên suốt (tổng cộng 6 nhóm nghiệp vụ): `GEOGRAPHY`, `HISTORY`, `CULTURE`, `FESTIVAL`, `FOOD`; nội dung tôn giáo/tín ngưỡng là chủ đề con trong `CULTURE`/lịch sử/lễ hội, không phải miền thứ bảy.
- Loại chính sách xác minh và ánh xạ nguồn riêng cho `RELIGION_BELIEF`; giữ loại thực thể `RELIGIOUS_SITE` và các trường năng lực liên quan khi cần mô tả một địa điểm thờ tự.
- Xóa workflow nghiên cứu riêng; chuyển trigger nhánh release vào workflow học tập/đa phương tiện hiện có để tránh hai bộ lập lịch và hai pipeline chạy trùng.
- Hạ giới hạn hàng đợi từ 10.000 xuống 300 tác vụ mỗi chu kỳ; giới hạn thực thi hiện hữu 24 tác vụ/chu kỳ vẫn giữ nguyên.
- Cập nhật regression để khóa hợp đồng miền nghiên cứu, giữ nội dung tín ngưỡng trong CULTURE và không cho tái xuất hiện miền thứ bảy.

Commit hiệu chỉnh chính trên nhánh release: `8500d00eebe4d25be518a3b079758bb095b1b642`. Các commit thành phần trước đó: `1052c08a`, `cd53e68a`, `eb259fe0`, `f71272f5`, `aeb1a645`, `5489c7b6`, `dce34eaf`, `256e9970`, `dbfc1b43`, `417575b9`.

**Trạng thái nghiệm thu:** hiệu chỉnh mã và cấu hình đã được đẩy lên nhánh release; CI Data Regression đang chờ/chạy trên head mới. Chưa đánh dấu DONE cho kiểm thử end-to-end nghiên cứu, độ phủ dữ liệu, migration, backup/restore/rollback hoặc toàn bộ Đợt 1. PR #55 vẫn Draft; không merge, không Production. Tiếp tục Đợt 1 theo đúng thứ tự và tiêu chí nghiệm thu ban đầu.


### Bổ sung bằng chứng rà soát Đợt 1 — 06/12/2026

**Kiểm thử và Preview**
- Data Regression: `187 tests` — PASS (`Ran 187 tests in 3.682s; OK`) trên cây mã tại commit `8500d00e`.
- Preview ban đầu trả HTTP 500 trên mọi endpoint vì nhánh release chưa có khóa phiên riêng. Đã tạo `HDVIA_SECRET_KEY` dạng sensitive, chỉ target Preview và chỉ branch `release/hdvia-public-launch-2026-12-07`; không thay đổi biến Production. Redeploy `dpl_FphGC7JUDpub7UJfiaMDsg8vjKii` ở trạng thái READY.
- Kiểm tra thật sau redeploy: `/health` HTTP 200; `/api/v1/auth/persistence` HTTP 200 báo backend PostgreSQL/persistent; `/api/hdvia/intelligence/health` HTTP 200, đọc được 159 bản ghi health và các brain/layer ở trạng thái READY. Đây là bằng chứng kết nối/đọc thực tế, chưa phải kiểm thử ghi/backup/restore/rollback.

**Kiểm kê dữ liệu PostgreSQL qua API đọc công khai**
- Legacy collections: destinations 6; knowledge 145; guide_scripts 3; experiences 5; media 17.
- Liên kết Data Core trong phạm vi ba điểm thử Đà Nẵng – Hội An – Huế (hợp nhất ID, không cộng trùng): administrative 2; destinations 3; knowledge 3; experiences 2; weather_risk 2; journeys 0; market 2; lineage 14.
- Đây chỉ là kiểm kê phạm vi ba điểm thử, không phải tổng số toàn kho. Không được suy ra toàn bộ kho có đúng các số này.
- `seed_v2.json` hiện có 34 administrative records cấp tỉnh và không có 3.321 bản ghi cấp xã/phường/đặc khu. Schema administrative cũng chưa có trường quan hệ cha-con/định danh cấp và quan hệ kế thừa cũ-mới đầy đủ. Đây là nguyên nhân nền tảng khiến kho chưa thể đáp ứng bao phủ địa giới lịch sử đến cấp xã.

**Nguồn đối chiếu chính thức và chất lượng mapping**
- NSO có trang “Đối chiếu đơn vị hành chính” hiển thị 3.321 mục và bảng tên/mã xã hiện tại, đơn vị đối chiếu, nghị quyết, ngày hiệu lực, ghi chú: https://danhmuchanhchinh.nso.gov.vn/Doi_Chieu_Moi.aspx
- NSO có danh mục/mã số cấp xã theo Quyết định 19/2025/QĐ-TTg: https://www.nso.gov.vn/wp-content/uploads/2025/07/19_2025_qd-ttg_30062025-signed-6-143-da-nen.pdf
- Quốc hội xác nhận 3.321 đơn vị cấp xã sau sắp xếp, gồm 2.621 xã, 687 phường, 13 đặc khu: https://quochoi.vn/tintuc/Pages/tin-hoat-dong-cua-quoc-hoi.aspx?ItemID=98407
- Snapshot không chính thức đang dùng cho QA có 10.618 dòng mapping; 32 dòng thiếu mã xã cũ và 132 dòng có mô tả phạm vi không thuộc ba nhãn chuẩn. 132 dòng gồm mô tả phần còn lại sau sáp nhập, ghi chú thời điểm và ghi chú quản lý; 32 dòng có cả đối tượng khác cấp hoặc bản ghi chưa đủ định danh. Đây là các dòng cần phân loại/đối chiếu với NSO và nghị quyết gốc, không được tự động xem là lỗi dữ liệu đã xác định hoặc tự động nhập vào Production.
- Chưa tải/đối chiếu xong toàn bộ bảng Excel chính thức cũ-mới. Chưa có xác nhận đầy đủ cho 3.321 mã xã và lịch sử hình thành.

**Kết luận Đợt 1 tại thời điểm này:** Preview chạy được và PostgreSQL có thể đọc thật; regression 187 tests đạt. Tuy nhiên kho Data Core cấp xã, quan hệ lịch sử, đối chiếu toàn bộ legacy–8 Core, ghi/đọc kiểm thử an toàn, backup/restore/rollback và QA xuyên suốt 14 mốc vẫn chưa nghiệm thu. Đợt 1 tiếp tục IN_PROGRESS; PR #55 vẫn Draft, không merge và không Production.


### Cập nhật tiếp tục Đợt 1 — 06/12/2026 (đúng nhánh release)

**Phạm vi và nhánh làm việc**
- Đã đưa các thay đổi cần thiết về đúng nhánh release/hdvia-public-launch-2026-12-07, PR tích hợp #55. PR #55 vẫn Draft, chưa merge; không thay đổi Production.
- Head SHA tại lần cập nhật sổ: 76a8a58a25e2590fc053f3d682313b9f1221d9fd.
- Một nhánh thử riêng/PR #57 đã được tạo nhầm trong quá trình xử lý. Không dùng PR #57 làm nhánh nghiệm thu; phần thay đổi liên quan đã được chuyển chọn lọc sang nhánh release, giữ nguyên phần mã mới hơn ở nhánh release.

**Danh mục hành chính cấp xã — kết quả và chặn an toàn**
- Đã đưa danh mục tham chiếu 3.321 dòng vào vùng staging với đúng 5 trường: mã xã, tên, loại, mã tỉnh, tên tỉnh. Không đưa mô tả, dân số, diện tích, mã bưu chính, URL từng xã hoặc nội dung trang nguồn vào danh mục.
- Đã kiểm tra 3.321 mã là duy nhất; 242 nhóm tên trùng gồm 565 đơn vị. Tất cả nhóm tên trùng trong snapshot đều thuộc các tỉnh khác nhau; không xóa/gộp theo tên.
- Đã bổ sung phân giải tên xã theo tỉnh gợi ý; tên trùng không có tỉnh/mã tỉnh thì không tự đoán. Liên kết cha–con dùng mã định danh.
- Phát hiện cần xử lý trước khi nhập thật: snapshot CC BY 4.0 hiện có cơ cấu 2.599 xã, 709 phường, 13 đặc khu; trong khi nguồn Quốc hội công bố cơ cấu sau sắp xếp năm 2025 là 2.621 xã, 687 phường, 13 đặc khu. NSO hiện có trang đối chiếu hiển thị 3.321 mục và ngày danh mục 05/12/2026, nhưng chưa có đối chiếu từng dòng giữa snapshot và dữ liệu NSO hiện hành để xác định 22 trường hợp chênh lệch phân loại.
- Do đó đã đặt verification_status=PENDING_OFFICIAL_RECONCILIATION, cập nhật manifest về commune_level_seeded_records=0, và thêm cổng trong data_core.seed() để không nhập snapshot chưa xác minh vào runtime. Đây là chặn an toàn có chủ đích; không được báo 3.321 bản ghi đã nạp vào PostgreSQL/Production.
- Nguồn đối chiếu: NSO https://danhmuchanhchinh.nso.gov.vn/Doi_Chieu_Moi.aspx ; Quốc hội https://quochoi.vn/uybanphapluat/lapphap/Pages/home.aspx?ItemID=591 ; snapshot CC BY 4.0 https://diachiviet.com/du-lieu-mo/.

**Luồng Data Core và bootstrap**
- Đã bổ sung fallback dùng tài khoản ADMIN/SUPER_ADMIN đang hoạt động làm audit actor nếu thiếu biến cấu hình email quản trị; không tự tạo tài khoản có quyền cao. Nếu không có tài khoản quản trị hợp lệ, seed vẫn được trì hoãn an toàn.
- Đã bổ sung nhận diện đơn vị cấp xã trong DataCoreBridge, phân biệt tên trùng theo tỉnh, giữ mã cha và phân loại rõ phạm vi tri thức: direct_admin, parent_admin_context, destination_context, global_context. Tri thức tỉnh cha vẫn có thể truy xuất nhưng phải mang nhãn ngữ cảnh cấp tỉnh, không được trình bày như tri thức riêng của xã.
- Đã thêm regression khóa hành vi tên trùng, ngữ cảnh cha và chặn nhập snapshot chưa được xác minh.

**Bằng chứng CI trên cùng head SHA 76a8a58...**
- Data Regression run 47601579209: SUCCESS; 192 unittest PASS; 6 Data Core integration pytest PASS; bước kiểm tra snapshot tham chiếu PASS; self-audit PASS.
- Self-audit self_qa_engine.py v2.4.7: 10 verified knowledge records, 117 research memory records, 0 lỗi, 0 cảnh báo. Ledger kiểm tra 115 mục, 4 lần lặp có chủ đích/được ghi nhận, không có ID trùng.
- Championship QA run 47601579245: SUCCESS.
- Vercel Preview check: SUCCESS. Đây là Preview, không phải Production.
- Lưu ý: script validate_admin_reference.py hiện kiểm tra số dòng/mã và mapping nhưng chưa kiểm tra cơ cấu loại 2.599/709 so với nguồn NSO hiện hành; PASS của script không thay thế đối chiếu loại đơn vị từng dòng.

**Các cổng Đợt 1 còn mở**
1. Lấy/đối chiếu danh mục NSO hiện hành đủ 3.321 mã, xác định rõ chênh lệch phân loại và cập nhật snapshot names-only sau khi xác minh.
2. Hoàn tất đối chiếu toàn bộ 10.618 quan hệ xã cũ → xã mới; phân loại toàn bộ whole/partial/remainder/unresolved bằng căn cứ pháp lý, không suy đoán.
3. Kiểm toán read-only toàn bộ PostgreSQL persistent: counts, natural keys, duplicate IDs, broken references, lineage, provenance, trạng thái và phạm vi dữ liệu.
4. Hoàn tất đối chiếu Legacy 5 kho với 8 kho Core trên toàn bộ dữ liệu; không chỉ dựa vào mẫu 3 điểm đến.
5. Migration dry-run trên snapshot/fixture, pre/post counts, checksum, backup/restore và rollback thực thi thành công.
6. Pipeline candidate → review → approval → publish → retrieval có audit/version/rollback và phân quyền; không tự nâng candidate thành VERIFIED/PUBLISHED.
7. Full HDVIA 2.1 Self QA trên đúng head mới nhất; browser smoke PC/mobile và pilot tuyến thực tế; đánh giá chi phí, giám sát và khôi phục.

**Trạng thái:** Đợt 1 tiếp tục IN_PROGRESS. Data Regression và Championship QA xanh trên cùng head; danh mục cấp xã vẫn chưa seed runtime do cần xác minh NSO; PostgreSQL audit toàn kho, đối chiếu địa giới, migration/backup/rollback và PC/mobile pilot chưa nghiệm thu. Không chuyển Đợt 2, không bỏ Draft, không merge và không triển khai Production.


### Bổ sung bằng chứng PostgreSQL và xử lý trùng — 06/12/2026

**Audit read-only trên Preview đang dùng PostgreSQL**
- Đã thêm endpoint chỉ đọc /api/v1/data-core/audit, chỉ trả tổng số và nhóm lỗi; không trả nội dung tài khoản, không ghi dữ liệu.
- Backend xác nhận postgres/persistent=true; có audit actor ADMIN/SUPER_ADMIN đang hoạt động.
- Số bản ghi Core hợp lệ đang hoạt động: administrative 34; destinations 3; experiences 2; journeys 1; knowledge 147; lineage 190; market 2; weather_risk 2. Cấp xã vẫn là 0.
- 9 dòng không có Core ID được phân loại lại đúng là dữ liệu tương thích Legacy: 3 destinations (slug), 3 experiences (title), 3 knowledge (title). Không xóa chúng và không tính nhầm thành bản ghi Core lỗi.
- Lỗi thật còn lại: 17 nhóm knowledge trùng ID và 16 nhóm lineage trùng ID. 17 nhóm knowledge đều có một nội dung thống nhất; khác nhau ở liên kết admin_id (riêng Huế còn khác destination_id), một bản cũ chưa gắn liên kết và một bản đã gắn. 16 nhóm lineage có payload giống hệt nhau. Không có broken reference; không thiếu lineage.
- Đã xác nhận context API cho ba điểm đến chạy được: Đà Nẵng 1 hành chính/1 điểm đến/4 tri thức/10 lineage; Hội An 1/1/4/8; Huế 1/1/7/9. Sau khi đi qua DataCoreBridge mới, context Huế không còn lặp knowledge_id hoặc lineage_id.

**Sửa luồng, chưa sửa dữ liệu DB**
- Đã thêm khóa giao dịch PostgreSQL advisory lock để tuần tự hóa bootstrap, ngăn các instance Vercel khởi động đồng thời cùng chèn một stable ID. SQLite dùng BEGIN IMMEDIATE; đã bỏ commit giữa chừng trong khối seed để giữ tính nguyên tử.
- DataCoreBridge giờ bỏ qua các dòng Legacy không có Core ID; chỉ gộp trùng trong bộ nhớ khi mọi trường có giá trị đều nhất quán. Nếu trùng nhưng nội dung xung đột thì giữ nguyên để kiểm tra, không tự chọn.
- Hai API context đã chuyển qua DataCoreBridge để dùng cùng quy tắc làm sạch khi truy xuất. Audit vẫn đọc dữ liệu gốc và tiếp tục báo 33 nhóm trùng để không che khuất lỗi DB.
- Chưa xóa/gộp 33 nhóm trùng trong PostgreSQL. Vercel Preview và Production cùng dùng các biến kết nối Neon có target Preview + Production; vì vậy mọi thao tác ghi từ Preview có thể tác động DB Production. Không chạy migration/repair trực tiếp trước khi có DB staging riêng và backup/restore đã kiểm chứng.

**CI trên head SHA c1d05e3dac0bb29c7139d50e9ff01f5816ffc825**
- Data Regression run 47602520551: SUCCESS; 192 unittest PASS, 8 pytest PASS; snapshot validator PASS; self-audit PASS.
- Self-audit v2.4.7: 10 verified knowledge, 117 research memory, 0 failure, 0 warning.
- Championship QA run 47602520549: SUCCESS.
- Vercel Preview deployment: READY; chưa phải Production. PR #55 vẫn Draft, chưa merge.

**Trạng thái Đợt 1:** IN_PROGRESS. Đã có audit thật và khóa bootstrap; còn phải chuẩn hóa/khôi phục 33 nhóm trùng bằng migration có backup trên staging, đối chiếu 3.321 đơn vị với NSO hiện hành, audit 10.618 mapping cũ→mới, kiểm tra toàn bộ Legacy/Core, dry-run/backup/restore/rollback, và chạy full 2.1 Self QA + browser smoke PC/mobile. Không chuyển Đợt 2.


### Bổ sung kiểm toán quan hệ xã cũ → xã mới — 06/12/2026

- Snapshot tham chiếu có 10.618 dòng, 10.031 mã xã cũ khác nhau; 0 dòng trùng hoàn toàn, 0 đích mã xã mới không tồn tại, 0 lệch mã tỉnh giữa nguồn và Core ở lần kiểm tra này.
- Phân loại phạm vi: 9.576 toàn bộ; 780 một phần; 130 phần còn lại; 110 phần còn lại kèm tên các đơn vị nhận; 19 ghi chú thời điểm; 1 ghi chú quản lý hành chính; 2 ghi chú địa lý.
- Có 463 mã xã cũ đi tới nhiều mã xã mới, tổng 1.018 dòng trong các nhóm một-nhiều; một mã cũ có tối đa 5 đích mới. Đây là quan hệ hợp lệ cần giữ, không được ép thành một-một.
- 32 dòng không có mã xã cũ: 10 dòng phạm vi toàn bộ, 19 dòng ghi mốc thời điểm, 2 dòng phạm vi một phần, 1 dòng ghi chú quản lý. Giữ ở trạng thái tham chiếu theo tên/phạm vi, không tự sinh mã cũ.
- 132 ghi chú phạm vi không thuộc ba nhãn chuẩn đã được phân loại thành 110 REMAINDER_WITH_TARGETS, 19 TEMPORAL_REFERENCE, 1 ADMINISTRATIVE_NOTE, 2 GEOGRAPHIC_NOTE; vẫn cần đối chiếu pháp lý từng dòng trước khi dùng làm quan hệ đã xác minh.
- Đã cập nhật validate_admin_reference.py để báo rõ nhóm phạm vi, nhóm thiếu mã cũ và quan hệ một-nhiều. Candidate builder giờ chỉ giữ mã, tên, loại, tỉnh và phạm vi quan hệ; loại bỏ mã bưu chính, diện tích, dân số, URL trang và trường ngoài phạm vi.
- CI mới nhất: Data Regression run 47602822022 SUCCESS; 194 unittest PASS, 8 pytest PASS; snapshot validator PASS; self-audit 0 lỗi/0 cảnh báo. Championship QA run 47602822058 SUCCESS.
- Đây mới là phân loại snapshot CC BY 4.0, chưa phải xác nhận pháp lý chính thức; 10.618 dòng vẫn phải đối chiếu nguồn NSO/văn bản có hiệu lực trước khi publish.

**Trạng thái:** Đợt 1 vẫn IN_PROGRESS. Đã có phân loại đủ 10.618 quan hệ và khóa kiểm thử; chưa xác minh pháp lý 132 ghi chú phạm vi và 32 dòng thiếu mã cũ; chưa xử lý 33 nhóm ID trùng trong DB; danh mục xã chưa nạp; migration/backup/restore trên staging và full 2.1 + PC/mobile pilot vẫn còn.


### Rà soát nguyên nhân gốc luồng tham chiếu tour — 06/12/2026

**Phát hiện từ mã nguồn trên nhánh release**
- `app.py:init_db()` gọi `ensure_tour_reference_schema(c)`; hàm này tạo bảng `tour_reference_observations` trong PostgreSQL/SQLite. Đây là bảng lưu trữ chuyên biệt, không phải vùng candidate/governance dùng chung của Data Core/warehouse.
- Endpoint quản trị `/api/v1/tour-reference/collect` gọi `collect_names_from_reference_page()`; hàm này gọi `fetch_url()` để nhận toàn bộ HTML vào bộ nhớ rồi mới trích tên. Sau đó tên được ghi vào bảng chuyên biệt. Endpoint ingest khác cũng ghi thẳng vào cùng bảng.
- Các test hiện có chứng minh payload quan sát chỉ chứa tên và metadata HDVIA, không chứa nội dung trang; nhưng chưa chứng minh reverse proxy, hosting telemetry, exception reporting và log hạ tầng không lưu request/response body.
- `candidate_from_web()` và `SmartKnowledgeAcquirer._web_topic()` là hai luồng khác: chúng chủ động trích title/snippet/extract và ghi nội dung vào candidate/cache. Không được dùng chúng cho nguồn tham chiếu tour 10.10.
- Tài liệu `TOUR_REFERENCE_DISCOVERY_SPEC.md` hiện mô tả bảng quan sát chuyên biệt, trong khi chỉ đạo triển khai mới hơn yêu cầu tái sử dụng kho/pipeline hiện hữu, không tạo kho riêng. Đây là xung đột thiết kế cần chuẩn hóa trước khi viết tiếp; không được tự chọn một kiến trúc trái sổ công việc.
- Chưa có registry được duyệt đủ 100 domain, chưa có crawler bounded, chưa có xác minh robots/điều khoản theo từng domain, chưa có pilot và chưa có bằng chứng body không rời khỏi vùng xử lý tạm thời.

**Kết luận và hành động an toàn**
1. Đánh dấu crawler/pilot 100 domain là BLOCKED; không gọi endpoint collect và không mở rộng ghi dữ liệu.
2. Trước khi sửa code, thống nhất observation lifecycle với kiến trúc hiện hữu: dùng đúng vùng candidate/lineage hiện có, phân quyền review/approval, audit/version/rollback; không thêm bảng/kho thứ hai.
3. Rà soát và test toàn tuyến logging/cache/proxy/telemetry. Nếu không chứng minh được body không bị lưu, không bật fetcher; ưu tiên extractor chỉ nhận nội dung do môi trường kiểm thử cung cấp hoặc nguồn có feed/structured data phù hợp.
4. Tách luồng tham chiếu tour khỏi `candidate_from_web()` và `SmartKnowledgeAcquirer._web_topic()` bằng test kiến trúc cấm gọi/cấm chuyển tiếp nội dung.
5. Chỉ sau khi có kiến trúc đã duyệt và kiểm thử bảo mật mới triển khai pilot nhỏ; sau pilot mới mở rộng đến 100 domain.

**Trạng thái:** Đã xác định được điểm tạo kho riêng và các đường code có nguy cơ đưa nội dung trang vào candidate/cache. Chưa sửa runtime, chưa ghi thêm observation, chưa chạy crawler. Đợt 1 vẫn IN_PROGRESS; PR #55 tiếp tục Draft, không merge, không Production.


### Cập nhật triển khai phương án an toàn cho tour-reference — 06/12/2026

- Đã bỏ lời gọi khởi tạo bảng riêng `tour_reference_observations` khỏi `app.py:init_db()`; module `tour_reference_store.py` không còn tạo schema/bảng riêng.
- Quan sát tên địa điểm hiện được ghi vào `warehouse_records` hiện hữu dưới loại `tour_reference_observations`, trạng thái `CANDIDATE`, có `created_by`, timestamp và metadata nguồn do HDVIA tạo. Việc ghi dùng ID quan sát ổn định để chống ghi lặp; không thêm cột hoặc index mới. **Đây mới là vùng lưu candidate dùng chung, chưa phải tích hợp vào pipeline duyệt/phê duyệt/xuất bản:** `warehouse.py` chỉ chấp nhận 5 collection chuẩn (`destinations`, `knowledge`, `guide_scripts`, `experiences`, `media`), còn loại `tour_reference_observations` không nằm trong allowlist và chưa có route review/publish tương ứng. Không được coi candidate này là đã duyệt hoặc cho Data Core truy xuất.
- Endpoint nhận danh sách tên-only tiếp tục yêu cầu ADMIN/SUPER_ADMIN và nay gắn actor ID. Endpoint thu thập trực tiếp trang nguồn trả trạng thái 410 DISABLED_PENDING_SAFETY_REVIEW; không còn gọi fetcher từ đường API.
- Đã gỡ hàm thu thập mạng khỏi module extractor; extractor chỉ còn chức năng đối chiếu nội dung đầu vào trong bộ nhớ với danh sách tên chuẩn và trả về tên khớp. Không tự truy cập mạng.
- Bảng riêng cũ, nếu tồn tại trong DB, được giữ nguyên không đọc/ghi/xóa; chưa chạy migration hoặc cleanup. Đây là lựa chọn không phá hủy dữ liệu.
- Đã cập nhật test để xác nhận không tạo bảng riêng, chỉ chấp nhận chuỗi tên, chống ghi lặp và không đưa nội dung trang vào payload.
- Giới hạn còn phải xử lý: chưa có quy trình review/approval/publish cho loại candidate này; chưa có bằng chứng generic pipeline chấp nhận loại record mới. Workflow `HDVIA Championship QA` trên head `170941363f89755cea90950eeb06765a2aceaec8` đã SUCCESS, nhưng chưa có bằng chứng `Data Regression` hoặc `2.1 Self QA` trên cùng head. Chưa kiểm tra log/telemetry ở hạ tầng. Do đó chưa bật crawler, chưa chạy pilot 100 domain, chưa cho candidate vào truy xuất, chưa đánh dấu gói này DONE.
- Các thay đổi runtime chỉ ở nhánh release/PR #55; không deploy Production. PR vẫn Draft.

**Commits triển khai:** `5d53e0b5`, `a05b903f`, `b15f7b78`, `30e974d7`, `84760e4e`, `f1e7ae2a`, `9be7582b`, `019fd75f`.


### Quyết định thiết kế an toàn cho vòng đời candidate tham chiếu tour — 06/12/2026

- Đã rà soát schema Core: `destinations` bắt buộc destination_id, slug, name, admin_id, province_code, type và overview. Một quan sát tên-only không đủ dữ kiện để tạo destination mới; không được điền giả các trường còn thiếu.
- Chốt quy tắc: observation chỉ là tín hiệu phát hiện tên. Khi có công cụ duyệt, chỉ cho phép ghép với entity destination/admin đã tồn tại nếu khớp duy nhất; 0 hoặc nhiều kết quả phải giữ UNRESOLVED. Không tự tạo entity, không thêm overview/tọa độ/tri thức từ trang tour.
- Duyệt ghép phải là thao tác người có quyền, ghi actor/thời gian/lý do/phiên bản và tạo lineage bổ sung trong cùng transaction. Observation gốc giữ nguyên lịch sử candidate; không tin trạng thái do client gửi.
- Chỉ lineage được duyệt mới có thể ACTIVE/PUBLISHED. Candidate không được DataCoreBridge, API kho dữ liệu hay Hành Trình AI truy xuất trước khi được duyệt và liên kết hợp lệ.
- source_company_id phải khớp registry domain đã duyệt; hiện chưa có bằng chứng registry 100 domain được xác minh. Cần chặn URL ngoài registry/redirect ngoài miền, bỏ query/fragment và từ chối URL chứa thông tin đăng nhập.
- Đã ghi quy tắc vào `docs/TOUR_REFERENCE_DISCOVERY_SPEC.md`, commit `c968ace6a3a2038e5038552259b4aa353e86814e`.
- Đây là quyết định thiết kế/tài liệu, **chưa phải runtime implementation**. Chưa có route duyệt, registry nguồn được xác minh, lineage promotion hay test end-to-end; crawler tiếp tục DISABLED và candidate không được publish.

**Bước kế tiếp:** thiết kế route quản trị duyệt ghép theo đúng schema hiện tại, kiểm tra transaction/audit/permissions bằng DB test cô lập; sau đó mới triển khai nếu mọi điều kiện có thể được kiểm chứng mà không sửa Production.


### Bộ phân giải gợi ý ghép tên-only, không tự duyệt — 06/12/2026

- Thêm `tour_reference_review.py`: chuẩn hóa dấu/alias và chỉ tìm khớp chính xác trên destination/admin có trạng thái ACTIVE/PUBLISHED. Không fuzzy-match, không tạo entity, không sửa DB, không phê duyệt và không publish.
- Nếu có đúng một ID khớp, kết quả chỉ là `SUGGESTED_UNIQUE_MATCH` để người quản trị xem xét; nếu 0 hoặc nhiều ID (kể cả cùng tên khác tỉnh hoặc trùng giữa destination/admin), kết quả `UNRESOLVED` kèm lý do và danh sách match.
- Thêm 5 test cho alias không dấu, tên trùng hai tỉnh, loại candidate khỏi tập match, không fuzzy-match và tên rỗng.
- Commits: `b3a0e2e3144e564b6ed8de9cafbf60c8debe6d8e` (module), `8a4d35df0f60ae6404517c57751481136fc8d6b0` (tests).
- **Giới hạn:** module chưa được nối vào route/UI; chưa có domain registry 100 công ty được xác minh; chưa có thao tác duyệt/ghi lineage nguyên tử; chưa chạy CI trên head này. Do đó đây là bước nền an toàn, chưa phải workflow phê duyệt hoàn chỉnh. Candidate vẫn không được truy xuất/publish; crawler tiếp tục tắt.


### API xem trước ghép candidate chỉ đọc — 06/12/2026

- Thêm `GET /api/v1/tour-reference/review-preview`, chỉ ADMIN/SUPER_ADMIN; giới hạn tối đa 200 quan sát mỗi lượt. API lấy dữ liệu Core ACTIVE/PUBLISHED và trả gợi ý khớp chính xác từ `tour_reference_review.py`.
- API chỉ xem trước: không thay đổi candidate, không tạo destination/admin, không ghi lineage, không phê duyệt, không publish. Mỗi dòng gắn `PENDING_HUMAN_REVIEW`, `publishable=false`; nguồn gắn `UNVERIFIED_REGISTRY_NOT_IMPLEMENTED` do chưa có danh mục domain đã xác minh.
- Sửa ánh xạ đúng trường `observed_place_name` của observation schema.
- Commits: `5aba4cfb83cb8eae6ad5551a927a62aaf90b2c5d` (API preview), `bb69243d4af3eaee9fc314b088f5caaad9e68248` (đọc đúng trường tên).
- **Chưa nghiệm thu:** chưa có kiểm thử tích hợp endpoint/role/DB, chưa chạy CI trên head mới; chưa có route duyệt quyết định, ghi lineage nguyên tử, registry nguồn, audit trail hoặc rollback. Không mở crawler và không coi candidate là dữ liệu dùng được của AI.


### Khóa intake khi chưa xác minh nguồn và giữ candidate không xuất bản — 06/12/2026

- Đã khóa `POST /api/v1/tour-reference/observations` bằng HTTP 410 `DISABLED_PENDING_SOURCE_REGISTRY`. Lý do: API trước đó cho phép ADMIN truyền `source_company_id`/URL tùy ý; chưa có registry xác minh domain nên provenance có thể bị giả mạo. Chỉ mở lại khi registry và kiểm tra domain/redirect/ID được triển khai, có test.
- `list_name_observations()` chỉ đọc trạng thái CANDIDATE/DRAFT; không đọc ACTIVE/PUBLISHED để tránh candidate bị xem như dữ liệu đã duyệt. API preview vẫn read-only và đánh dấu `publishable=false`.
- Thêm regression test xác nhận observation PUBLISHED không xuất hiện trong danh sách candidate.
- Commits: `56a6a3e87d228eaa731c227d79102775f26d54eb` (khóa intake), `ef43fd873fb9ca0b3d534d1a409eb303477d57d7` (lọc trạng thái), `44c0b4a036e62e9c9b17e0b9f5214e12b5845607` (test).
- Chưa chạy CI trên head mới; chưa thay đổi dữ liệu hiện có, chưa mở crawler, chưa có thao tác approve/publish. Đây là biện pháp fail-closed để bảo vệ chất lượng nguồn trong khi hoàn thiện review workflow.


### Chặn nạp candidate chưa có registry và khóa trạng thái xuất bản — 06/12/2026 (bổ sung)

- Đã fail-closed endpoint POST quan sát: ADMIN/SUPER_ADMIN nhận HTTP 410 `DISABLED_PENDING_SOURCE_REGISTRY` cho tới khi có registry domain công ty đã xác minh. Không chấp nhận provenance do người gọi tự khai báo trong giai đoạn này.
- Danh sách quan sát chỉ lấy trạng thái CANDIDATE/DRAFT; trạng thái ACTIVE/PUBLISHED không được trộn vào hàng chờ xem xét.
- Thêm test bảo đảm bản ghi quan sát đã PUBLISHED không xuất hiện trong danh sách candidate.
- Commits: `56a6a3e87d228eaa731c227d79102775f26d54eb`, `ef43fd873fb9ca0b3d534d1a409eb303477d57d7`, `44c0b4a036e62e9c9b17e0b9f5214e12b5845607`.
- Kiểm thử CI chưa được kích hoạt/xác nhận ở head mới; giữ PR #55 Draft và không đụng Production. Tiếp theo: viết test endpoint phân quyền + trạng thái 410 và kiểm thử API preview trên fixture DB, rồi mới thiết kế transaction approve/lineage.


### Rà soát chất lượng preview và kiểm thử phân giải tên — 06/12/2026

- Bổ sung test phân giải tên: trùng tên giữa hai miền destination/administrative vẫn là AMBIGUOUS; bỏ qua record lỗi/thiếu ID để không tạo kết quả khớp giả.
- Sửa vòng đời kết nối DB của API `review-preview`: đóng kết nối đọc candidate trước khi DataCoreBridge mở kết nối Core riêng; bảo đảm finally đóng kết nối nếu có lỗi. API tiếp tục chỉ đọc, không duyệt/publish.
- Commits: `be4cb962f5d60daafa38a641c4364b57859d53e4`, `3dadc7070c9402f8ecb2b5f168c14020ac0e8cb7`.
- Chưa có CI run trên head hiện tại; các test mới chỉ được thêm vào repo, chưa được thực thi tại đây. Tiếp tục: kiểm thử endpoint với fixture Flask/SQLite và quyền ADMIN/USER trước khi viết route quyết định duyệt.


### Chỉnh cấu trúc bộ test resolver — 06/12/2026

- Rà soát phát hiện hai test bổ sung trước đó nằm ngoài lớp `unittest.TestCase` do vị trí `unittest.main()`; đã đưa chúng vào đúng lớp để chạy đồng nhất cùng bộ test.
- Bộ `TourReferenceReviewTests` hiện có 7 test case, bao gồm trùng tên xuyên miền và bản ghi lỗi/thiếu ID.
- Commit: `4ef2cb34769937cd55e2acc19f75400fddb04318`.
- GitHub Actions được kích hoạt: Data Regression và Championship QA đang chạy tại thời điểm ghi nhận; chưa có kết luận PASS/FAIL.


### Kết quả chạy lại sau khi sửa lỗi cấu trúc test — 06/12/2026

- Truy nguyên log Data Regression run #394: lỗi import test do `IndentationError` tại `tests/test_tour_reference_review.py`; các test bổ sung bị đặt sai mức thụt lề.
- Đã đưa cả hai test vào đúng lớp `TourReferenceReviewTests` trong commit `4ef2cb34769937cd55e2acc19f75400fddb04318`.
- Chạy lại trên commit này: **HDVIA Data Regression Tests #395 SUCCESS** và **HDVIA Championship QA #488 SUCCESS**.
- Kết quả này xác nhận hai workflow trên đúng commit `4ef2cb3`; chưa thay thế các cổng kiểm thử còn lại của Phase 1 (2.1 Self QA, migration/backup/restore/rollback, PostgreSQL audit, route pilot, PC/mobile).


### Rà soát vòng đời kết nối API quan sát — 06/12/2026

- Kiểm tra toàn luồng read-only: route `/api/v1/tour-reference/observations` đã đóng kết nối khi thành công nhưng không có `finally`; lỗi truy vấn có thể làm rò kết nối.
- Đã thêm đóng kết nối trong `finally`, phản hồi lỗi 500 an toàn và log nội bộ; không thay đổi quyền, dữ liệu hay khả năng publish.
- Commit code: `f6b1731bbd48c72c1eed21e8801406a35e15e706`.
- Cần chạy lại Data Regression/Championship QA trên commit code và kiểm thử HTTP với các vai trò USER/ADMIN. Chưa xác nhận runtime test tại thời điểm ghi nhận.


### Rà soát tiếp các cổng 2.1 Self QA và PostgreSQL — 06/12/2026

- Đối chiếu lại bằng chứng trong mục 2 và 6.4 của sổ: 2.1 Self QA từng SUCCESS trên head cũ `e3e7875...` / code head `fa7b2b7...`; không được suy rộng thành PASS trên head hiện tại `55b165ab6c17e3a33f3fed9414b5906c6018e49e`.
- Trên head hiện tại, workflow quan sát được là Championship QA #492 SUCCESS. Data Regression #396 và Championship QA #491 đã SUCCESS trên code commit `f6b1731bbd48c72c1eed21e8801406a35e15e706`; commit sau đó chỉ cập nhật tài liệu nghiệm thu.
- Kiểm tra lại `persistent_db.py` và bằng chứng audit: code ưu tiên biến Neon, nhưng không đọc secret; tài liệu vẫn xác nhận chưa có truy vấn read-only đã xác thực/đối soát số liệu trên PostgreSQL thực tế. Vì vậy DB audit vẫn NOT VERIFIED.
- Không chạy migration, không tạo backup giả định, không thực hiện restore/rollback trên Production. Các việc này cần snapshot/backup được xác định rõ và môi trường an toàn để kiểm thử.
- Rà soát quyền API tour-reference: các endpoint danh sách/xem trước/nạp đều yêu cầu đăng nhập và ADMIN/SUPER_ADMIN; intake/collector trả 410 fail-closed; preview chỉ trả đề xuất `publishable=false`. Endpoint danh sách vừa được bổ sung `finally` để đóng kết nối. Tuy nhiên chưa có HTTP integration tests với USER/ADMIN/anonymous trên app fixture, nên kiểm tra quyền ở mức đọc code, chưa phải runtime verification.
- Trạng thái Đợt 1 giữ nguyên IN PROGRESS; không merge PR #55 và không triển khai Production.


### Sửa lệch cấu hình 2.1 Self QA và chính sách nguồn POI — 06/12/2026

- Root cause: workflow `.github/workflows/hdvia-2-0-self-qa.yml` chỉ lắng nghe push/PR vào `main`; PR #55 nhắm nhánh release nên 2.1 Self QA không tự chạy trên release head, dù workflow có lịch schedule/dispatch.
- Đã thêm nhánh `release/hdvia-public-launch-2026-12-07` vào cả push và pull_request trigger; commit `987630d146252d736887a75e54911ab3e618b921`.
- Root cause policy drift: source `khamphadisan` trong registry vẫn khai báo `ingest_mode=metadata_and_compact_summary` và data_types editorial/image_reference, trái với yêu cầu chỉ lấy tên địa điểm. Đã đổi sang `ingest_mode=name_only`, data_types tourism/poi, vẫn giữ `MANUAL_REVIEW_ONLY`; commit `5ad021ba5bc552ec94363a7bd43e3b1c758b6dae`.
- Thêm test governance kiểm tra chính sách trên tại `tests/test_source_registry_governance.py`; commit `809606bdd48951ceef50641b99f34d11946a3b23`.
- Các thay đổi cần CI xác nhận. Việc đổi metadata registry không tự bật crawler; ingestion tour vẫn fail-closed cho tới khi source registry domain được xác minh và extractor transient có test chứng minh chỉ giữ tên.


### Bảo vệ thông tin nội bộ nguồn dữ liệu khỏi API và phản hồi người dùng — 06/12/2026

- Theo yêu cầu người dùng, thông tin nội bộ của mọi nguồn dữ liệu phải được giữ ở phía server/quản trị; người dùng bên ngoài chỉ nhận mô tả năng lực dữ liệu cần thiết cho hành trình.
- Root cause đã xác định: ba endpoint public `/api/v1/public-api/catalog`, `/api/v1/public-api/sources`, `/api/v1/public-api/sources/status` trả trực tiếp `list_sources()`/`status()`. Payload có thể chứa source ID, base URL, policy, license, attribution, rate limit, trust score và danh sách nguồn đã cấu hình/yêu cầu cấu hình.
- Đã thay phản hồi ba endpoint bằng danh mục năng lực du lịch tổng quát; endpoint status chỉ trả trạng thái dịch vụ tổng hợp, không có source IDs, URLs, quota, cấu hình hay topology.
- Đã gỡ `source_registry`, `source_discovery`, `source_expansion` khỏi payload `plan_user_query()` được đính kèm vào phản hồi Journey/CNS. Các module vận hành phía server vẫn dùng registry nội bộ để lập kế hoạch, không cần trả chi tiết này ra UI.
- Commits: app API sanitization `d65a7ccf39ebeab5740305a1629d1a8354871e65`; orchestration response sanitization `14c2fc1bcf8a3c0fa2576d2811365abd87c1af67`.
- Chưa chạy CI trên hai commit bảo mật mới; chưa kiểm tra HTTP runtime/response snapshots trên Preview. Cần bổ sung regression tests cho cả ba endpoint và Journey/CNS, dò JSON/HTML/network errors/logs để phát hiện rò rỉ source ID, URL, policy, credentials/config state, rate limit, trust score, stack trace hoặc exception. Cũng cần rà soát endpoint connectivity và error handlers trước khi tuyên bố hoàn tất.
- Không thay đổi Production, không bật crawler, không mở intake, không merge PR #55.


### Khóa rò rỉ qua health và connectivity, thêm kiểm thử bảo mật API nguồn — 06/12/2026

- Rà soát sâu hơn phát hiện thêm hai endpoint: `/api/v1/public-api/health` trả toàn bộ `OPEN_API_ADAPTER.status()` (có tên provider và trạng thái bật/tắt); `/api/v1/public-api/connectivity` chạy probe trực tiếp và trả provider ID, HTTP status, latency, cache/freshness và lỗi chi tiết cho khách chưa đăng nhập.
- Đã đổi health công khai thành trạng thái dịch vụ tổng quát; endpoint connectivity chỉ cho ADMIN/SUPER_ADMIN truy cập vì đây là chẩn đoán vận hành nội bộ.
- Thêm `tests/test_public_source_confidentiality.py` với 5 guard kiểm tra: public catalog/sources/status không gọi registry nội bộ; health không trả adapter config; connectivity phải có role gate; CNS planning không xuất trường registry/discovery/expansion; capability catalog không chứa URL/provider/credential.
- Commits: `8ec3efb0fadd487134f97b8b0e70340cf3630a69` (route protection), `b36444ac02ff5300113b4e9f987d9c2abe750e03` (tests).
- Đây là source-level regression guards, chưa thay thế HTTP integration test với Flask client/role fixtures. Cần CI xác nhận trên cùng head và runtime test ADMIN/USER/anonymous; chưa kết luận toàn bộ public data endpoint payloads đều đã loại hết provider metadata.
- Không thay đổi Production, không merge PR #55.


### Mở rộng kiểm soát nguồn và connector nội bộ — 06/12/2026

- Tiếp tục rà soát phát hiện nhóm `/api/v1/external-world/*` trước đó công khai: status có danh sách provider; agent audit có nhật ký vận hành; connect/disconnect, sync pull/push, AI orchestration và agent execute có thể thao tác connector/agent.
- Đã yêu cầu ADMIN/SUPER_ADMIN cho toàn bộ status, connect, disconnect, agent audit, sync pull/push, AI orchestration và agent execute.
- Endpoint `/__version` trước đây trả entrypoint, deployment mode và module/phase inventory; nay chỉ trả service + version.
- Bổ sung thêm 2 source-level tests: ranh giới admin cho 8 endpoint external-world và che giấu deployment topology.
- Commits: `1bf9ac252ad5c26a8c0008765426bf6873943ed9` (API route permissions + build info); `52ba2970201374e2fd719f5390c965426fb71ec6` (tests).
- Còn phải kiểm tra các route phụ như external-world response/error bodies, public API adapter payloads và openapi status; kiểm thử HTTP 401/403/200 bằng test client với user roles; không được coi AST tests là bằng chứng runtime authorization.
- Không merge PR #55, không Production deploy; mọi connector mutation vẫn chỉ dành admin và không chạy thao tác thực tế trong lần rà soát này.


### Root-cause xử lý lỗi regression cho kiểm thử bảo mật — 06/12/2026

- Data Regression run `47606387670` thất bại ở 3 assertions mới (208 tests): helper AST chỉ tìm function cấp module nên không tìm thấy `plan_user_query` vốn là method trong class; 2 kiểm tra decorator so chuỗi cứng với dấu nháy không khớp cách AST serialize.
- Đây là lỗi của test harness, không phải lỗi compile hay lỗi chức năng đã chứng minh. Các test nghiệp vụ khác trong batch chạy qua; không được bỏ qua failure.
- Sửa helper tìm function bằng `ast.walk` để bao gồm method lồng trong class; kiểm tra decorator bằng cấu trúc AST và literal role arguments thay vì so chuỗi.
- Commit sửa test: `1eaabfacb7ab87084ee896da70c292ee29a9c741`. Cần đợi Data Regression chạy lại; chỉ xác nhận sau khi toàn bộ focused tests và warehouse self-audit hoàn tất.


### Rà soát lỗi công khai và thông tin ngoại lệ — 06/12/2026

- Đã xác minh Data Regression run `47606442586` PASS toàn bộ các bước: focused regression, Data Core integration, pinned administrative snapshot và actual warehouse self-audit. Championship QA run `47606442584` PASS.
- 2.1 Self QA run `47606442583` tiếp tục chạy; release contract, compile, 2.1 smoke, 100-itinerary matrix và weather/risk/route/Plan-B regression đều PASS; stress matrix đang chạy, answer contract và release summary chưa chạy.
- Kiểm tra luồng Hành Trình phát hiện helper `_safe_journey_analyze` và route `journey` có thể trả exception class/message vào biến lỗi template. Đã chuyển sang thông báo tiếng Việt chung; traceback vẫn chỉ ghi ở server log.
- Endpoint công khai `/api/v1/knowledge/enrich` và `/api/v1/place-image` trước đó có thể trả `detail=str(exc)`; đã chuyển sang thông báo chung, ghi exception ở log server (knowledge enrichment) và không trả raw exception cho client.
- Bổ sung AST regression tests cho các đường lỗi này.
- Commits: `1ff056d8dda0f65ba517776af34bb23e09bdee82` (sanitize responses); `abdd7584c290b79184960218802d836177853e87` (regression tests).
- Chưa xác minh HTTP runtime response bằng Flask test client/browser; cần bổ sung role/response integration coverage. Không coi source-level tests là kiểm chứng runtime đầy đủ.


## Cập nhật rà soát API công khai — 06/12/2026

- Đã rà soát luồng trả dữ liệu của `/api/v1/knowledge/enrich` và `/api/v1/place-image`.
- Phát hiện nguyên nhân: hai endpoint công khai trả trực tiếp payload nội bộ của bộ thu nhận kiến thức/bộ phân giải ảnh. Payload có thể chứa metadata vận hành như cách phân giải thực thể, ID thực thể, bằng chứng chấm điểm, phiên bản resolver, số ứng viên, danh sách nguồn và đánh giá nguồn.
- Đã xử lý tại commit `074c9f39a3e6c14f90c39d22aa083a1eb3c618da`: thêm allowlist cho hồ sơ kiến thức; giữ nội dung kiến thức và trích dẫn/giấy phép cần thiết, loại metadata discovery/điều phối nội bộ. Ảnh công khai chỉ giữ URL ảnh đã xác minh, tên/độ tin cậy ở mức người dùng, liên kết nguồn và giấy phép; bỏ entity ID, evidence nội bộ, chi tiết pixel-verification, resolver version và số ứng viên.
- Bổ sung AST regression guards tại commit `d498d42b3708622138b8232a4f6d480b3519eaf1`.
- CI chạy trên code head `d498d42b3708622138b8232a4f6d480b3519eaf1`: Championship QA PASS; Data Regression và 2.1 Self QA đang chạy tại thời điểm ghi nhận.
- Giới hạn xác minh: đây là kiểm tra mã nguồn và CI; chưa có HTTP integration test với Flask test client cho payload thực tế. Không đánh dấu kiểm tra API runtime hoàn tất.
- PR #55 tiếp tục Draft; không merge, không cập nhật Production, không chuyển Đợt 2.


### Mở rộng rà soát API dữ liệu công khai — 06/12/2026

- Rà soát tiếp các endpoint `/api/v1/public-api/*`: weather, geocode, air quality, marine, search-place, route, sun, OSM, OpenTripMap, Wikipedia, Wikidata, country và destination enrichment.
- Phát hiện nguyên nhân chung: nhiều route trả trực tiếp envelope của adapter, làm lộ tên provider, HTTP status, latency, số lần thử, lỗi kỹ thuật, cờ bật/tắt và metadata vận hành; endpoint destination enrichment còn lồng nhiều envelope như vậy.
- Đã thêm bộ lọc response dùng chung: chỉ trả dữ liệu nghiệp vụ, attribution và thời điểm lấy dữ liệu; lỗi trả thông báo chung. Destination enrichment lọc từng envelope lồng nhau và bỏ danh sách nguồn vận hành.
- Code commit: `fab3fc54e7cc26d63e23e771e5f07ee4fde4cdef`; AST guards commit: `55643b74a185f226a4e2d7274e5ba991b6851a2e`.
- Các endpoint nghiệp vụ vẫn giữ payload dữ liệu và attribution; không loại bỏ liên kết/giấy phép có giá trị cho người dùng.
- Chưa đánh dấu runtime API audit hoàn tất: cần Flask HTTP integration tests để kiểm tra JSON response thực tế, gồm success/failure, disabled provider, nested enrichment và authorization.
- CI cho code head mới nhất cần chờ hoàn tất trước khi kết luận.

- Đã bổ sung HTTP integration tests với Flask test client cho public weather success/failure, nested destination enrichment, knowledge enrichment và place-image. Các bài test kiểm tra payload thực tế và bảo toàn attribution/giấy phép; commit `a5be5420367867bc8e1f71f820cbdfff093b1cdc`. Kết quả CI cho commit test này đang chờ.

### Kiểm tra đầu vào thống nhất cho API dữ liệu công khai — 06/12/2026

- Rà soát toàn bộ nhóm endpoint public đã tìm thấy lỗi cùng nguyên nhân: một số route ép kiểu trực tiếp `lat/lon` và `limit/radius` bằng `float()/int()`, thiếu kiểm tra tham số bắt buộc; dữ liệu sai định dạng có thể gây HTTP 500 thay vì phản hồi 400 có cấu trúc.
- Đã bổ sung helper dùng chung `_public_api_int()`, tái sử dụng `_public_api_coords()` và `_public_api_query()` cho các route air-quality, marine, search-place, sun, OSM, OpenTripMap places/details, destination enrichment, Wikipedia, Wikidata và country. Các tham số số được giới hạn phạm vi; destination enrichment yêu cầu lat/lon đi theo cặp.
- Bổ sung Flask test-client regressions cho tọa độ thiếu/sai, query thiếu, limit/radius không hợp lệ, và xác nhận adapter không bị gọi khi đầu vào sai.
- Code commit: `f955a7587db60de7d35f8fc04020b441ba254ff7`; test commit: `b688c50d98d9b456e517b541ed039b4a02ba278e`.
- CI được kích hoạt trên test commit `b688c50...`: 2.1 Self QA run `47610207152`; Championship QA run `47610207172`; Data Regression run `47610207188`. Trạng thái lúc ghi nhận: cả ba đang chạy, chưa được tính PASS.
- Giới hạn: chưa kết luận toàn bộ API runtime audit hoàn tất cho tới khi ba workflow kết thúc; cần tiếp tục rà soát các endpoint ngoài nhóm public-api và kiểm tra phân quyền bằng HTTP integration tests.
- Không thay đổi Production, không merge PR #55, không chuyển Đợt 2.


## 8. Sổ khóa trạng thái 7 nhóm — 06/12/2026

Quy tắc chống lặp:
- Mỗi mục có mã trạng thái. `LOCKED_DONE` nghĩa là đã có bằng chứng và không mở lại/chạy lại thường quy.
- Chỉ mở lại mục `LOCKED_DONE` khi có thay đổi code/dữ liệu/phụ thuộc liên quan, lỗi hồi quy mới, hoặc bằng chứng mới phủ định kết quả cũ. Khi mở lại phải ghi nguyên nhân, không xóa lịch sử.
- `PARTIAL` và `BLOCKED_EXTERNAL` không được coi là hoàn thành. Các mục này tiếp tục đúng từ trạng thái đang có; không làm lại phần đã khóa.

### Bằng chứng tích hợp tại head SHA `85cfb13c337ddd3022a90b717e549e801875ca14`

| Nhóm | Mục đã khóa / trạng thái hiện tại | Bằng chứng |
|---|---|---|
| 1. Kiểm thử và chất lượng AI | `LOCKED_DONE`: release contract, compile, 2.1 smoke, ma trận 100 hành trình, weather/risk/route/Plan-B, bounded Vietnam tourism question stress matrix, answer contract regression. | Self QA run [47617676415](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676415) — SUCCESS; toàn bộ các bước QA hoàn tất. Hoàng Sa/Trường Sa và chất lượng theo từng miền tri thức vẫn `NOT_VERIFIED`, không gộp vào mục đã khóa. |
| 2. Dữ liệu hành chính và địa điểm | `PARTIAL`: kiểm tra snapshot hành chính được CI; resolver tên trùng theo mã/tỉnh có regression. Đối chiếu chính thức loại đơn vị và danh mục quốc gia vẫn `BLOCKED_EXTERNAL`. | Data Regression run [47617676387](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676387) — SUCCESS; `validate_admin_reference.py` PASS. Snapshot hiện 3.321 dòng (709 phường, 2.599 xã, 13 đặc khu); chênh lệch phân loại 22 đơn vị so với tham chiếu pháp lý đang ghi nhận ở mục trước, chưa được tự ý sửa hoặc seed. |
| 3. Hành Trình AI | `PARTIAL`: 100 hành trình và thời tiết/rủi ro/tuyến/Plan-B regression đã khóa; kiểm chứng dữ liệu thực địa, ảnh từng POI và độ phủ mọi ngày/điểm vẫn `NOT_VERIFIED`. | Self QA run [47617676415](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676415) — SUCCESS. |
| 4. Kiến trúc và cơ sở dữ liệu | `PARTIAL`: regression Data Core, kiểm tra snapshot và warehouse self-audit đã khóa ở trạng thái PASS. Migration dry-run, staging DB độc lập, backup/restore/rollback và xử lý duplicate vật lý vẫn `BLOCKED_EXTERNAL`. | Data Regression run [47617676387](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676387) — SUCCESS. Không có thao tác ghi/migration Production. |
| 5. Tài khoản và bảo mật | `PARTIAL`: source-level guards và các HTTP integration tests đã được đưa vào codebase; ma trận HTTP runtime 401/403/200 cho anonymous/USER/ADMIN/SUPER_ADMIN và kiểm thử OAuth end-to-end vẫn `NOT_VERIFIED`. | Được bao phủ một phần bởi Data Regression run [47617676387](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676387) — SUCCESS; PASS của CI không thay thế pilot OAuth/role trên môi trường triển khai. |
| 6. Cuộc thi và Vinh danh | `PARTIAL`: Championship regression và release contract đã khóa PASS. Kho 200 câu VERIFIED, lịch khai mạc, opt-in PII, tải/concurrency và quy trình khiếu nại chưa đủ bằng chứng. | Championship run [47617676493](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676493) — SUCCESS. |
| 7. Điều kiện phát hành | `PARTIAL`: ba workflow trên cùng head đều SUCCESS. PR vẫn Draft, chưa merge; browser PC/mobile, pilot tuyến thực tế, monitoring/restore và chính sách phát hành còn thiếu. | Data Regression [47617676387](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676387), Championship [47617676493](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676493), Self QA [47617676415](https://github.com/thanhhaitk01/hdvia/actions/runs/47617676415) — đều SUCCESS. |

### Khóa các lần chạy đã hoàn thành

Các run sau được ghi `LOCKED_DONE` ở đúng head SHA nêu trên; không chạy lại chỉ để lặp báo cáo:
- `47617676387` — Data Regression: tất cả bước focused regression, Data Core integration, pinned administrative snapshot và warehouse self-audit đều SUCCESS.
- `47617676493` — Championship QA: regression tests và release contract đều SUCCESS.
- `47617676415` — HDVIA 2.1 Self QA: release contract, compile, smoke, 100-itinerary matrix, weather/risk/route/Plan-B, bounded stress matrix, answer contract và QA release summary đều SUCCESS.

### Kiểm soát lệch nhánh — chưa hợp nhất

So sánh head release `85cfb13c337ddd3022a90b717e549e801875ca14` với main `92e4eba22de7dbb2463384bd20af1b59fb963a77` cho thấy main ahead 8 commits, release ahead 392 commits; 8 commit chênh lệch chỉ sửa các snapshot/state JSON được workflow tạo ra (learning candidates, cache, manifest, workflow state, coordinate index...), không thấy file mã nguồn trong danh sách compare. Không merge/rebase mù các snapshot này vào release; cần quy định đồng bộ state riêng để tránh nhiễu lịch sử và diff lớn. Chưa thay đổi workflow ở mục này.

### Việc tiếp tục theo thứ tự — không mở lại mục đã khóa

1. Nhóm 1: giữ các QA checks đã khóa; chỉ bổ sung kiểm thử còn thiếu cho Hoàng Sa/Trường Sa và miền tri thức chưa có bằng chứng.
2. Nhóm 2: xử lý đối chiếu pháp lý chính thức 22 đơn vị; giữ resolver tên trùng theo province/code, không dùng tên đơn lẻ làm khóa.
3. Nhóm 3: mở rộng kiểm chứng dữ liệu thực địa/ảnh POI và toàn bộ ngày/điểm, không lặp ma trận 100 hành trình nếu không có thay đổi liên quan.
4. Nhóm 4: hoàn thiện inventory/duplicate reconciliation ở chế độ đọc; chờ staging DB độc lập và bằng chứng backup/restore trước mọi migration.
5. Nhóm 5: bổ sung role-based HTTP integration coverage và OAuth verification trên môi trường an toàn.
6. Nhóm 6: kiểm kê ngân hàng câu hỏi VERIFIED và privacy/load acceptance; không tự sinh câu rồi đánh dấu VERIFIED.
7. Nhóm 7: browser PC/mobile, pilot HDV, monitoring/restore, policy; chỉ bỏ Draft/merge/Production sau khi mọi cổng đạt.

**Ranh giới an toàn:** chưa có merge, Production deploy, migration DB, seed dữ liệu hành chính chưa đối chiếu, mở crawler/intake, hoặc tự xuất bản VERIFIED/PUBLISHED. Các phụ thuộc cần nguồn chính thức, staging DB/backup riêng, cấu hình OAuth/hosting hoặc HDV pilot được giữ trạng thái `BLOCKED_EXTERNAL` cho tới khi có bằng chứng thực tế.


### Bổ sung nguồn hành chính chính thức — 06/12/2026

- Đã kiểm tra trực tiếp cổng danh mục của Cục Thống kê: [Đối chiếu đơn vị hành chính](https://danhmuchanhchinh.nso.gov.vn/Doi_Chieu_Moi.aspx). Trang hiện hiển thị 34 tỉnh/thành và tổng 3.321 đơn vị ở danh sách đối chiếu; trang lịch sử cũng ghi danh sách hiện hành đến ngày 05/12/2026.
- Kết quả này xác nhận tổng quy mô 3.321 và 34 tỉnh/thành của snapshot hiện có, nhưng **chưa xác nhận cơ cấu loại hình** 709 phường / 2.599 xã / 13 đặc khu. Không được lấy tổng số khớp để suy ra phân loại đã đúng.
- Việc đối chiếu 22 đơn vị giữa hai cách phân loại vẫn mở `PARTIAL`: cần xuất/đọc đầy đủ danh mục chính thức 3.321 dòng và so sánh theo mã đơn vị, tên, cấp, mã tỉnh và nghị quyết hiệu lực; không sửa dữ liệu bằng phép bù trừ số lượng.
- Cổng nghị quyết chính thức: [Nghị quyết 202/2025/QH15 về sắp xếp đơn vị hành chính cấp tỉnh](https://vanban.chinhphu.vn/?classid=0&docid=213930&pageid=27160); [Nghị quyết 1659/NQ-UBTVQH15 về sắp xếp cấp xã thành phố Đà Nẵng](https://vanban.chinhphu.vn/?classid=2&docid=213991&pageid=27160). Danh sách nghị quyết cấp xã tương ứng được liệt kê tại [cổng danh mục Nghị định/Nghị quyết](https://danhmuchanhchinh.nso.gov.vn/NghiDinh.aspx).
- Trạng thái: xác nhận nguồn chính thức và tổng số `LOCKED_DONE`; xác minh phân loại từng dòng vẫn `PARTIAL`. Không seed Production.


### Cập nhật triển khai tiếp theo — 06/12/2026

#### Nhóm 1 — Bổ sung trả lời chủ quyền trong hội thoại (đã khóa)

- Root cause: trước thay đổi, quy tắc Hoàng Sa/Trường Sa chỉ nằm trong image_entity_resolution.py để hỗ trợ xác minh ảnh; không có nhánh trả lời riêng trong ConversationIntelligenceEngine.answer(). Vì vậy câu hỏi hội thoại thông thường không được bảo đảm trả lời nhất quán.
- Đã bổ sung nhận diện tên đầy đủ có dấu/không dấu và tên tiếng Anh Paracel/Spratly; câu trả lời trực tiếp nêu rõ đây là lập trường chính thức của Việt Nam và phân biệt lập trường Việt Nam với quan điểm các bên liên quan.
- Kết quả không được gắn nhãn VERIFIED như một hồ sơ pháp lý đã thẩm định; response dùng data_status=REFERENCE, confidence=MEDIUM.
- Bổ sung deterministic unittest cho 5 dạng câu hỏi và kiểm tra không nhầm Sa Pa với Trường Sa.
- Commit code: 105885a4984ee4d26514f8555314dde9a165ec7a; sửa ranh giới từ nguyên: abfbeec9c92ca146bd55120567cb38639eca90e0; test: 530fde96269e4218064ca159a28b8159a2a36c84.
- Root cause CI: workflow Data Regression không trigger theo thay đổi conversation_engine.py; đồng thời test suite có nhiều hàm pytest-style nhưng job chỉ chạy unittest discovery và một file pytest cụ thể. Đã thêm các file lõi hội thoại/ảnh/tri thức/tuyến vào trigger path; chuyển test chủ quyền thành unittest deterministic, không gọi API ngoài.
- Commit cập nhật CI trigger: db1acdbb7cdd6c9d4ab15f182bdbc3e703af6472; commit điều chỉnh test/CI tránh chạy live external calls trong unit job: b284c811a66932567500c77941ac0dc3ec5c3fc4.
- Data Regression run 47619654926 — SUCCESS; 216 tests PASS; Data Core integration PASS; pinned administrative snapshot PASS; warehouse self-audit PASS, failure_count=0, warning_count=0. Đây là bằng chứng trên head b284c811a66932567500c77941ac0dc3ec5c3fc4.
- Championship QA run 47619654925 — SUCCESS trên cùng head.
- 2.1 Self QA run 47619654970 tại thời điểm cập nhật: bounded stress matrix đang chạy; chưa khóa Self QA trên head này cho tới khi answer contract và release summary kết thúc.
- Trạng thái: câu trả lời chủ quyền trong engine + deterministic regression LOCKED_DONE trên head nêu trên; các thay đổi sau này vào hội thoại phải chạy lại bộ test liên quan.

#### Kiểm soát nghiệm thu / hợp nhất

- PR #55 hiện có mergeable=false, mergeable_state=dirty, 399 commits, 113 changed files; so sánh main SHA 92e4eba22de7dbb2463384bd20af1b59fb963a77 với release head cho thấy main ahead 8 và release ahead 399 kể từ merge base 8ae0079c7ebe87def80386e8b70f5188cc9d8b5a.
- Tám commit phía main chủ yếu là state JSON do workflow tự động ghi. Các file state tương tự cũng nằm trong PR với thay đổi rất lớn. Không merge/rebase mù, không chọn một phía rồi bỏ dữ liệu. Cần kế hoạch reconcile state snapshots có backup/checksum và review từng nhóm trước khi giải quyết trạng thái dirty.
- Chưa có thay đổi Production, DB migration, OAuth credentials, crawler/intake, hoặc tự động xuất bản VERIFIED/PUBLISHED.


### Nhóm 5 — Kiểm thử phân quyền HTTP thực tế cho API vận hành — 06/12/2026

- Root cause của khoảng trống trước đây: các kiểm tra source-level/AST chỉ xác nhận decorator có mặt, chưa chứng minh request HTTP thực tế bị từ chối/cho phép đúng vai trò.
- Đã bổ sung Flask test-client runtime tests cho:
  - /api/v1/public-api/connectivity: anonymous và USER bị 403; ADMIN được phép, probe được stub để không gọi dịch vụ ngoài.
  - /api/v1/external-world/status: USER bị 403; ADMIN được phép, status được stub.
  - /api/v1/external-world/provider/test/connect: USER bị 403; ADMIN được phép; connector mutation được stub và xác nhận chỉ gọi sau khi phân quyền.
- Không dùng credential thật, không kết nối provider, không thay đổi trạng thái connector thật.
- Test commit ban đầu có lỗi cú pháp line-continuation đã được sửa ngay; commit cuối: 3f9fb998dd79065ea566a2a1c89a49d2c6024778.
- Data Regression run 47619873167 — SUCCESS; 220 unittest PASS (gồm 4 HTTP runtime role tests), Data Core integration PASS, administrative snapshot validation PASS, warehouse self-audit PASS.
- Championship QA run 47619873175 — SUCCESS trên cùng head.
- Nhóm 5: khóa phạm vi API vận hành được kiểm thử ở trên là LOCKED_DONE; OAuth end-to-end, tất cả route USER/ADMIN/SUPER_ADMIN và xác minh tài khoản HDV/đối tác trên môi trường hosting vẫn PARTIAL/NOT_VERIFIED.
- 2.1 Self QA run 47619873212 trên cùng head vẫn đang thực hiện; Journey weather/risk/route/Plan-B regression chưa kết thúc. Chưa khóa Self QA tổng thể.


### Kiểm tra Preview mới nhất — 06/12/2026

- Vercel Preview của nhánh release đã ở trạng thái READY trên commit 0ba89fb37bbd1f6dbee8c3dc6accea4efffc8c56.
- Preview URL: https://hdvia-pr6kj0thp-thanhhaitk01.vercel.app
- Đây chỉ là build Preview; không chứng minh luồng trình duyệt PC/mobile, OAuth, persistent DB, quyền thực tế hoặc Production đã đạt.
- Browser smoke trên Preview vẫn NOT_VERIFIED do chưa có phiên browser QA được thực hiện; không tiêu hao thêm công cụ browser có tính phí trong lần này.


### Đối chiếu Preview và Production — 06/12/2026

- Preview release hiện READY trên head b7843da38137e854d8c9210c2fd14b1ccf7a221d: https://hdvia-n0i03h380-thanhhaitk01.vercel.app.
- Production hiện READY trên nhánh main, commit 92e4eba22de7dbb2463384bd20af1b59fb963a77: https://hdvia-f65bdu6pr-thanhhaitk01.vercel.app.
- Hai deployment là hai môi trường/commit khác nhau. Không được gọi Preview READY là Production đã cập nhật.
- Không triển khai Production; giữ nguyên cho tới khi PR #55 hết trạng thái dirty, Self QA hoàn tất, browser/pilot/DB/backup/restore và các release gates còn lại có bằng chứng.


### Đối chiếu hợp nhất — 06/12/2026

- Phạm vi: main 92e4eba22de7dbb2463384bd20af1b59fb963a77; tổ tiên chung 8ae0079c7ebe87def80386e8b70f5188cc9d8b5a. Giữ nguyên Production và các nhánh sao lưu.
- Commit 52de660225719d7044b0125d72000b6b36a8cf6d: kho ứng viên 138 mã duy nhất, nhập thêm 4 bản ghi CANDIDATE từ main; 15 bản ghi trùng nội dung chỉ khác thời gian thu thập. Không nâng trạng thái công bố.
- Hai snapshot continuous_learning_candidates.json và continuous_learning_state.json trên nhánh tích hợp chứa đủ đa tập dòng từ main, mỗi tệp thêm một dòng. Giữ nguyên snapshot mới hơn. Nhật ký continuous-learning.json giữ nguyên biên nhận mới hơn; không ghép run_id với SHA khác. Commit ab55e40599807b1d0e2b3ce36ea464a1ae04344f nhập nguyên nhật ký weather-watch từ main vì phía release không đổi so với tổ tiên chung. Kiểm tra lại nếu SHA thay đổi.
- Root cause: ResearchBrain.plan() dùng hash của câu hỏi chung khi thiếu question_id; AdaptiveResearchEngine tạo câu hỏi chung giống nhau giữa các thực thể. Sáu khóa lịch sử trùng giữa Cái Răng và Làng rau Trà Quế. Commit d8395c618f5adf2b9f01dde94ebba13bce38606e thêm task_identity() có phạm vi entity/domain/question, giữ hash cũ với question_id rõ ràng. Commit 1097c26dbf353dd59462a215bcec7a45430d8c9c bổ sung 2 unittest hồi quy. Chưa xác nhận CI đạt; PARTIAL. Dữ liệu lịch sử 6 khóa chưa được sửa; cần đối chiếu ledger và bảo toàn cả hai thực thể trước khi di trú.
- Không đánh dấu LOCKED_DONE trước khi kiểm thử đạt. Các tệp còn lại, nhánh tính năng, merge main, kiểm thử toàn hệ thống, nghiệm thu và xóa nhánh cũ vẫn chưa hoàn thành.

- Cập nhật đối chiếu kho trí nhớ: Data Regression 47624619313 và Championship QA 47624619303 SUCCESS trên commit 1097c26; Self QA 47624619287 chưa xác nhận hoàn tất. Commit ba74d6bf45634f32ddeea16cb684ebbeba42b62c nhập 60 bản ghi lịch sử append-only (tổng 324, 73 nhóm claim), giữ nguyên trạng thái, hợp nhất 782 nhiệm vụ QUEUED theo định danh scoped; 6 nhiệm vụ bổ sung được bảo toàn, 450 dòng trùng hai snapshot đối chiếu nội dung và thời gian. 60 lượt rekey trên hai snapshot, không phải 60 nhiệm vụ duy nhất. Bản ghi lịch sử các nhánh vẫn được bảo toàn. Chưa xác nhận migration end-to-end và CI trên commit mới; PARTIAL, không merge main trước cổng nghiệm thu.


### Cập nhật phạm vi đợt 3 — 07/12/2026: Xác minh HDV và đối tác
- HDV: ưu tiên tra cứu hệ thống quản lý thẻ hướng dẫn viên chính thức; đối chiếu hồ sơ, chủ thẻ, loại thẻ, thời hạn, phạm vi và trùng lặp.
- Lữ hành, khách sạn, nhà hàng, vận chuyển: phân biệt doanh nghiệp/hộ kinh doanh; kiểm tra đăng ký, tình trạng hoạt động, quyền đại diện và điều kiện chuyên ngành áp dụng.
- Shopping du lịch: HDVIA hỗ trợ thu thập căn cứ và đối chiếu; quản trị viên trực tiếp quyết định, kể cả khi có đủ căn cứ. Google Maps/website chỉ bổ trợ, không thay thế giấy tờ chính thức.
- Chỉ tự duyệt nhóm đủ điều kiện khi có nguồn được phép truy cập, bằng chứng đầy đủ và còn hiệu lực, kiểm tra trùng lặp, cơ chế cập nhật quyền nguyên tử và nhật ký kiểm toán. Không dùng suy đoán Gemini làm căn cứ duy nhất.
- Quyết định của quản trị viên ưu tiên tuyệt đối: thu hồi quyền, đình chỉ, xóa, cấm đăng ký lại; AI không được tự gỡ khóa hoặc khôi phục tài khoản. Cần kiểm thử quyền quản trị thực tế, chống tranh chấp cập nhật, vô hiệu hóa phiên, bảo vệ dữ liệu cá nhân và quy trình khiếu nại/xóa dữ liệu.
- Không thay đổi bố cục HDV/Đối tác/Champion đã duyệt. Không lấy giao diện Production cũ làm chuẩn nghiệm thu mới.
- Bằng chứng hiện có: module auto_verification_policy.py và tests/test_auto_verification_policy.py trên nhánh thử nghiệm qa/phase2-source-audit; commit quy tắc Shopping 90ec3a72f4c53b54c80aad9165a5a60cd05094c4, commit test bbf52bd6db2c3403f6b53c2496b1b8be6e22dd46.
- Trạng thái: SHADOW_ONLY / NOT_VERIFIED. Chưa có kết nối nguồn chính thức được ủy quyền, chưa có bộ thực thi cấp quyền thật; không xử lý hồ sơ thật hoặc gửi giấy tờ cá nhân vào CI. Đây là cổng bắt buộc đợt 3 trước nghiệm thu 1.0.


### 07/12/2026 — Phạm vi HDVIA 1.0: 20 quy trình và nền tảng tự tiến hóa
- Một nhánh tích hợp qa/phase2-source-audit; không merge/deploy cho tới khi toàn bộ cổng nghiệm thu đạt. Giữ giao diện đã duyệt (PC/mobile, HDV, Đối tác, Champion), quyền quản trị và riêng Shopping duyệt thủ công.
- 20 quy trình được lập danh mục trong hdvia_automation_coordinator.py: 6 dữ liệu, 4 trí tuệ, 4 hệ sinh thái, 3 Champion, 3 vận hành. Các tệp liên quan không đồng nghĩa hoàn thành tích hợp.
- Nền tảng tự tiến hóa dùng lại KnowledgeGapEngine, ResearchBrain, LearningPriorityEngine, IntelligenceOrchestrator, bộ nhớ và ledger hiện có; không tự công bố ứng viên, không tự thay mã/kiến trúc, không cấp quyền thật nếu chưa qua kiểm chứng. Gemini tận dụng kết nối hiện có, không gọi API tính phí trong QA; OpenAI sau PROJECT 180.
- Kiểm thử 5 luồng run 47765427513: foundation/intelligence/ecosystem/competition thành công, release và summarize ban đầu thất bại. Lượt kiểm thử lại release 47766661231 thành công: 2 kiểm thử định vị, 12 API contract, visual 0 failures/consoleErrors/networkErrors, 10 contrastWarnings; chưa đối chiếu đủ giao diện mục tiêu.
- Tìm nguồn run 47765860290: 638/638 cell có lead, 547 URL Wikipedia duy nhất, verified_facts=0; nguồn chính thức chưa được bổ sung. Đối chiếu mã 34 tỉnh và 40 chủ đề với ma trận v20 đã khớp. Cần kiểm chứng từng dữ kiện/phạm vi, không coi lead là bằng chứng.
- QA quy tắc xác minh 47768364403: 9 test PASS; vẫn SHADOW_ONLY.
- Module điều phối lập kế hoạch commit d5d4998094c078ba92861d892657941686ef7266; test a308657f689d37db0b4d22ed656a17556a3f1aee; workflow 3f679b2ad342442b3ec79df998896ea227b4761c. Mục tiêu hiện tại: chuyển artifact tìm nguồn thành hàng đợi kiểm chứng dùng bộ não nghiên cứu sẵn có, kiểm kê 20 quy trình. Chưa nối thực thi live, chưa xác minh 20 quy trình, không đánh dấu DONE.
- Cổng còn khóa: kiểm chứng tri thức, nguồn xác minh được phép sử dụng, giao dịch cấp/thu hồi quyền thật, giao diện 1.0, regression trên đúng commit tích hợp, pilot, backup/restore/rollback, ngân sách và giám sát. Chỉ merge main sau khi toàn bộ cổng đạt.


### 07/12/2026 — Chuyển hàng đợi nghiên cứu sang sàng lọc nội dung
- Đã đối chiếu trực tiếp master matrix v20: 1.360 ô duy nhất, 34 địa phương x 40 chủ đề; 1.109 ô có ứng viên, 251 ô chỉ có baseline cần bổ sung chiều sâu; mọi ô vẫn publication_authorized=false.
- Bộ điều phối lập kế hoạch: run 47769743898 PASS (4 test coordinator + 9 test shadow policy), 638 task, 20 nhóm năng lực có tệp liên quan, acceptance_verified=0.
- Đã thêm phase2_source_content_triage.py (61a954757214f975362b7dd9189f266f31e87d45), tests (6b83568df53eb5b101d4e054faa246e627b0baa2), workflow (d7f849427bfcfd4e67f6e3d3d2fc6dbb55b879b1).
- Run 47770397010, job 146465221280 SUCCESS: 5 test PASS, 547/547 pageid có phản hồi, 55 lượt gọi API theo lô; 171/638 ô có phần mở đầu phù hợp sơ bộ, 467 ô cần nguồn thay thế hoặc toàn văn; 30 liên kết tên miền gov.vn là lead chưa kiểm chứng. Chỉ lưu metadata, hash nội dung mở đầu và lead; không lưu văn bản nguồn, không tự công bố.
- Không được suy diễn 171 là số hồ sơ đã xác minh. Artifact discovery không chứa claim gốc; cần ghép từng ứng viên/indicator với master matrix và kiểm tra nội dung, thời gian, địa giới, nguồn độc lập. verified_facts=0 trong run này, formal_acceptance=LOCKED. Không sử dụng lại nội dung nguồn như bằng chứng nếu chưa đối chiếu.
- So sánh main với nhánh thử nghiệm trước cập nhật sổ: ahead 21, behind 0, main/merge base 26741f5af42061dec62436bff87c346d41d35ba7. Chưa tích hợp toàn bộ thực thi runtime. Không thay UI, không merge main, không deploy, không gọi API AI tính phí.
- Các cổng phát hành còn giữ khóa: exact claim review; bộ nguồn xác minh hồ sơ được phép truy cập và cấp quyền thực tế; tích hợp 20 quy trình; giao diện PC/mobile mục tiêu; hồi quy toàn bộ trên đúng head, pilot và bằng chứng khôi phục. Không đánh dấu DONE theo trạng thái job đơn lẻ.


### 07/12/2026 — Đối chiếu dữ kiện gốc và hợp nhất hàng đợi kiểm chứng
- Đã ghép đúng 1.360 cell từ master v20 (SHA-256 614dad7a82dc4bb3fbaaa4f04eb361c213419b7ea637ab4e3a6e6f81c9920635), audit v5, V8 và artifact triage. Mã ghép phase2_claim_reconcile.py: bbfccccc61685897cca9dbbd00c33ef3ddbb0c79; chạy với dữ liệu thật và 4 kiểm tra âm (hash, trùng cell, sai địa phương, mở quyền công bố) đều đạt tại môi trường xử lý cục bộ.
- Bảo toàn 317 cell từng đối chiếu dữ kiện/chỉ tiêu (113 + 204 không trùng); trước lượt mới còn 792 cell cần đối chiếu, trong đó 147 ngoài phạm vi V8; 251 cell baseline cần chiều sâu. 155/638 cell tìm nguồn thay thế đã có đối chiếu trước đó.
- Đối chiếu mới trực tiếp danh mục Cục Di sản văn hóa https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789: 12 cell, 14 mục khớp tên, địa bàn lịch sử, số quyết định, ngày ghi danh. Cell IDs: adm:01:topic:19, adm:08:topic:25, adm:14:topic:18, adm:22:topic:19, adm:25:topic:19, adm:25:topic:20, adm:31:topic:21, adm:31:topic:22, adm:37:topic:25, adm:40:topic:19, adm:48:topic:25, adm:66:topic:18. Chưa xác minh ánh xạ địa giới hiện hành hoặc chiều sâu độc lập; không coi là VERIFIED.
- Sau lượt đối chiếu: 329 cell có một phần đối chiếu dữ kiện, 780 ứng viên chưa đối chiếu dữ kiện, 251 baseline; 135/780 ngoài V8. 318 nhóm URL cho hàng đợi còn lại (một cell có thể thuộc nhiều nhóm). Tệp hàng đợi riêng hdvia_phase2_claim_review_queue_v21.json SHA-256 fb517d16710168cf2654e82e7d402d5a0ddf12625827c48cd12618f520c7ab02 được tạo trong môi trường phiên làm việc; không đưa toàn bộ dữ liệu riêng lên repo công khai.
- Trạng thái: chưa nhập ma trận vào runtime, chưa nghiệm thu chiều sâu, chưa merge main/deploy. Giữ khóa phát hành và quyền công bố. Các bước tiếp theo ưu tiên đối chiếu nguồn chính thức theo nhóm, bổ sung các cell ngoài V8 và rà soát phạm vi; không chạy lại phần đã đối chiếu chỉ để tăng số lượng.


### 07/12/2026 — Khóa phạm vi 26 quy trình tự động hóa bản 1.0
- Chủ dự án đã thống nhất 20 quy trình nghiệp vụ và 6 kiểm soát chung: 21 điều phối theo phụ thuộc/ưu tiên; 22 kiểm tra đầu ra; 23 giới hạn tài nguyên/thời gian; 24 checkpoint, thử lại giới hạn và thu hồi lease cũ; 25 đo tiến độ trước/sau; 26 dừng an toàn và giới hạn quyền. Không tạo thêm nhánh hoặc hệ thống nghiệp vụ trùng.
- Mã kiểm soát hdvia_automation_control.py: 0c9772cce46015f7f8718258c3150731532f93fc; thêm 6 mục vào inventory: 208c2f24bb19fbfb6d1632421a8b225753c3dfad; khóa checkpoint theo hash toàn bộ bằng chứng đầu vào: c55313826f6903e9abc3d0dcf532d8ef73e5bee4; test: 44a34aaabbdaef385d992cdca8a7cc2d26ae8f41, 2f7748794a2ca206f95d14e9ebab66a210488e91.
- Workflow .github/workflows/hdvia-26-process-control-qa.yml commit d883650fbba17078d52d6e10d634e9b8e96791e4, run 47772750665: lấy artifact queue 47769743898 và triage 47770397010; thử hai bước cục bộ trên mỗi cell trong 638 cell, dừng sau 250 tác vụ, mở lại cùng SQLite checkpoint để chạy tiếp, rồi kiểm tra lần thứ ba không chạy lại. Chỉ là thử nghiệm tích hợp cục bộ; chưa xác nhận kết quả cuối tại lúc ghi.
- Giới hạn kiểm thử: không gọi API AI, không kết nối CSDL sản xuất, không thực thi URL/command tùy ý, không cấp quyền HDV/đối tác thật, Shopping duyệt thủ công, không công bố tri thức, không tự sửa mã/merge/deploy. Chỉ lưu hash, định danh nhiệm vụ và trạng thái ứng viên. SQLite checkpoint CI chưa phải hàng đợi runtime bền vững giữa các lần chạy hoặc trên Vercel.
- Tiêu chí còn thiếu: kết nối handler nghiệp vụ thực tế cho 20 quy trình, kiểm thử phối hợp đủ 26 quy trình, ngân sách xuyên chu kỳ, retry/backoff/rate limit theo provider, checkpoint production và rollback, đo suy giảm chất lượng thực chất, xác minh dữ kiện/nguồn hồ sơ, giao diện và nghiệm thu 14 mốc. Không nâng trạng thái hoàn thành 26/26 từ inventory hoặc PASS của riêng luồng kiểm thử.
- Giữ nguyên số liệu dữ liệu đã đối chiếu trước đó (329 cell có đối chiếu một phần; 780 chưa đối chiếu; 251 baseline), chưa có xác minh mới từ module kiểm soát. PROJECT 180 và OpenAI giữ nguyên phạm vi/thứ tự đã chốt.


### 07/12/2026 — Nối phản hồi nghiên cứu với vòng điều khiển 26 quy trình
- Run 47772750665 trước đó SUCCESS, 27 test PASS, 1276 bước cục bộ/638 cell, dừng 250 rồi tiếp tục 1026, chạy lại 0; runtime_acceptance_verified=0.
- Bổ sung bước RESEARCH_FEEDBACK vào cùng Ledger (61150368c85b15e04dd75808dc8702da84e65a29), adapter dùng KnowledgeGapEngine, AdaptiveResearchEngine, ResearchResultEvaluator, ResearchBrain, LearningPriorityEngine (e068a833d0e38566d4cb9269d195e5db5c6d6db9), test (5f60a4e17a26c6a423e53f034b0811161378e360), workflow cập nhật (d111932af39c8fcb20dd4f5f9f1f6f0fd1115654).
- Dự kiến kiểm thử 3 bước x 638 cell: SOURCE_TRIAGE → REVIEW_PLAN → RESEARCH_FEEDBACK; sinh tối đa 2 nhiệm vụ nghiên cứu có phạm vi/ID riêng cho từng cell, lưu trong checkpoint và artifact. Chủ đề 34 chỉ tạo câu hỏi an toàn du lịch dân sự. Bắt buộc giữ trạng thái WAITING_AUTHORIZED_SOURCE_AND_ORIGINAL_CLAIM, không chạy connector tùy ý. Không được coi feedback plan là đã kiểm chứng dữ kiện.
- Đây là kết nối logic của vòng phản hồi tri thức cục bộ, chưa khép kín vòng thu thập và kiểm chứng claim mới thực tế; chưa kết nối 20 handler nghiệp vụ với scheduler runtime, chưa dùng persistent production queue. Không tự công bố, cấp quyền, dùng API AI tính phí, sửa mã, merge hay deploy. Cổng phát hành LOCKED; không tăng số hồ sơ đã kiểm chứng từ lần chạy này. 


### 07/12/2026 — Kiểm thử khôi phục hàng đợi và hồi quy tích hợp
- Run 47773244913 trước đó SUCCESS: 31 test PASS, 1914 bước lập kế hoạch cục bộ trên 638 cell, 1255 follow-up plan, không replay, không xác minh dữ kiện mới.
- Mã xuất/kiểm tra snapshot SQLite: hdvia_checkpoint_recovery.py (ff59732a9361e65d573648a1a7a0d30ec2ed6f73); 3 test phục hồi, chống sửa dữ liệu snapshot và từ chối lease đang chạy (937a0b97310450722c5cc948ae895cbc9f0fb368); workflow 9e2000f65e80bf60b646904187d649873621b6db.
- GitHub run 47773716741 SUCCESS: snapshot job 146475894127 hoàn tất 250 bước và xuất bản sao có checksum; resume job 146476019059 trên runner độc lập xác thực, khôi phục 250 bước, xử lý 1664 bước còn lại, tổng 1914, 638 feedback cell, duplicate_replays=0, external_ai_calls=0, verified_facts=0, production_write=false. Đây là khôi phục qua artifact CI, không phải hệ thống hàng đợi production bền vững hoặc thử khôi phục CSDL người dùng.
- Cập nhật workflow 5 đợt (96020f441e09b153aabcdc1ff832e49746fcfaae) bổ sung regression automation/feedback/recovery và verification policy, sử dụng đúng commit này làm target. Launch commit 03f6b0e52fae48c07a8a117ea2db04440c6b3971, run 47773787564, đã quan sát prepare PASS, 5 job còn IN_PROGRESS. Không suy diễn là nghiệm thu toàn hệ thống.
- Giữ LOCKED: cần handler runtime thực tế cho 20 nghiệp vụ, hàng đợi persistent được phân quyền và ngân sách xuyên chu kỳ, kiểm chứng dữ kiện gốc/độ sâu, nguồn xác minh tài khoản được phép, cấp quyền nguyên tử và khóa quản trị, kiểm thử DB/OAuth/Gemini, đủ câu hỏi Champion VERIFIED, giao diện được duyệt, pilot và rollback production. Không merge/deploy, không phát sinh chi phí AI. Không mở rộng phạm vi 26.


### 07/12/2026 — Đối chiếu nhóm di sản quốc gia tiếp theo (v22)
- Đã đối chiếu thủ công 50 cell chưa có đối chiếu dữ kiện thuộc nhóm danh mục chính thức https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789, gồm 57 mục được dẫn. 49 cell/56 mục khớp metadata ghi danh theo phạm vi tên hoặc nghĩa, địa bàn lịch sử và số/ngày quyết định khi có; 1 cell adm:56:topic:19 cần xử lý mâu thuẫn loại hình tại mục 317 (tên lễ hội, trường phân loại nghề thủ công). Không đánh dấu VERIFIED hoặc kết luận về địa giới hiện hành, thực hành hiện nay hay chiều sâu.
- Hàng đợi riêng v22: hdvia_phase2_claim_review_queue_v22.json SHA-256 5437421bf4f1d2abafcb1514527300d72253c64404dfcef4e5e7a4e9cf8cbabe; kế thừa v21, giữ 1360 định danh, khóa publication/verified/depth trên tất cả cell. Tổng 317 cell đối chiếu cũ + 61 cell khớp metadata mới + 1 cell mâu thuẫn = 379 cell đã có lượt đối chiếu một phần; 730 cell ứng viên chưa đối chiếu; 251 baseline cần chiều sâu. 85/730 ngoài V8; 317 nhóm URL còn chờ. Tổng metadata khớp mới 70 mục tính cả 14 mục lượt trước. Không đưa dữ liệu hàng đợi riêng lên repo công khai.
- Kiểm tra run 47773787564: foundation, ecosystem, competition, release PASS; intelligence còn IN_PROGRESS tại lượt quan sát. Không coi kết quả này là nghiệm thu 26 quy trình thực tế. Không đổi giao diện, không gọi API AI tính phí, không merge/deploy.


### 07/12/2026 — Batch kiểm chứng chỉ tiêu giáp biển (v23)
- Mã phase2_coastal_batch.py commit 263c27df83ea3dcb90a25cfbc871e431a8e1f24d. Đối chiếu trực tiếp 34 claim boolean gốc chủ đề 06 theo mốc 2025-07-01, sử dụng danh sách đầy đủ của nguồn tổng hợp pháp luật và Tuổi Trẻ, Cục Biển và Hải đảo xác nhận tổng số 21 và một phần danh sách. 34/34 khớp; không nâng lên VERIFIED, không xác nhận địa giới/loại đơn vị hiện hành hoặc chiều sâu chủ đề. Tại nguồn chính thức danhmuchanhchinh.nso.gov.vn quan sát một số nhãn loại đơn vị năm 2026 cần đối chiếu văn bản gốc riêng, chưa thay dữ liệu.
- Kiểm thử cục bộ mã trên v22 thực tế: 34 đối chiếu, lần lặp 0, từ chối sai phạm vi, mở quyền công bố, trùng cell; giữ xung đột khi đảo boolean. Chưa chạy CI cho commit mã mới. Hàng đợi riêng v23 / SHA-256 7e396a83bfc8f37c56ea5e5b980034711abd58da449e8f82a06c0a4fb66339d2; 413 cell có đối chiếu một phần, 696 chờ đối chiếu, 251 baseline; 316 nhóm URL còn lại. Toàn bộ 1360 cell giữ khóa publication, verified và depth. Không đưa hàng đợi riêng lên repo công khai. Bộ thực thi vẫn chưa khép kín cho các loại claim khác; không coi batch này là nghiệm thu 26 quy trình.


### 07/12/2026 — Bàn giao phạm vi V23 cho bộ điều phối nghiên cứu
- Phạm vi gốc V23 SHA-256 7e396a83bfc8f37c56ea5e5b980034711abd58da449e8f82a06c0a4fb66339d2: 696 cell chưa đối chiếu, 251 thiếu chiều sâu, 413 cần nghiệm thu phạm vi/chất lượng. Đã trích chính xác mask định danh theo 34 tỉnh x 40 chủ đề từ tệp V23. Manifest qa/phase2-v23-handoff-scope.json commit 73797727aeb4d7eae057a96104b89ed41b3f8832 chỉ chứa phạm vi và hash, không chứa claim riêng.
- Adapter phase2_v23_handoff.py commit 0f0a4bf55e4109d5c8c1c034b91db20f8945d9cc dùng các engine gap/research/priority và PublicProvider/source_registry sẵn có, khóa công bố, chỉ cho tìm kiếm công khai ở 251 cell baseline; 696 cell WAITING_PRIVATE_CLAIM_AND_COMPARATOR, 413 cell WAITING_FINAL_QUALITY_REVIEW. Kiểm tra hash và identity của private input khi chủ dự án cung cấp tệp tại môi trường được phép; chưa chuyển file gốc vào runtime hoặc repo công khai. Chủ đề 34 chỉ an toàn du lịch dân sự.
- Test 2c43c72ccd7d67c72014e1b4e685c26b210c9083; workflow 3721c3132adccdfe1f12e2dcd807581410b9904f, run 47775787230/job 146482611024: bước test handoff/control/feedback/recovery PASS, public discovery IN_PROGRESS tại thời điểm ghi. Giới hạn 251 lần gọi provider cấp ứng dụng/600 giây; checkpoint từng cell, resume từ artifact run cùng workflow theo yêu cầu, artifact 14 ngày. Không dùng API AI tính phí; không xác nhận chi phí GitHub runner. Tìm nguồn không phải xác minh claim. Chưa có số cell tìm nguồn hoàn tất từ run này.
- Run hồi quy 47773787564: 4/5 lane PASS, intelligence vẫn IN_PROGRESS tại thời điểm ghi.
- Không đánh dấu 26/26 runtime hoàn thành. Còn thiếu bộ thực thi đối chiếu exact claim đa loại, kho hàng đợi persistent riêng có quyền, lịch chạy bền vững, nghiệm thu thực tế nghiệp vụ, xác minh dữ kiện/độ sâu, pilot và các cổng phát hành khác. Giữ khóa công bố và phát hành; không merge main, deploy, hoặc đổi giao diện. Không coi 1360 task đã lập là 1360 hồ sơ đã hoàn thành.


### 07/12/2026 — Nền tảng tự cải thiện và tham vấn tự động có kiểm soát
- Run 47773787564: 5/5 lane hồi quy PASS, summary PASS trên target 96020f441e09b153aabcdc1ff832e49746fcfaae, không phải nghiệm thu runtime hay QA trên các commit mới hơn.
- Run V23 47775787230/job 146482611024 SUCCESS: 251/251 cell thiếu chiều sâu có lượt tìm nguồn hoàn tất; 251 lần gọi public provider, 0 AI calls, 0 verified facts. Chưa đối chiếu nội dung hay chiều sâu.
- hdvia_advisory_learning.py commit 1a83ceabb526d03b9838f8e273221d2d8b666d17: kiểm tra định danh/phạm vi/hash report, định tuyến tham vấn theo nguyên nhân, gộp yêu cầu phương pháp Gemini thành tối đa một yêu cầu chờ phê duyệt ngân sách, không chuyển dữ liệu riêng; cổng thử nghiệm phương pháp theo cặp case đã được người có thẩm quyền đánh giá, so thắng/thua, phạm vi, nguồn độc lập, an toàn, số lượt gọi, chỉ đề xuất nếu không hồi quy. Chưa có trial thực tế được xác thực, không tự sửa code hay tự triển khai.
- Test ba48a164286e6801301ad1acd9ebe2af907f3468; workflow 6007621f0e7e7211bc984498ec6827e6d8d0676b, run 47777093401/job 146486858604 SUCCESS: 4 test PASS; trên artifact V23 thật, 251/251 có lead, 2307 yêu cầu tham vấn riêng gồm 696 INTERNAL_DATA_OWNER, 947 AUTHORITATIVE_SOURCE, 251 GUIDE_EXPERT, 413 INTERNAL_QA. Gemini 0 (không thiếu lead); không gửi yêu cầu đến cá nhân/nguồn/Gemini, chưa thực thi kiểm chứng dữ kiện. Tất cả yêu cầu là đầu việc, không là bằng chứng.
- Nối trực tiếp bước tự đánh giá và định tuyến tham vấn sau chu kỳ handoff, commit a7a2c919b135b0bd6721e84d78d674aa4ffef8c7; mặc định phục hồi checkpoint V23 hoàn tất thay vì lặp 251 lần tìm kiếm. Chưa xác nhận kết quả run tích hợp tại thời điểm ghi.
- Phạm vi giữ 26 quy trình, khóa phát hành: cần thực thi các tuyến tham vấn, tích hợp dữ liệu riêng với môi trường được cấp quyền, kiểm chứng gốc/độ sâu, cổng ngân sách Gemini thực tế, xác thực chuyên gia/quản trị, bộ lưu hàng đợi lâu dài và lịch chạy có giám sát. Không merge main, deploy hay chỉnh giao diện. Chưa chứng minh tự cải thiện tư duy trên dữ liệu thực qua trial.


### 07/12/2026 — Tham vấn đa AI ưu tiên miễn phí
- Adapter hdvia_free_advisory_gateway.py commit 3a36df7629d4ac148f206fc1045d66110883dd2d: allowlist 3 nhà cung cấp OpenRouter (openrouter/free), Groq (qwen/qwen3.8-27b), Cloudflare (@cf/meta/llama-3.1-8b-instruct-fp8). Trần nội bộ theo UTC 20/30/10 lượt mỗi ngày tương ứng; trần chung 40 lượt/ngày; tối đa 256 output token/lượt. Không fallback trả phí, không cho prompt tùy ý, không chuyển dữ liệu riêng, không tự học trọng số hoặc tự đổi code. Chỉ đề xuất phương pháp, không là chứng cứ. OpenRouter max_price 0, xác minh cost sau phản hồi; Groq và Cloudflare chỉ đủ điều kiện nếu nhà cung cấp xác nhận account Free thực tế, không billing và điều khoản phù hợp. Không cam kết nhà cung cấp miễn phí vĩnh viễn.
- Mặc định disabled; key, attestation gói miễn phí/điều khoản/không billing và review_until tối đa 7 ngày, persistent worker volume bắt buộc trước live. Hạn mức lưu SQLite theo transaction, chống trùng request, tính cả lần lỗi, ngắt tuyến khi lỗi/chi phí không xác định. Không dùng Vercel ephemeral hay CI gọi thật; chưa nối durable production storage hoặc lịch gọi thực tế. Adapter consult() đã có, CLI/workflow chỉ lập kế hoạch; phản hồi thật và billing chưa kiểm thử. Không sửa gateway Gemini cũ hay kết nối OpenAI.
- Test c7767f098ab3ca9ef93aacd8728cf5e90fb3b48c; workflow b458f2ccea969940fda4adeb679f7a79924e6d1e; env mẫu 4e944c0f0cf47a123a0cc5e2dee9b9881e7785b9. Run 47778245755/job 146490624628 SUCCESS, 32 test PASS (8 test mới), khôi phục 251/251 lượt tìm nguồn, 0 gọi lại provider tìm nguồn, 0 external AI calls. Tạo 2 nhiệm vụ phương pháp Groq/Cloudflare từ 2307 yêu cầu tham vấn; OpenRouter adapter có test giả lập, chưa có nhiệm vụ phù hợp trong report hiện tại. Không key thật, không xác nhận gói tài khoản, không kích hoạt API, không chứng minh tự tiến hóa thực tế. Giữ formal_acceptance LOCKED; chưa merge/deploy. Nguồn tham chiếu điều khoản/hạn mức: https://openrouter.ai/collections/free-models ; https://console.groq.com/docs/rate-limits ; https://developers.cloudflare.com/workers-ai/platform/pricing/ ; https://console.groq.com/docs/legal/services-agreement .


### 07/12/2026 — Khóa phạm vi 1.0, sửa lỗi trạng thái và hồi quy phiên bản tích hợp
- Phát hiện lỗi ResearchCompletionLedger: A→B→A bị coi là lặp lịch sử, trả idempotent nhưng không lưu lại trạng thái A hiện hành. Có thể bỏ qua mâu thuẫn tái xuất hiện hoặc giữ nhiệm vụ mở sau khi đã giải quyết.
- Sửa research_completion_ledger.py (3a98d550ceb220e66e3c8b53cca79467b13cfbc1): chỉ trạng thái hiện hành giống nhau mới idempotent; chuyển tiếp mới nối định danh record trước và giữ lịch sử. Test 812aeb5d7b8dd4769b88604a5ec42dc87fac1cb8: A→B→A, mở lại sau xác minh, khôi phục ledger, giữ test đồng thời. Chưa xác nhận PASS tại thời điểm ghi.
- Hồi quy 5 lane target d15e441f2a61d190e394301e2a29f54b4c2b031d, thêm V23/advisory/free advisory/completion ledger và kiểm tra bảo mật danh tính/xóa tài khoản. Launch 90e3f78cad35c5e474ded93595eb82558a858892, run 47778925543: prepare PASS, các lane chạy/chờ. Kết quả 5/5 PASS trước đó không thay cho phiên bản này.
- Vercel production quan sát READY trên main 26741f5af42061dec62436bff87c346d41d35ba7, không phải bản tích hợp. Khóa phạm vi 1.0, không merge/deploy. Còn các cổng dữ kiện/chiều sâu, 26 runtime, lưu trữ bền vững, tham vấn live và ngân sách, xác minh/OAuth/Champion, UI duyệt, bảo mật/tốc độ/khôi phục production, pilot. Không tăng số hồ sơ xác minh; không gọi API AI trả phí.
