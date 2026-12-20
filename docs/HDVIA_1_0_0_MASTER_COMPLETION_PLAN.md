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

### Đồng bộ nền tảng bản đồ và cổng nghiệm thu (17/12/2026)
Mốc trước thay đổi: af9e9ec3445dcc0a50204c9646e3c2eef1d376ac, CI 49960338402 PASS. Kế thừa adapter/bộ não và luồng Hành Trình AI hiện có; không tạo kho hoặc quyền mới.
- Dùng cùng quy tắc geocode_exact/định danh Việt Nam trong enrichment và Journey Data Fusion; từ chối tọa độ không hữu hạn hoặc ngoài miền hợp lệ. Kết quả Nominatim dạng danh sách được chuyển thành tham chiếu ứng viên, giữ ID nguồn, không thành tri thức duyệt.
- Ứng viên dọc đường dựa trên hình học định tuyến đã khớp thứ tự hai đầu, không dùng đường chim bay thay đường bộ. Giới hạn số điểm/catalog và số phép chiếu, nếu vượt ngân sách thì giữ HOLD, không cắt tuyến ngầm. Kết quả chỉ là tham chiếu gần hình học, không chứng minh địa giới đi qua, không công nhận dịch vụ hoạt động.
- Luồng tour loại hình học và số liệu của chặng khác, cổng hội thoại phân biệt thứ tự tham khảo dọc tuyến với đề xuất điểm nghỉ. Giữ kiểm duyệt admin crossings; chưa tạo bài thuyết minh tuyến đã xác minh.
- Cổng fingerprint cùng phiên bản bao phủ mã địa lý, adapter, map release/tile, luồng tour và kiểm thử. Thêm kiểm thử hồi quy vào lane offline 1.0. Không đổi cấu hình Vercel, dữ liệu nguồn, quyền đọc/ghi, cron hay dependency.

Cổng Giai đoạn 1 vẫn HOLD_FORMAL_ACCEPTANCE: chưa có bản đồ/tile release được duyệt, chưa có router production được duyệt, chưa kiểm chứng địa danh/xã phường đi qua bằng polygon được duyệt; PostGIS, MapLibre và spatial retrieval thực tế chưa nghiệm thu. Nguồn độc lập thực thi và native document còn chờ quyền và adapter phù hợp; toàn bộ phạm vi hội thoại/runtime và nhận tiêu thụ thực tế chưa được chứng minh. Không nhập dữ liệu thật, không bật live routing, chưa deploy; CI kỹ thuật không tự chuyển sang Giai đoạn 2.

Kiểm thử local Python 3.12: lane research/sync và application offline theo CI đạt 581 test + 137 subtest; hợp đồng phiên bản/khóa kho đạt, không phải CI PostgreSQL. Thử toàn bộ bộ test lịch sử ở chế độ offline bị dừng sau 100 giây (đã có fail/error, chưa có tổng kết); lỗi đầu tiên qa_candidate_tests/test_integrated_specialist_focus.py::test_actual_geography_location_not_overwritten_by_related_pois tái hiện trên commit gốc do test đòi POI trong kho đang khóa/rỗng. Không hạ chuẩn test hoặc đưa dữ liệu thật vào để làm xanh. Cần phân loại toàn bộ test cũ và CI PostgreSQL, không đánh dấu đã nghiệm thu.

