# HDVIA 1.0.0 — Phương án tổng hoàn thiện đã chốt 17/12/2026

Mốc xuất phát: nhánh 1.0, a81f5372b11660f4d1202260dc639278e8484dda, CI #120 PASS (49941095320). Kế hoạch và tiêu chuẩn nghiệm thu, không phải kết quả vận hành. Giữ 8 năng lực bộ não, 12 nhóm năng lực, 10 nhóm công nghệ, 28 quy trình, 11 giao diện phối hợp theo hdvia_process_registry.py. Không xây bộ máy chồng chéo.

## Nguyên tắc xuyên suốt
- AI chuyên ngành du lịch Việt Nam, lấy nhu cầu người dùng và bộ não làm trung tâm. Adaptive Knowledge Architecture: nguồn, chuẩn hóa, kiểm chứng, kho, truy xuất, điều phối và phản hồi đồng thiết kế. Một dữ kiện chuẩn, nhiều bộ phận sử dụng; tách tham khảo, ứng viên, tri thức duyệt, chỉ mục dẫn xuất và dữ liệu biến động.
- Ưu tiên nguồn chính thống miễn phí đúng thẩm quyền, chủ đề và quyền khai thác; mở rộng đa hệ sinh thái, không bắt buộc Wiki. Nguồn mới không tự cấp quyền đọc/ghi/xuất bản. Phân biệt giấy phép, chi phí, kết nối, độ tin cậy, tính độc lập tài liệu gốc; không đếm nguồn sao chép là độc lập. Tôn trọng giới hạn truy cập, bản quyền, quyền riêng tư.
- Phạm vi toàn quốc: 34 tỉnh/thành, xã/phường/đặc khu, tuyến/điểm, vùng tự nhiên, lịch sử địa giới, đối tượng/quan hệ; 40 chủ đề/266 facet hiện có, mở rộng theo nhu cầu và độ phủ xác minh, không giới hạn bằng Self-QA 300 câu. Không giả định mọi facet áp dụng cho mọi đối tượng. Danh mục cấp xã hiện rỗng, chờ đối chiếu và quyền nhập chính thức.
- Hợp đồng định danh, chủ đề, không gian, thời gian, quan hệ, bằng chứng, quyền và revision thống nhất. Release 1.0.0; protocol/schema riêng phải tương thích, có kiểm thử, không đổi nhãn phiên bản thay cho đồng bộ.
- CPU-first, hardware/model/provider-agnostic; ưu tiên x86-64/ARM64, lõi không bắt buộc GPU, cổng mô hình mở; không khẳng định tương lai chỉ còn CPU.
- Vercel + Neon/PostgreSQL hiện có, trần tổng chi phí 100 USD/tháng; chưa mua dịch vụ, máy chủ GPU/CPU, Redis/Kafka/Neo4j/vector DB. Mã nguồn mở không đồng nghĩa chi phí vận hành bằng 0.
- Chỉ cập nhật nhánh 1.0; giữ main, khóa dữ liệu, quyền nguồn, cách ly QA/Production. Không deploy, migrate Production, bật cron hoặc tăng quyền khi chưa qua cổng duyệt. Một ứng viên thống nhất; nếu lỗi nghiêm trọng phải sửa và triển khai lại. CI xanh không đồng nghĩa nghiệm thu Internet.
- Mỗi giai đoạn là một khối thống nhất, có bước phụ thuộc, kiểm thử trung gian, hồi quy toàn khối, mốc commit và bằng chứng; không coi tên công nghệ hay số lượng test là chứng minh vận hành.

