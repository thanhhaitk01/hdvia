# HDVIA 1.0 — Khôi phục điều kiện hồi quy, khép cổng delta B2
Ngày 19/12/2026. Mức tư duy đề xuất High. Không tổng nâng cấp hoặc mở giai đoạn 5.
 
## Đích và chứng cứ đã xác minh
- Nền GitHub: 5411ca69c1fbeb0e042721a084b53f8f465345bf; 1.0 và qa/issue-59-release-gate cùng SHA khi đối chiếu. main thực tế 6bc01b54c0b86b1930ce797ff343950646b6a873, PR #62 draft. Ứng viên cục bộ được báo cáo: 3a5722611a7f71da7af502ec02f19687a88c1109; GitHub chưa có commit này. Codex phải bảo toàn exact commit/bundle và workspace đang giữ JUnit; không khởi tạo lại công việc.
- Kết quả báo cáo đối chứng: nền 3278 PASS / 234 FAIL / 17 SKIP = 3529; B2 3280/233/17 = 3530; ứng viên cuối 3283/230/17 = 3530. 7 ca đổi kết quả pass khi rerun riêng; nội dung từng ca chưa kiểm độc lập. Không gọi 230 FAIL là lỗi mới, không tự chuyển bất cứ FAIL/SKIP nào thành PASS.
- Mốc 3529/3529 của 5411ca69 chưa có JUnit gốc được xác minh lại. CI 50458136807 chỉ có 1185 lượt PASS và 192 subtests, không artifact (không thay thế full regression).
- Báo cáo đánh giá độc lập e4fdc04 từng ghi 3448/3448 non-PG (3354 clean + 94 history), STOP 210/210, Self-QA 21/21; PG79 không được máy QA chạy độc lập. Có 2 test mới từ e4fdc04 đến 5411ca69, diff GitHub đã xác minh: tests/test_journey_issue59.py::test_saved_supplied_tour_keeps_unverified_routes_and_dates_out_of_summary và tests/test_phase2_journey_evidence_flow.py::test_reopen_supplied_tour_keeps_dates_and_identification_without_provider_observations. Runner và manifest lịch sử không đổi trong diff đó. Kỳ vọng 3356 clean+94 history+79 PG=3529 ở bản nền; kiểm bằng collect-only, không suy diễn PASS. Ứng viên cuối báo 3530, giải trình lệch đúng node.
 
## 1. Fixture gốc: đã tìm lại, không cần tái tạo
Hai tệp riêng trong Library của chủ dự án (được chỉ định trực tiếp trong lời giao nhiệm vụ; tuyệt đối không commit bản rõ, không tải sang công cụ công khai):
- hdvia-selfqa-83-consolidated-review.json — 390733 bytes — SHA256 615132b3295c94d6636d4ed8be68df7a6500fbba8154639b31b07e047dfa7138
- hdvia-selfqa-83-staged-review.zip — 27379 bytes — SHA256 54a0d75ccd96230e3935d34aae6b6f1412713d3810c4a678f46431e3292fedd8
Đã kiểm đúng byte/digest từ workspace QA đối chiếu SEALED_FILES ở SHA nền. Ngay đợt rà soát này, chạy hàm import_batch nguyên văn của 5411ca69 cùng module phụ thuộc, cấm socket qua audit hook, trong thư mục disposable: 83 task, 53 ứng viên ghi mới, replay bỏ trùng 53, 121 dòng, 0 provider call, 0 production write, 0 verified/published/retested mới, formal LOCKED. Đây là phép chứng minh import trực tiếp, **không phải** lượt chạy pytest 21/21 mới. Các tệp chỉ dùng QA, không được vào kho vận hành.
 
Khôi phục bằng tệp nguyên byte từ Library/private fixture storage đã được phê duyệt. Dir 0700 ngoài checkout; file 0400; canonical filename; xác thực size/hash; set HDVIA_REVIEW_FIXTURES. Nếu chưa lấy được fixture thật, HOLD phần đó, không dựng fixture giả và không thay checksum. Trước khi làm gì khác chạy:
 
    python -m pytest -q --disable-socket tests/test_selfqa_review_batch_import.py
 
21/21 expected. 17 ca phụ thuộc fixture có thể là các SKIP đã gặp, cần xác minh node IDs và lý do từng ca từ JUnit chứ không mặc định.
 