### Tiếp tục hoàn thiện cổng kỹ thuật bản đồ, tuyến và nguồn (17/12/2026)
CI 49987882917 trên commit 90cd96e0663c332b04cded1f1d1876b77522a4c0 PASS toàn bộ, gồm PostgreSQL disposable và kiểm tra kho rỗng. Không phải nghiệm thu Internet.
- Cache bản đồ/tile server được ràng buộc với định danh file và digest đã duyệt; sửa tình trạng cache thiếu file vĩnh viễn hoặc giữ bản đã thu hồi. Không tăng lượt đọc toàn bộ archive trên mỗi yêu cầu; kiểm tra lại định danh file sau khi đọc. Không tuyên bố thu hồi được mọi bản đã tải ở máy khách.
- Kế thừa STRtree của prototype offline, thêm cổng checksum release, khớp hai đầu tuyến, chỉ một lớp địa giới tỉnh hoặc xã mỗi lần, digest hình học, ngân sách giao cắt/phân đoạn và kiểm tra thu hồi. Kiểm thử polygon giả lập có thứ tự, vòng quay lại, khoảng trống, chồng lấn, sai chiều, giới hạn tải. Trạng thái REVIEW_REQUIRED/HOLD, không tự cấp quyền công bố, không lưu tri thức.
- Nối tham chiếu dọc đường của chặng đã định danh vào hồ sơ thuyết minh từng ngày và hội thoại theo tuyến; không thay thế toàn tuyến bằng bài ở điểm đầu/cuối, không dùng dữ kiện từ tham chiếu chưa kiểm chứng. Giới hạn 4 phép truy xuất chặng mỗi tour, không gọi thêm API. Adapter article giữ HOLD với quan hệ hai chủ thể khi chưa có adapter phù hợp, dù có quyền đọc bài đơn chủ thể.
- Thêm bộ kiểm thử workspace, guide followup, spatial review vào lane CI chính. Ba test lịch sử đòi dữ liệu map đã loại bỏ được đồng bộ với contract 1.0.0: bắt buộc kiểm tra nguồn cũ không tồn tại, danh mục hành chính ứng viên rỗng/HOLD, không xuất public; giữ nguyên chuẩn cũ cho release khác. Shapely 2.1.2 chỉ dùng trong CI hình học, theo pin QA có sẵn; không thêm runtime dependency. Local lane chính đạt 613 test + 137 subtest; prototype self-test 8/8 PASS. Chưa có kết quả CI commit mới tại thời điểm ghi.
- Giai đoạn 1 vẫn chưa nghiệm thu hình thức: nguồn chính thống độc lập cần native adapter và quyền khai thác thực; bản đồ release và polygon thực được duyệt, router production, PostGIS/MapLibre và scoped runtime toàn bộ chưa có minh chứng. Không nhập dữ liệu thật, không cấp quyền, không bật cron/định tuyến live, không build Vercel. Các bộ test lịch sử ngoài lane chính chưa được nghiệm thu toàn bộ.

### Rà soát hồi quy hợp đồng Giai đoạn 1 từ 08f8019 (17/12/2026)
Mốc gốc CI 49989205324 SUCCESS. Sửa bốn hồi quy tái hiện bằng test trước khi sửa:
- Hình học tuyến được cung cấp nhưng sai cấu trúc, tọa độ không hữu hạn, vượt miền hoặc nhảy kinh tuyến không được dùng để xác nhận cả khoảng cách/thời lượng. Dùng chung kiểm tra LineString 2D có giới hạn và hai đầu theo thứ tự cho lập kế hoạch dừng, chặng tour và giao cắt địa giới. Trường hợp provider không cung cấp hình học vẫn giữ hợp đồng số liệu tham khảo cũ, không tạo điểm dọc đường. Không đổi router hoặc bật live.
- Cổng adapter tham chiếu bài đơn chủ thể loại nhiệm vụ có quan hệ hoặc qualifier không hỗ trợ ngay khi lập kế hoạch, phù hợp với collector hiện hành; không mở rộng nguồn, quyền và không ghi tri thức.
- Bộ não không đánh dấu phạm vi POI đã xác minh chỉ vì có metadata hành chính hoặc tên trong catalog. Giữ kiểm thử có POI giả lập, và điều chỉnh test tích hợp lịch sử cho release 1.0.0 rỗng: bắt buộc báo thiếu POI đã xác minh; giữ chuẩn cũ cho release khác. Đưa cả nhóm specialist focus vào lane CI và fingerprint.
- Hồi quy local hai lane chính chạy offline: 625 test + 137 subtest PASS; bốn test mới đã FAIL trước khi sửa. Toàn nhóm qa_candidate_tests: 202 PASS (9 test trùng lane chính, không cộng dồn); prototype không gian 8/8 PASS. Kết quả CI mới phải xác minh riêng.