## Giai đoạn 1 — Tổng nâng cấp nền tảng tri thức thích ứng
1. Rà soát nhu cầu dữ liệu 8 bộ não và bộ phận sử dụng, lập bản đồ giao diện/chủ sở hữu.
2. Hợp đồng chung: research demand entity/topic/facet/related entity/claim slot/period/scope; chuẩn observation/provenance, quyền, trạng thái, revision, schema và fingerprint.
3. Tìm nguồn theo nhu cầu; ưu tiên chính thống đủ điều kiện, nguồn độc lập, địa phương/khoa học/chuyên ngành và tri thức mở. Tự phát hiện, lưu tham chiếu, xét điều kiện và adapter trước khi thực thi; adaptive routing/fallback, ghi nhớ hiệu quả.
4. Định danh toàn quốc, tên cũ/mới, địa giới theo thời gian, tuyến liên tỉnh, lớp địa lý; nghiên cứu theo địa phương, tuyến, chuyên đề, người dùng, độ mới và phản biện. Không tạo canonical entity chưa xác minh.
5. Chuẩn hóa đa nguồn và kiểm chứng phân tầng đúng đối tượng/chủ đề/thời gian/thẩm quyền; phân biệt dữ kiện, diễn giải, quan hệ, ảnh và dữ liệu biến động. Không ép dữ liệu theo Wiki hoặc bỏ kiểm duyệt.
6. Kho PostgreSQL thống nhất: vùng tiếp nhận (catalog/reference/candidate), chuẩn (entity/claim revisions/relation/spatial/temporal/provenance), phục vụ (derived indexes). Nghiệp vụ, kinh nghiệm, live TTL và bộ nhớ/tác vụ tách logic. Kế thừa kho, không trùng quyền quản lý dữ kiện; read/write role riêng. Thu hồi lan truyền, không dùng cache sai.
7. Scoped SQL theo entity/topic/period/relation, PostgreSQL FTS, incremental indexing, ưu tiên exact typed retrieval; không tải lại cả kho mỗi revision. Hybrid RAG/pgvector và GraphRAG tinh gọn theo benchmark, chất lượng và chi phí.
8. Event-driven synchronization, transactional outbox hoặc atomic equivalent, dedup/idempotency, checkpoint, bounded parallel, backpressure, circuit breaker, retry/cooldown. Ưu tiên người dùng, giữ công bằng nghiên cứu nền, chống backlog/lỗi DB/worker; xác nhận tiêu thụ thực tế.
9. Feedback câu trả lời vào nghiên cứu; phân biệt missing evidence vs not rendered, học hiệu quả nguồn, tự học trong quyền được duyệt; tiến hóa review/rollback/regression, không tự tăng quyền.
10. Bundle fingerprint, kiểm thử hợp đồng, tắt Wiki, đa nguồn độc lập, đổi nguồn, tải/lỗi/recovery, scoped retrieval tới 1 triệu dữ kiện mô phỏng nếu môi trường cho phép; thu hồi và đánh giá câu trả lời. Ngưỡng hiệu suất cần đo, không cam kết tuyệt đối.

## Giai đoạn 2 — Tổng hoàn thiện trí tuệ và nghiệp vụ
- Tổng đồng bộ bộ não: nhận diện, lập luận, nghiên cứu sâu, phản biện, giải thích/quan hệ có căn cứ; hybrid/neuro-symbolic AI, Hybrid RAG, GraphRAG tinh gọn, model gateway.
- Ngôn ngữ tự nhiên/đa ngôn ngữ, narrative intelligence, thuyết minh trên xe/tại điểm theo khách/thời lượng; không bịa, đánh giá chất lượng độc lập.
- Hành trình, bản đồ/tuyến, thời tiết, giao thông, cảnh báo, phương án B, dịch vụ, hình ảnh đúng định danh/quyền; báo unavailable/stale thay vì giả dữ liệu; vòng tự học khép kín.

## Giai đoạn 3 — Tổng hoàn thiện giao diện
- Giữ logo, navy/cyan, header, bốn ô trang chủ, ảnh nền đã duyệt chỉ trang chủ; trang làm việc nền trơn. PC Hành Trình AI hai cột chat + panel ngữ cảnh; mobile ưu tiên chat.
- Đăng nhập/đăng ký, phân quyền/verified HDV, kho kinh nghiệm, cộng đồng, khám phá, quản trị (8/12/10/28, nguồn/kho/QA/chi phí/bảo mật); không lộ log. Kiểm thử PC/mobile/Safari, truy cập, tốc độ.

## Giai đoạn 4 — Tổng đồng bộ và nghiệm thu kỹ thuật
- Version 1.0.0, fingerprint/dependency/migrations, 8/12/10/28 và 11 handoff. Contract/integration/regression/security/role/privacy/fault/recovery/load/CPU compatibility; giám sát có kiểm soát, OpenTelemetry khi cần.
- Đánh giá chất lượng thực tế ngoài Self-QA; phân biệt offline, isolated DB, runtime, independent quality. Dừng nếu gate không đạt.

## Giai đoạn 5 — Triển khai và nghiệm thu Internet
- Vercel/Neon/chi phí, backup/restore, migration staging trước production, read/write role riêng, secret store; ứng viên thống nhất, tên miền HTTPS, PC/mobile/login.
- Chỉ kích hoạt cron, nghiên cứu, nguồn, nhập dữ liệu và quyền ghi đã duyệt, theo giới hạn tốc độ/chi phí. Kiểm tra nguồn tới câu trả lời, cập nhật/thu hồi, thuyết minh, hành trình; giám sát tải/ổn định/phục hồi. Chỉ phát hành khi nghiệm thu, không tự gắn main hay mở khóa.
- Độ phủ toàn quốc là mục tiêu phát triển liên tục, không hứa đầy đủ ngay. Phân biệt hoạt động bình thường với hoàn thành mọi chủ đề.