## 2. Khôi phục harness chính thức, không dùng pytest trần
Đọc exact SHA docs/PHASE1_REGRESSION.md, qa/phase1_regression.py, tests/conftest.py, .github/workflows/hdvia-clean-foundation-1-0.yml, requirements.txt. Reference SHA 5411ca69; đối chiếu diff ứng viên.
- Python 3.12, requirements.txt đúng SHA. CI thêm pytest==9.0.2, shapely==2.1.2, pytest-timeout==2.4.0, pytest-socket==0.7.0. Record versions, platform, locale/DB UTF-8, CPUs, workers, hashes; không thay dependency để xanh.
- Git checkout đầy đủ metadata, tracked tree sạch và đúng SHA; kiểm git object archive fbb48feb77a8b6c884c0411d51c797c4d8f61030. Không chạy kiểu archive thiếu Git cho các test cần HEAD. Không mô phỏng hoặc sửa SHA.
- 94 node lịch sử theo qa/phase1_historical_cases.txt, 73 blob path theo qa/phase1_historical_inputs.txt. Dùng nguyên helper history() từ runner để ghép các blob vào bản sao tạm riêng ngoài repo, phân tích media literals, chạy **code hiện tại** với pytest -p qa_media_fixture, --disable-socket. Không đưa data lịch sử vào clean/PG.
- Lanes clean riêng cả cây copy; PostgreSQL dùng disposable PG16 UTF-8 loopback, hdvia_test (quyền tạo DB test), HDVIA_QA_POSTGRES_PORT/PASSWORD test-only, HDVIA_QA_REQUIRE_POSTGRES=1, HOST=127.0.0.1. PG18 riêng cho B2. Không dùng Neon/DSN thật. Không chạy PG trên bản thiếu Git.
- Runtime, GitHub/Vercel/Neon thật và admission giữ HDVIA_AUTOMATION_STOP=1. Trong full regression dùng đúng allowlist env của runner (PATH, HOME, LANG, LC_ALL + các flags file backend và live off; PYTEST_DISABLE_PLUGIN_AUTOLOAD=1; pytest_socket/pytest_timeout nạp explicit). Không ép STOP=1 hoặc HDVIA_RUNTIME_ROOT toàn test process trái với fixture; các ca positive tự thiết lập flags bằng monkeypatch cục bộ và sandbox socket. Tuyệt đối không tắt STOP chính thức, không bật worker thật, không bỏ chặn mạng. Chạy STOP riêng ≥210/210.
- Timeout hợp đồng 45s; không kéo dài để che lỗi. Nếu chênh lệch tải CPU/race: chạy riêng cùng ngưỡng, lưu cả lượt lỗi và rerun, phân loại flake. Không gộp số ca rerun để làm xanh full suite.
 
## 3. Delta: làm việc theo JUnit, không lặp full ngay
1. Trước khi sửa: mở toàn bộ JUnit, groups.json, logs, summary.json ở lượt đối chứng 3a572261 và nền; lưu copies/checksum, parse từng node ID, occurrence, lane, failure/error/skip message/trace. Tạo bảng 230 FAIL+17 SKIP (247 node, nếu identity trùng phải điều tra) và đối chiếu 234+17 nền, 7 ca đổi kết quả. Kết quả thực tế dùng JUnit, không suy đoán số lượng theo nhóm.
2. Gán nhóm dự kiến: MISSING_SEALED_FIXTURE, MISSING_HISTORICAL_INPUT_OR_GIT, STOP_ENV_MISMATCH, QA_CONFIG/DEPENDENCY/PG, SOCKET_CONTRACT, TIMEOUT/RACE, ASSERTION_OR_CODE, UNCLASSIFIED. Đây chỉ là giả thuyết cho tới khi tái hiện và xác minh.
3. Làm preflight, sealed module, validate archive + collect-only. Dùng partition()/history()/matches() của harness để rerun danh sách thất bại/bỏ qua trong đúng lane. Nếu cần driver chọn node, để ngoài source, không thay runner chuẩn và không thay collection, assertion, test ids, flags, timeout hoặc fixture. Không dùng lịch sử trong clean. Chạy hai SHA cùng điều kiện. Khi phát hiện lỗi mã thật, test đỏ → sửa tối thiểu trên ứng viên → test xanh và kiểm liên quan. Không lặp vô hạn hoặc sửa mã chỉ để đạt chỉ số.
4. Khi toàn bộ failed/skipped đã có root cause và targeted rerun hợp lệ, chạy chính thức một full regression trên HEAD ứng viên cuối:
 
    python -m qa.phase1_regression ../phase1-results-final --workers 4
    node --test tests/*.cjs
    node --test qa/*.test.cjs
 
   Output mới (không ghi đè), 4 workers hoặc 6 nếu tài nguyên cho phép; xác minh exact identity; manifest tree==HEAD. Nếu thất bại mới, xử lý delta, sau khi sửa mới chạy lại full final. Không dựa trên cộng số ca từ rerun để thay thế full report.
 
## 4. Cổng bàn giao
- Nghiệm thu kỹ thuật đại diện 28 quy trình/11 bàn giao/10 nhóm công nghệ từ components và execution observations đúng SHA; không tự tuyên bố 28 vòng thật trên Internet. B2 7/7 PG16 và PG18, UI 26/26 mỗi phiên bản, STOP 210/210, giữ ledger chưa ready. Giữ 4 historical MISSING_PROVENANCE, Safari iPhone thật, ARM64, dữ liệu thật/pilot/Project 180 bảo lưu; không dựng hồ sơ giả.
- Biên nhận cuối: exact SHA, tree, groups.json, summary.json, components.json, execution-observations.json, JUnit/log mỗi lane, JS, B2, bảng delta từng node, checksum manifest và migration delta/ACL/runbook. Lưu bộ evidence bền trong private Library hoặc artifact có kiểm soát, không chứa sealed files/credential/personal content; cho mọi lần kiểm sau truy xuất được ngay. Chỉ push 1.0 & QA fast-forward sau khi chứng minh full gates, kiểm main ref, giữ PR #62 draft và Issue #59 NO-GO. CI exact SHA, chạy theo workflow chính thức, phân biệt CI chọn lọc với full runner.
- Không reset Neon, không thay main, không Vercel, không bật cron, không kết nối Internet nguồn thật hay mở giai đoạn 5. Nếu không thể hoàn tất hãy xuất đầy đủ hồ sơ để tiếp tục chính xác; không dùng số 3529 cũ như bằng chứng độc lập.