Điều kiện nghiệm thu còn thiếu theo kế hoạch (không thay chuẩn bằng số lượng test):
| Điều kiện | Minh chứng hiện có | Còn thiếu |
|---|---|---|
| 1–2. Nhu cầu bộ não và hợp đồng chung | Inventory 8/12/10/28/11 và kiểm thử đại diện, scope/qualifier, version fingerprint | Receipt thực thi đủ từng giao diện, đa đối tượng và nghiệp vụ trên runtime |
| 3, 5. Nguồn và kiểm chứng | Adapter Wiki có quyền đọc giới hạn, hai adapter tài liệu fixture độc lập, chính sách hold | Định dạng tài liệu gốc, giấy phép/quyền hợp lệ, transport được duyệt, đối chiếu nhiều họ độc lập theo đúng thẩm quyền |
| 4. Định danh và bản đồ | Cổng release, tham chiếu theo hình học, prototype giao cắt polygon | Release/tile và polygon duyệt, danh mục xã/phường chính thức, router được duyệt, đối chiếu địa giới thời gian, PostGIS/MapLibre tích hợp thực |
| 6–7. Kho và truy xuất | PostgreSQL disposable, giới hạn scope, thu hồi, thử 1 triệu dòng ứng viên giả lập ở CI gốc | Kho thực với quyền tách biệt, workload đại diện, FTS/hybrid/graph theo benchmark và scoped conversation đầy đủ |
| 8–9. Đồng bộ và tự học | Test replay, backpressure, revision/dispatch, feedback/recovery trong QA | Receipt tiêu thụ thực tế trên từng handoff, tải nhiều worker và runtime, đánh giá độc lập/rollback toàn chu trình |
| 10. Hồi quy và nghiệm thu | Lane kỹ thuật 1.0 và các fixture cô lập | Phân loại và chạy lại toàn bộ test lịch sử tương thích khóa dữ liệu; đo tải đại diện, kiểm thử nguồn và bản đồ thật sau cấp quyền |
Giữ HOLD_FORMAL_ACCEPTANCE; không nhập dữ liệu thật, thay main, deploy Vercel, mua dịch vụ hay tăng quyền. Không chuyển sang giai đoạn 2 chỉ vì CI xanh.

### Hồi quy nền tảng từ 1252128 (17/12/2026)
- CI mốc 1252128: 653 test + 137 subtest PASS (49991042967). Hồi quy rộng ở mốc đó dừng tại 12 lỗi; cả 12 tái hiện trên baseline trước đó, chưa phải toàn bộ lỗi của suite.
- Đối chiếu hành chính rỗng trả HOLD_NO_REVIEWED_DATA thay vì NOT_FOUND; fixture địa giới giả lập kiểm tra chia/tách, đối chiếu một-một và không tự gán. Test kho thực vẫn kiểm tra rỗng.
- Tách lỗi đọc hai packet metadata độc lập: thiếu bản duyệt lịch sử không được làm mất ứng viên hợp lệ, không cấp quyền đọc, ghi hay xuất bản. Fixture publisher giả lập kiểm tra scope, trạng thái thu hồi, digest và Merkle; không phải chứng cứ nguồn thật.
- Sửa hồi quy xưng hô chế độ khám phá gia đình. Giữ test nội dung, phạm vi và kiểu xưng hô thay vì bắt buộc một cụm từ cũ.
- Đồng bộ mock định tuyến nguồn với chủ sở hữu registry hiện hành; mock truy xuất ma trận 60 câu với chữ ký scoped hiện hành; dùng fixture riêng để kiểm tra seed staging bị cách ly dù kho thật rỗng. Không hạ tiêu chuẩn, không nạp lại dữ liệu.
- Đưa các nhóm hồi quy trên vào CI chính và fingerprint. Local 672 test + 137 subtest PASS (bao gồm 12 bài từng fail); cần xác minh CI PostgreSQL và tiếp tục suite lịch sử rộng, không suy diễn hết lỗi từ nhóm đầu. Giữ HOLD_FORMAL_ACCEPTANCE, các điều kiện nguồn/bản đồ thật, runtime, independent quality và vận hành chưa được nghiệm thu. Không mở khóa, deploy, tăng quyền hay đổi main.