## Giai đoạn 6 — Project 180 sau nghiệm thu
ONNX Runtime, GGUF/llama.cpp, quantization, CPU/GPU/NPU adaptive compute, multimodal AI, neural TTS, Edge AI, agentic execution: thử theo benchmark chất lượng/bộ nhớ/latency/chi phí, chưa bắt buộc dependency. Kiến trúc mở, độc lập phần cứng/mô hình, tiến hóa kiểm soát.

## Tham chiếu
W3C DCAT/PROV-O; Google SRE overload; AWS transactional outbox; Microsoft GraphRAG (phương pháp, không nhập nguyên framework); PostgreSQL FTS/index, pgvector; OpenTelemetry; ONNX Runtime. Tham khảo công khai, không phải hợp tác trực tiếp hoặc chứng nhận.

## Tiến độ
Giai đoạn 1 bắt đầu: hợp đồng advisory và routing chung giữa planner/collector, giữ nguyên quyền. Scoped article, nguồn chính thống thực thi, kho và truy xuất còn cần nâng cấp, chưa nghiệm thu. Giai đoạn 2–5 chưa nghiệm thu theo kế hoạch mới; 6 sau phát hành.

### Tích hợp tiếp theo
Hàng đợi xét duyệt dùng lead đúng phạm vi từ catalogue hiện hành và đa dạng họ nguồn theo mức ưu tiên; không nhận URL hoặc quyền từ advisory do caller gửi. Đây là định tuyến xét duyệt, chưa kích hoạt connector chính thống hay đọc nội dung. Các mục kho và truy xuất vẫn chờ triển khai.

### Kho tri thức — bước truy xuất phạm vi (QA)
Bổ sung migration chỉ mục entity/topic, đọc đúng cặp và revision trong cùng snapshot, chống thu hồi/moved scope, giới hạn số dòng fail closed. Dùng cùng bộ tổng hợp facet trong thử nghiệm QA riêng, không thay runtime Production, không cấp quyền mới, không nhập dữ liệu thật. CI chỉ dùng fixture giả lập trong PostgreSQL dùng một lần. Chưa nghiệm thu hiệu năng quy mô lớn, quan hệ/giải thích, đồng bộ request và cutover.

### Mở rộng truy xuất QA cho bộ não
Sau CI #123 PASS, mở rộng cùng snapshot sang đối tượng và đồ thị quan hệ đã kiểm chứng, sử dụng GIN containment và giới hạn đầu vào/đầu ra; giữ chung bộ tổng hợp và quy tắc thu hồi. Kiểm thử so sánh kết quả cũ/mới trên fixture giả lập, không thay runtime, không nhập dữ liệu thật. Chưa nghiệm thu tải lớn, kế hoạch truy xuất đầu cuối và quyền Production.

### Điều phối nguồn — kho và phục hồi (QA)
Sau CI #124 PASS, bổ sung high-water cho sự kiện kho chưa đồng bộ trong shared QA: kiểm tra trước khi bắt đầu nhiệm vụ/ghi attempt, replay tối đa một lô qua consumer cũ mỗi chu kỳ, ngừng nhận nhiệm vụ mới nếu vẫn bão hòa. Không thay đổi quyền nguồn, không đồng nghĩa xác nhận bộ não đã tiêu thụ, không phải quota phân tán hoặc ngân sách tiền. Event sai thứ tự phải chờ đối chiếu/khôi phục dữ kiện qua đường đã duyệt; không bỏ qua để giải nghẽn. Fixture dùng DB một lần, không đưa dữ liệu thật. Chưa kiểm chứng tải lớn và vận hành Production.

### Tổng đồng bộ phạm vi nghiên cứu – bằng chứng – tự học
Sau CI #125 PASS, chuẩn hóa qualifier (thời kỳ, năm sự kiện, phạm vi, đơn vị, claim slot) xuyên planner, source intake, feedback, completion, memory, durable handoff và recovery. Giữ ID cũ cho nhiệm vụ không qualifier; không tự chuyển dữ kiện có qualifier thành claim chung; adapter article không hỗ trợ phải hold. Không tăng quyền, không dữ liệu thật. Đây là đợt đồng bộ kỹ thuật, chưa nghiệm thu toàn Giai đoạn 1: còn adapter đa nguồn thực thi, scoped request toàn trình, benchmark, khóa/độ phủ, đối chiếu toàn khối.

### Truy xuất từ lập kế hoạch đến tổng hợp (QA)
Sau CI #126 PASS, thử nghiệm lập kế hoạch bằng đúng đối tượng đã nhận diện, không xây global index; tổng hợp theo facet/subject/graph cùng generation và kiểm tra lại generation sau tổng hợp. Nếu kho thay đổi giữa các bước thì dừng, không trộn phiên bản, không fallback. CI thử 20.000 dòng ứng viên giả lập không liên quan trong PostgreSQL dùng một lần, in thời gian đo, kiểm tra thu hồi giữa hai bước. Chưa phải benchmark 1 triệu dữ kiện, chưa tích hợp toàn bộ conversation runtime, chưa mở dữ liệu/Production. Còn đa nguồn thực thi, đồng bộ vòng tự học và nghiệm thu tổng thể.

