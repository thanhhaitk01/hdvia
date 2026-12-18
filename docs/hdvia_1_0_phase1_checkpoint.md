# HDVIA 1.0 · Checkpoint nghiệm thu kỹ thuật

| Cổng | Trạng thái |
|---|---|
| Giai đoạn 1 | **HOLD**. Thiếu hai hiện vật niêm phong cho 17 ca và thiếu bằng chứng vận hành toàn khối của 28 quy trình. |
| Giai đoạn 2 | **HOLD — chưa mở cổng**. Các kết quả HDV bên dưới là đường cơ sở chẩn đoán. |
| Vận hành Production | Ngoài phạm vi kiểm thử. |

## Phạm vi và truy nguyên

- Repository `thanhhaitk01/hdvia`, nhánh `1.0`. HEAD ban đầu trùng commit nền `8e24951f23fe9b7a37b286e4092e3a94cac395ec`. Commit mã nguồn kiểm thử cuối `dd4690c78ad442bbfc3dbf982060dc4a7ad2d4df`, cây Git `3b4dd9e4054a8dbc83e3aed9d20234deea0d417d`. Hai commit trước đó là `92f904cbf7a29b81ffd476a7c656485b9295db4c` và `2163288cf8e301604d82c34f70d787c57ae75f96`. Commit chứa báo cáo này bổ sung hồ sơ bàn giao.
- Lịch sử gần nhất kế thừa vòng kiểm thử cách ly `dabf990`, phục hồi đóng lô `b79945b`, bảo toàn phản hồi lô cũ `b4d37bf`, fixture hai nguồn `cf74e94` và cổng bản vá giới hạn `8e24951`.
- Python 3.12.14, Node 24.22.3, PostgreSQL 16 trong Docker qua loopback, trình chạy `qa.phase1_regression` với 6 lane ở commit nền và 4 lane ở lượt ứng viên cuối. Bộ kiểm thử lịch sử khôi phục riêng các fixture đã ghim tại `fbb48feb77a8b6c884c0411d51c797c4d8f61030`. Cổng phiên bản kiểm tra Python, các gói trực tiếp và nhận dạng sản phẩm 1.0.0. Hash bundle ứng viên `14dd35f815e00d8b0e2453092138cdb3a5635b98548f614338885fee83a34635`.
- Kho dữ liệu chỉ dùng dữ liệu tổng hợp trong môi trường dùng một lần. Không có thao tác với Vercel, Neon Production, cron Production, main hoặc kho tri thức chính thức.

## Kết quả hồi quy và GitHub Actions

| Lượt chạy | PASS / tổng Python | FAIL | ERROR | SKIP |
|---|---:|---:|---:|---:|
| Nền `8e24951` | 3.281 / 3.298 | 0 | 0 | 17 |
| Ứng viên `92f904c` | 3.281 / 3.299 | 1 | 0 | 17 |
| Sau sửa khóa `2163288` | 3.281 / 3.299 | 1 | 0 | 17 |
| Sau tối ưu `dd4690c` | 3.282 / 3.299 | 0 | 0 | 17 |