### Đợt tích hợp các trọng tâm còn lại (QA)
Mốc CI #127 PASS. Cổng article tương thích nhiều adapter cố định; giữ Wikipedia mặc định, Wikivoyage chỉ theo allowlist rõ ràng đã có quyền đọc, hai nguồn vẫn cùng họ Wikimedia. Nguồn chính thống độc lập chưa có quyền truy xuất tài liệu/adapter phù hợp nên giữ HOLD; không coi danh mục hay metadata là nguồn tự động thực thi. Sửa đường ordinary collector thiếu registered diagnostics và hold qualifier không có adapter tương thích. Nối xác nhận tiêu thụ tri thức của shared QA vào truy xuất có giới hạn cùng generation, lưu chế độ đọc nhưng vẫn yêu cầu retest toàn câu trả lời. CI kiểm thử 1 triệu dòng ứng viên giả lập không liên quan, không phải 1 triệu dữ kiện thật/đã duyệt, so kết quả và thu hồi; không nhập nguồn thật. Không nghiệm thu Production, không mở khóa, không deploy. Cần kết quả CI, thử quyền/adapter nguồn độc lập được duyệt, truy xuất toàn bộ conversation và các điều kiện nghiệm thu theo kế hoạch. Không tự sang giai đoạn 2.

### Mốc kiểm thử và hội thoại theo phạm vi (17/12/2026)
CI #128 (49958520874), commit 0fac0132bef1ba318457ce1c638ceab8f9ffe509: 354 + 172 + 26 = 552 test PASS, 137 subtest PASS; một lượt đo 1.000.000 dòng ứng viên giả lập không liên quan, 1 dòng public khi lập kế hoạch, 1 dòng khi tổng hợp, 20,79 ms, không tải toàn kho. Không phải benchmark Internet, không phải một triệu dữ kiện đã kiểm chứng. 28/28 quy trình, 10/10 nhóm công nghệ, 11/11 handoff có test đại diện PASS, formal acceptance NOT_VERIFIED.
Mở rộng retest hội thoại thực tế trên cùng cơ chế frozen selection/dispatch, chỉ cho câu hỏi ổn định một đối tượng/chủ đề đơn giản trong CI 1.0 và DB disposable; sử dụng bounded subject snapshot, không đọc toàn bộ kho, so sánh generation và dispatch trước/sau; nếu đổi phiên bản, không trả nội dung cũ. Không bật đường mới trên Production. Chưa nghiệm thu toàn bộ hội thoại nhiều đối tượng/nghiệp vụ, không độc lập nguồn chính thống thực thi khi chưa có adapter/quyền đọc được duyệt. Giữ khóa dữ liệu và không build.

### Hai trọng tâm tiếp theo
CI #129 PASS. Mở rộng frozen scoped conversation QA cho câu so sánh rõ hai đối tượng và các chủ đề ổn định, giữ kiểm tra generation và dispatch, không mở rộng sang yêu cầu vận hành hoặc quan hệ chưa có phạm vi đầy đủ. Thêm chuẩn hóa fixture tài liệu có cấu trúc cho hai họ nguồn UNESCO và Cục Di sản văn hóa, tích hợp vào collector chỉ với in-process fixture và exact disposable CI. Không có live transport, không cấp quyền tải tài liệu, không công nhận fixture là nguồn thực hay dữ kiện, không thay đổi database ngoài test. Adapter thực thi độc lập vẫn HOLD quyền truy cập và tích hợp định dạng tài liệu thật. Giai đoạn 1 chưa nghiệm thu; cần CI và kiểm tra phạm vi còn lại. Không tự chuyển giai đoạn 2.

### Cổng tài liệu và phạm vi hội thoại mở rộng
CI #130 PASS (49959828214), 554 test và 137 subtest; một lượt đo 1 triệu dòng giả lập 23,41 ms. Bổ sung giải mã byte XML/CSV theo schema export thử nghiệm có digest, giới hạn kích thước và kiểm tra chống dữ liệu sai cấu trúc; không có network transport, không khẳng định định dạng gốc của UNESCO/Cục Di sản, không nhập dữ liệu thật. Mở rộng thử nghiệm cùng engine hội thoại cho câu hỏi lịch sử-văn hóa và bản nháp thuyết minh theo một đối tượng; đối chiếu full/scoped, không coi thuyết minh nháp là hoàn chỉnh. Cần CI xác nhận, native document/rights và runtime toàn bộ vẫn HOLD. Không tự cấp quyền, không triển khai Production, không chuyển giai đoạn 2 khi chưa nghiệm thu.