- Tổng Python đã bao gồm PostgreSQL và lịch sử. Lượt cuối PostgreSQL **74/74**, lịch sử **94/94**, JavaScript **24/24** và **2/2** tệp QA Node (27 kiểm tra fixture nội bộ). 17 ca trong `test_selfqa_review_batch_import.py` cùng phụ thuộc cặp tệp chưa có. Trình chạy trả về thất bại nghiệm thu vì skip. Hậu kiểm cây mã và bundle lần cuối xác nhận không đổi trong suốt lượt chạy. Các lượt trước có chỉnh sửa kế tiếp trong thời gian trình chạy còn hoạt động. Các số liệu trước lượt cuối phản ánh từng lane đã chạy.
- CI GitHub ở commit nền xác thực exact SHA và bốn nhóm bước chạy kiểm thử với lần lượt 564, 33, 311 và 38 lượt pytest đạt. Lượt này xác nhận cổng CI kỹ thuật hiện hữu ở baseline. Kết quả CI của checkpoint gắn với SHA của commit chứa báo cáo này. [CI baseline](https://github.com/thanhhaitk01/hdvia/actions/runs/50194694113) · [CI nhánh 1.0](https://github.com/thanhhaitk01/hdvia/actions/workflows/hdvia-clean-foundation-1-0.yml?query=branch%3A1.0)
- Chromium headless qua loopback kiểm tra 9 trang công khai ở 390×844 và 1440×900. 18/18 lượt trả HTTP 200, trang chủ không tràn ngang. Trình duyệt tự yêu cầu `/favicon.ico` và nhận 404. Smoke dùng SQLite dùng một lần và chặn yêu cầu ngoài origin.
- Biên nhận tổng hợp lưu kết quả từng lane, digest JUnit, định danh các ca đại diện, kết quả thử tiến hóa và số liệu benchmark. Quy trình tái lập dùng PostgreSQL loopback và các tệp niêm phong gốc. [Biên nhận JSON](../qa_reports/hdvia_1_0_phase1_checkpoint.json) · [Lệnh hồi quy](PHASE1_REGRESSION.md)

## Nguyên nhân gốc và thay đổi

| Tệp | Phát hiện và biện pháp |
|---|---|
| `qa/clean_foundation_research.py` | Lượt quét nâng con trỏ khi giữ phản hồi hoặc kiểm thử lại chưa thành công. Con trỏ nay dừng tại lô đã được kiểm tra gần nhất, trả về định danh và trạng thái cụ thể của lượt bị chặn. Các biên nhận đã lưu vẫn được dùng lại khi chạy tiếp. |
| `hdvia_evolution_control.py`, `task_checkpoint_store.py` | Guard theo ID biên nhận chỉ loại trừ bản sao của cùng đề xuất. Hai thay đổi khác digest trên cùng SHA, tệp và hàm có thể được xem như hai đề xuất độc lập. Guard theo phạm vi và truy vấn có giới hạn nay phát hiện xung đột, kể cả với biên nhận định dạng cũ. Mỗi đề xuất vẫn có biên nhận bất biến. Đề xuất cạnh tranh trả về `HOLD_COMPETING_PATCH_REVIEW`. Bất đồng digest nền trả về HOLD riêng. |
| `qa/evolution_safety.py` | Vị trí AST của Python dùng dòng LF. Việc tách chuỗi theo dấu phân cách Unicode trước đây có thể lệch vị trí. Sau khi dựng lại method, phần thụt lề cũng được tính vào giới hạn 65.536 byte UTF-8. |
| `qa/evolution_patch_trial.py` | Nền tảng chỉ thử predicate nhận diện yêu cầu tuyến thay thế. Bổ sung thử nghiệm cố định cho nhận diện thế hệ nghiên cứu, mỗi nhóm có bộ ca, SHA, một biến thể hồi quy bị từ chối và chạy lại biến thể trước trong namespace cách ly. |
| `vercel_automation_tick.py` | Trong lượt hồi quy ứng viên đầu, lần chạy lại slot vừa hoàn thành trả về `HOLD_TICK_BUSY`. Đóng socket có thể trả về trước khi PostgreSQL hủy transaction giữ advisory lock. Guard nay gửi rollback và đợi phản hồi rồi mới đóng kết nối. Ca PostgreSQL kiểm tra trạng thái phiên đã IDLE trước khi đóng, cả khi refresh ném lỗi. |
| `conversation_engine.py` | Phép dò mọi từ khóa chạy regex kể cả khi chuỗi literal vắng mặt. Lượt chạy 8 lane trên 2 CPU làm ca phân tuyến vượt giới hạn 45 giây. Phép thử chuỗi con loại trường hợp âm tính trước, còn cổng ranh giới từ vẫn do cùng regex quyết định. 10.000 câu fixture cho kết quả xếp hạng trùng khớp, thời gian CPU từ 15,061 xuống 4,152 giây trong một phép đo cục bộ. |
| `tests/test_hdvia_evolution_control.py`, `tests/test_knowledge_ledger_postgres.py` | Kiểm tra byte UTF-8 và ranh giới dòng, ba điểm gián đoạn khi quét lô cũ, guard cùng phạm vi, hai biên nhận tranh chấp và hai chu kỳ nghiên cứu–câu trả lời trên cùng ledger. |

## Bằng chứng tự khắc phục và tự tiến hóa

**27 tự khắc phục theo yêu cầu (ID lưu vết hiện hữu 28).** Các ca PostgreSQL thử nghiên cứu bị gián đoạn, đối soát đóng lô, phục hồi theo checkpoint, chặn lựa chọn quá hạn, cooldown và chống gọi lặp. Với archive, ba tình huống feedback bận, đầu vào retest thay đổi và biên nhận retest cũ đều giữ lô đang chờ. Chạy tiếp giữ nguyên nguồn, giữ số lần gọi nhà cung cấp và hoàn thành đúng lô. Luồng thời tiết dùng tick, guard chéo slot, stop và fixture riêng trên DB dùng một lần. Điều tra nguyên nhân hệ thống đa miền và worker được giám sát độc lập vẫn là cổng mở.

**28 tự tiến hóa theo yêu cầu (ID lưu vết hiện hữu 27).** Hai nhóm thử cố định cho nhận diện tuyến thay thế và diễn giải thế hệ nghiên cứu cùng đạt 6 → 7 → 8 trên tám ca mỗi nhóm. Đối chứng hồi quy còn 7 và bị loại ở cả hai nhóm. Chạy lại phương án trước xác nhận kết quả 8/8, còn digest mã nguồn không đổi. Tổng 10 lần chạy trong tiến trình cách ly mạng, PID và mount. Benchmark ghép cặp 300 ca giả lập và lịch sử nhiều vòng giữ lỗi hồi quy nhìn thấy được, kể cả điểm tổng tăng. Thử nghiệm PostgreSQL xác nhận biên nhận bất biến, guard tranh chấp và khôi phục xác nhận bị mất ở chuỗi lịch sử. Đây là bằng chứng thử các hàm cố định và chính sách xét duyệt. Thử nghiệm bản vá tổng quát, đánh giá độc lập chất lượng toàn hệ thống và quy trình giải quyết xung đột của người duyệt còn mở.

Registry và các payload/hash lưu trữ vẫn gắn `27` với PROJECT 180 và `28` với phục hồi. Báo cáo dùng tên và số theo yêu cầu lần này khi diễn giải các kết quả 27–28. Muốn đổi mã biểu diễn trong runtime cần hợp đồng có phiên bản và đọc/replay tương thích với biên nhận có định danh bằng hash, gồm `recovery_request`, `monitor-feedback` và `candidate-retest`.

## Hai chu kỳ tự học trên Shared Knowledge Ledger

1. Chu kỳ Mỹ Sơn bắt đầu từ genesis rỗng. Self-QA nhận diện thiếu đúng phạm vi và sinh kế hoạch nghiên cứu có kiểm soát. Collector giả lập cung cấp hai nguồn, hệ thống lưu chứng cứ ứng viên và revision tri thức theo quyền của fixture. Câu trả lời thực truy xuất revision, nhận trace và Self-QA chuyển sang đủ phạm vi. Yêu cầu trùng bị bỏ qua. Một nhiệm vụ chỉ được xét duyệt sinh follow-up giữ nguyên cờ cấm xuất bản, được đọc lại từ worker mới. Sau thu hồi, consumer đã chạy trước đó loại dữ kiện và kế hoạch chuyển lại sang rà soát khoảng trống.
2. Chu kỳ Hội An dùng worker đã khởi động lại và cùng Shared Ledger. Hệ thống nhận diện khoảng trống mới, thu thập và nghiệm lại dữ kiện tổng hợp của thực thể thứ hai. Câu trả lời chỉ dấu đúng revision mới, Self-QA báo `TRACEABLE_SCOPE` và loại yêu cầu trùng. Hai khóa claim khác nhau. Các bước không cấp quyền đọc nguồn hoặc xuất bản ngoài fixture.
3. Các ca tách biệt kiểm tra hiệu lực, mâu thuẫn, dòng nguồn độc lập, quyền worker, crash trước phát sự kiện, tranh chấp checkpoint và cooldown không gọi lại nguồn. Hợp đồng kết nối độc lập của toàn bộ 11 bàn giao, vận hành liên tục và kiểm toán chất lượng nội dung thực tế vẫn chưa nghiệm thu.

## Bảng 28 quy trình

Cột ID giữ mã registry hiện hữu để đối chiếu `components.json`. Mỗi hàng có kiểm thử thành phần đại diện đạt. Trạng thái dưới đây thể hiện biên thực thi quan sát được và phần còn thiếu, vì 28/28 ca đại diện chưa chứng minh 28 quy trình chạy cùng một luồng.

| ID | Trách nhiệm và đường kích hoạt hiện hữu | Bằng chứng và khoảng trống |
|---|---|---|
| 01 | Phát hiện thiếu tri thức · research theo hạn | Handoff phạm vi đúng. Worker nguồn thật còn HOLD |
| 02 | Tìm đầu mối nguồn · research theo hạn | Kế hoạch và fixture được kiểm soát. Chưa nghiệm thu đọc nguồn ngoài |
| 03 | Kiểm chứng chứng cứ · review | Chuỗi Shared Ledger/nguồn tổng hợp. Cổng công bố riêng |
| 04 | Định danh, chống trùng · review | CNS giữ ID theo chuyên gia, replay theo revision. Còn xung đột thực tế |
| 05 | Hình ảnh và quyền · review | Đối chứng metadata/pixel. Kiểm chứng ảnh thực còn HOLD |
| 06 | Độ mới · research theo hạn | Ca TTL/thu hồi. Chưa kiểm định refresh đa miền |
| 07 | Câu hỏi và nghiên cứu · yêu cầu quản trị | Queue giữ phạm vi và quyền. Chưa xác minh bộ chạy tổng quát |
| 08 | Hành trình đa điểm · yêu cầu người dùng | Cơ chế delay và tuyến. Còn đánh giá tuyến thực và bối cảnh đoàn |
| 09 | Thời tiết/rủi ro · tick và yêu cầu | Tick thời tiết giả lập, Plan B và provider hold. Chưa xác minh dữ liệu trực tiếp |
| 10 | Self-QA · CI độc lập | Trace, kiểm tra khoảng trống, đối chứng. Chưa có chấm nội dung độc lập |
| 11 | Xác minh HDV · hồ sơ quản trị | Shadow và quyền trên fixture. Còn quy trình hồ sơ thực |
| 12 | Xác minh đối tác · hồ sơ quản trị | Chặn Shopping tự duyệt. Còn xác minh dịch vụ thực |
| 13 | Giấy phép · hồ sơ quản trị | Phạm vi/thời hạn. Chưa chứng minh tái kiểm tra theo lịch |
| 14 | Vai trò tài khoản · yêu cầu quản trị | Kiểm tra quyền theo hồ sơ hợp lệ. Còn kiểm định vận hành |
| 15 | Ngân hàng câu hỏi · quản trị/cuộc thi | Kiểm tra nguồn và version. Chưa nghiệm thu ngân hàng chính thức |
| 16 | Dự thi và chấm · yêu cầu dự thi | Chấm bằng đáp án phía máy chủ. Còn tải và vận hành thực |
| 17 | Xếp hạng · kết quả thi | Kỳ, điều kiện hoàn thành, riêng tư. Còn dữ liệu vận hành |
| 18 | Điều phối song song · CI | Khớp checkpoint serial/parallel. Còn thử tải toàn khối |
| 19 | Phát hiện lỗi, đề xuất sửa · CI | Route từ Self-QA, nhánh phục hồi. Còn điều phối sự cố đa nguồn |
| 20 | Chi phí/tài nguyên · CI | Ngân sách lồng nhau có trần. Còn chi phí và p95 thực |
| 21 | Lịch/phụ thuộc · tick | Idempotency theo slot và ưu tiên. Còn điều phối nhiều lane |
| 22 | Chất lượng/phạm vi · review | Từ chối checkpoint sai phạm vi. Shared Ledger/worker còn HOLD |
| 23 | Giới hạn tài nguyên · tick | Guard nguồn/thời gian. Còn hạn mức phân tán và chi phí |
| 24 | Checkpoint, phục hồi · tick | CAS, restart, đối soát lô. Còn chuyển tiếp checkpoint thực |
| 25 | Tiến độ, hồi quy · CI | Bắt ca thụt lùi khi tổng điểm tăng. Còn ngân hàng holdout độc lập |
| 26 | An toàn, stop, quyền · tick | Stop và quyền tối thiểu trong fixture. Còn giám sát độc lập |
| 27 | PROJECT 180 · xét duyệt phiên bản | Đề xuất/biên nhận và thử cố định hai miền. `PLAN_ONLY` |
| 28 | Phục hồi giới hạn · review sự cố | Fault injection, replay, cooldown. `PLAN_ONLY` khi xét triển khai tự động |

## Mười nhóm công nghệ AI và nhóm năng lực

| Nhóm AI | Vai trò đã quan sát | Phần còn phải đo hoặc kiểm định |
|---|---|---|
| 01 · Suy luận | Luật, đối chiếu và metacognition | Độ sâu, suy luận lai và giá trị gia tăng theo ca |
| 02 · Truy xuất | Bằng chứng typed, chỉ mục và đường dẫn hai bước | Recall, độ trễ và so sánh với GraphRAG khi có căn cứ |
| 03 · Định danh | Thời gian, địa danh, ràng buộc tuyến | Trùng tên, chuỗi địa giới, tham chiếu địa lý thật |
| 04 · Ngôn ngữ | Phân tích tiếng Việt/ngữ cảnh | Từ viết tắt, hội thoại nhiều lượt, chất lượng diễn đạt |
| 05 · Thuyết minh | Bản nháp theo đối tượng, thời lượng và facet | Biên tập độc lập, dẫn nguồn, thời lượng đọc |
| 06 · Hành trình | Rủi ro, độ trễ, phương án B | So sánh phương án nhiều ngày với ràng buộc thực |
| 07 · Đa phương thức | Kiểm tra identity ảnh, mẫu phân đoạn đọc | Bằng chứng thị giác/quyền sử dụng và giọng nói |
| 08 · Kiểm chứng | Provenance, freshness, Self-QA | Đối chiếu độ chính xác và lỗi chấm nhầm |
| 09 · Điều phối | Checkpoint, sự kiện, song song, phục hồi | Giám sát độc lập, tài nguyên khi chạy đồng thời |
| 10 · Thích nghi | Lập kế hoạch, đối chứng paired benchmark | Review và thử nghiệm độc lập thay đổi đa miền |

| Năng lực | Kết quả đại diện và giới hạn |
|---|---|
| Nhận diện, suy luận, khám phá | Phạm vi/ID và câu hỏi nghiên cứu được truyền theo CNS, còn đánh giá câu hỏi phức tạp độc lập. |
| Kiểm chứng, tri thức, bộ nhớ | CAS, provenance, rút hiệu lực và truy xuất đúng revision qua hai chu kỳ. Kho chính thức chưa được nhập hoặc kiểm định. |
| Điều phối, phục hồi, tối ưu | Unit, integration, song song, fault injection và stress offline đã có. Còn p95/tải chéo và định mức chi phí thật. |
| Phản biện, công nghệ, tự tiến hóa | Có câu trả lời truy nguyên, giữ ca chưa đủ dữ kiện, cổng bản vá và so sánh theo ca. Còn chất lượng độc lập và giải quyết đề xuất chồng nhau. |

### Đường cơ sở nghiệp vụ HDV

Bộ chẩn đoán 12 ca chia sáu nhóm ý định, suy luận, thuyết minh, điều hành, phản biện và dịch vụ. 12/12 kiểm soát cấu trúc benchmark giữ đúng cờ và phạm vi dữ liệu. Số yêu cầu thực sự được đáp ứng là **0/12** khi ledger rỗng, **4/12** sau đưa fixture đã duyệt và **3/12** sau thu hồi một phần. Tác động này đo khả năng dùng và thu hồi tri thức. Thuyết minh còn giữ yêu cầu thời lượng và đánh giá biên tập. Phạm vi tham chiếu 34 tỉnh và liên kết xã/phường là kiểm thử định danh. Chất lượng tri thức toàn lãnh thổ và thể hiện chủ quyền trên bản đồ thực chưa được xác minh. Chưa có phép đo trước/sau nâng cấp Giai đoạn 2.

## Việc còn lại để mở cổng

1. Cung cấp đúng cặp `hdvia-selfqa-83-consolidated-review.json` và `hdvia-selfqa-83-staged-review.zip` theo `docs/PHASE1_REGRESSION.md`. Đã tìm được biên nhận gốc công bố hash, nhưng không có tệp trong checkout, workspace hay kết quả tra artifact GitHub theo tên. Xác minh SHA-256 JSON `615132b3295c94d6636d4ed8be68df7a6500fbba8154639b31b07e047dfa7138` và ZIP `54a0d75ccd96230e3935d34aae6b6f1412713d3810c4a678f46431e3292fedd8` rồi chạy lại regression với đúng cặp tệp. [Niêm phong JSON](https://github.com/thanhhaitk01/hdvia/issues/59#issuecomment-7671118664) · [Niêm phong ZIP](https://github.com/thanhhaitk01/hdvia/issues/59#issuecomment-7671015246)
2. Đối chiếu quy ước số 27–28 và dùng version khi di chuyển dữ liệu. Hoàn tất checkpoint transition, worker QA được duyệt chính xác SHA và giám sát độc lập tại #64, với dữ liệu giả lập hoặc môi trường QA có quyền theo phạm vi. #59 giữ cổng phát hành riêng. #63 và #56 liên quan công việc Production hoặc dữ liệu nguồn chính thức. [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64) · [#59](https://github.com/thanhhaitk01/hdvia/issues/59) · [#63](https://github.com/thanhhaitk01/hdvia/issues/63) · [#56](https://github.com/thanhhaitk01/hdvia/issues/56)
3. Đo tải đầu-cuối, p50/p95, bộ nhớ, công việc hàng đợi, đơn vị sử dụng nhà cung cấp và chi phí theo lưu lượng. Bộ thử hiện có kiểm tra ngân sách, trần thời gian và stress. Mục tiêu 100 USD/tháng cần lưu lượng, tỷ lệ gọi và chi phí theo đơn vị để xác nhận. Kiểm tra PC/mobile, nguồn trực tiếp và chất lượng HDV trong môi trường được phép sau khi có điều kiện.
4. Hoàn tất biên nhận cho đủ 28 quy trình và 11 bàn giao trong cùng phiên bản, kể cả các lane tách biệt như cuộc thi, hệ sinh thái và vận hành. Sau PASS Giai đoạn 1, chốt bộ ca nền holdout và so sánh Giai đoạn 2 với chấm chuyên môn độc lập.
