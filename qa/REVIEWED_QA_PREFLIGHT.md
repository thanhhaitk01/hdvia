# Kiểm tra chỉ đọc trước khi chạy QA

Dùng trong môi trường QA riêng đã được duyệt khi worker dừng. Không chạy trên Production hoặc trên web Preview. Đây là bước chẩn đoán độc lập cho nhánh dùng kho đóng gói hoặc kho đã chuyển tiếp theo #64. Không thay thế kiểm tra quyền của worker lúc thực thi.

1. Kiểm tra đúng SHA được duyệt, cây Git sạch và có đủ lịch sử cho bản chuyển tiếp. Trường hợp kho đóng gói đã được gỡ, phải có biên nhận chuyển tiếp được kiểm tra bởi `inspect_worker`. Nếu thiếu biên nhận, giữ HOLD. Không phục hồi kho cũ vào ứng dụng.
2. Trong runner QA được bảo vệ, giữ `VERCEL_ENV=qa`, `HDVIA_AUTOMATION_STOP=1`, hai backend `HDVIA_KNOWLEDGE_LEDGER_BACKEND` và `HDVIA_TASK_CHECKPOINT_BACKEND` ở `postgres`. Dùng `HDVIA_UNIFIED_PREVIEW_SHA` đã duyệt, `HDVIA_QA_EXPECTED_WORKER_ROLE` từ hồ sơ cấp quyền độc lập và `HDVIA_QA_KNOWLEDGE_DATABASE_URL` từ kho bí mật QA. Không đưa kết nối khác vào tiến trình này. Không dùng vai trò chủ sở hữu, không nới quyền khi gặp HOLD.
3. Chạy `python -m qa.reviewed_qa_preflight`. Mã trả về 1 giữ chặn và cho biết giai đoạn cần đối chiếu. Mã 0 chỉ xác nhận khớp dữ liệu tại thời điểm đọc. Bảng đếm không chứa nội dung hồ sơ. Không lưu thông tin kết nối trong biên nhận.
4. Lưu kết quả cùng biên nhận SHA, phiên bản kho và xác nhận độc lập của reviewer. Không dùng kết quả này làm bằng chứng web, chứng nhận 300 câu, quyền triển khai, quyền chạy worker hoặc thay đổi #59. Kiểm tra riêng môi trường Preview, thời gian phản hồi, nguồn gốc và các cổng phát hành theo quy trình của dự án.

### Đọc kho QA từ một phiên bản phát triển tiếp sau chuyển tiếp #64

Chế độ tùy chọn này chỉ dùng trong tiến trình chẩn đoán có STOP bằng 1,
trước lần duyệt mới đầu tiên. Vẫn giữ `HDVIA_UNIFIED_PREVIEW_SHA` tại
phiên bản ghi trong biên nhận chuyển tiếp. Người duyệt độc lập cần cung cấp
đồng thời hai giá trị sau qua cấu hình bảo vệ của tiến trình.

- `HDVIA_QA_DIAGNOSTIC_SHA` là mã commit đầy đủ của bản được phép
  chẩn đoán, có phiên bản chuyển tiếp trong lịch sử tổ tiên. Bản checkout
  và `GITHUB_SHA` trong Actions phải khớp mã này.
- `HDVIA_QA_CARRYOVER_INVENTORY_SHA256` lấy từ hồ sơ kiểm kê chuyển tiếp
  đã duyệt riêng, không lấy từ kho đang được kiểm tra.

Lập lại biên nhận thu hồi ở đúng SHA chẩn đoán mới. Cả hai phiên bản và
dấu kiểm kê chuyển tiếp cùng tham gia định danh kết quả. Khi thiếu một giá trị,
khi lịch sử bàn giao hoặc kiểm duyệt đã tiến thêm, hoặc khi thay đổi cấu hình
trong lúc chạy, kết quả giữ HOLD. Khi không khai báo cả hai biến, áp dụng
quy trình cùng SHA như trước.

Phiên chẩn đoán không sửa biên nhận #64, không cấp quyền chạy worker và
không kế thừa phê duyệt của phiên bản trước. Để sử dụng dữ liệu mới ngoài
danh mục gốc, vẫn cần đối chiếu và phê duyệt danh mục riêng.

### Chẩn đoán Self-QA trên kho đã đối chiếu

Trong cùng runner bảo vệ, chạy `python -m qa.reviewed_qa_preflight --selfqa`. Chế độ này chỉ bắt đầu sau khi kiểm đủ SHA, endpoint, quyền, epoch, generation và inventory chuyển tiếp. Giữ STOP trong suốt lượt đo. Lượt đo đọc một snapshot Neon đã đối chiếu cho 300 câu và 15 tham chiếu, giữ dấu vết đọc kho theo từng câu, tắt nghiên cứu trong câu trả lời và chặn kết nối Python đến nhà cung cấp. Nếu SHA hoặc phiên bản kho thay đổi, công cụ bỏ kết quả.

Kết quả `QA_DIAGNOSTIC_ONLY` tách số thực thi, điểm nội dung và trạng thái tham chiếu, kèm ID và SHA của câu. Báo cáo không in câu trả lời, nội dung hồ sơ hoặc DSN. Thiếu điểm hoặc tham chiếu vẫn xuất hiện trong `gate_failures`. Nguồn trực tuyến, ảnh, tuyến, chất lượng web và #59 tiếp tục dùng biên nhận độc lập. CI công khai giữ lượt kiểm kỹ thuật hiện có và không nhận DSN Neon.

## Xác định đúng kho trước khi kiểm kê

Cung cấp thêm `HDVIA_QA_EXPECTED_EPOCH` (UUID khác 0) từ biên nhận khởi tạo hoặc chuyển tiếp đã duyệt, qua cấu hình bảo vệ của runner. Không lấy giá trị kỳ vọng từ chính kết nối đang kiểm tra. Nếu thiếu bằng chứng, giữ HOLD. Epoch kiểm tra danh tính logic của kho sau khi kết nối và trước khi đọc hồ sơ. Bản sao có thể giữ nguyên epoch nên vẫn phải xác minh dự án, nhánh, endpoint, database và vai trò theo hồ sơ cấp kết nối trước khi chạy. Không đưa URL kết nối hoặc UUID vào báo cáo.

Trong GitHub Actions, GITHUB_SHA phải khớp SHA đã duyệt. Không thay SHA phê duyệt chỉ để vượt kiểm tra. Lệnh này chạy riêng khi worker dừng, không được dùng để bật unified_preview hay thay đổi STOP cấp kho mã.

## Kiểm tra đích trước kết nối

Trong runner chẩn đoán, dùng `HDVIA_QA_EXPECTED_HOST` là tên máy chủ chính xác và `HDVIA_QA_EXPECTED_DATABASE` là tên database từ cùng hồ sơ cấp kết nối đã duyệt với vai trò worker. Đối chiếu tên máy với endpoint của dự án và nhánh QA. Không lấy hai giá trị này từ secret đang được kiểm tra. Không tự đổi tên máy trực tiếp thành tên máy qua pooler.

Bước `target` dùng trình phân tích của psycopg trên chuỗi kết nối thực, khi chưa mở socket. Chỉ chấp nhận đích PostgreSQL một máy, cổng 5432, tên đăng nhập tường minh và sslmode require, verify-ca hoặc verify-full. Các tùy chọn chuyển đích và biến PGHOSTADDR, PGSERVICE, PGOPTIONS, PGPORT phải vắng trong tiến trình này. Nếu không khớp, giữ HOLD và rà soát biên nhận. Không in giá trị kết nối. Đối chiếu tên cấu hình không xác minh quyền sở hữu máy chủ hay thay thế xác minh chứng thư.

Đây là công cụ chẩn đoán riêng. Không chạy trong worker, không thay đổi cấu hình GitHub hoặc bật lại nhánh đang lưu trữ.

## Đọc kết quả khi đã gỡ tệp tri thức đóng gói

Nếu nhận `HOLD` kèm `CHECKPOINT_64_REQUIRED`, biên nhận chuyển tiếp chưa tồn tại hoặc chưa khớp SHA đích. Kiểm tra phiên bản catalog và marker theo #64 trong QA khi worker đã dừng. Chỉ người có thẩm quyền mới được đánh giá và phê duyệt dấu vân tay của đúng phiên bản. Không nạp lại tệp cũ, tự chép dấu vân tay, cấp thêm quyền hoặc lấy dữ liệu Production thay thế.

Nếu số bản ghi công khai vượt số đã kiểm kê thì giữ nguyên dữ liệu và đối chiếu phần tăng thêm trước khi lập lại biên nhận. `INVENTORY_MATCH_ONLY` xác nhận riêng kết quả kiểm kê tại lần đọc. Chất lượng nội dung và quyền chạy cần bằng chứng riêng.

### Kiểm kê các bản thu hồi ngoài danh mục gốc

Cung cấp `HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256` qua cấu hình bảo vệ của runner từ biên nhận đã được người có thẩm quyền duyệt độc lập. Biên nhận phải dựa trên bản kiểm kê riêng của đúng dự án, nhánh, endpoint, database, vai trò, SHA ứng viên, epoch và generation. Giữ bằng chứng nguồn và lịch sử của biên nhận cùng phạm vi phê duyệt. Tạo biên nhận mới cho thay đổi đã duyệt và lưu biên nhận trước đó để đối chiếu. Giá trị kỳ vọng được lấy từ biên nhận này trước khi kiểm tra kết nối.

Dùng quy tắc `hdvia-qa-revoked-inventory-v1` để lập dấu vân tay:

1. Từ bản kiểm kê đã được duyệt, chọn mọi bản hiện hành có trạng thái `REVOKED` mà ID không có trong danh mục gốc đã kiểm kê. Sắp theo `knowledge_id`. Mỗi mục chứa `knowledge_id`, `revision`, `status` và `content_sha256` của toàn bộ bản ghi hiện hành, gồm cả nguồn.
2. Tính SHA-256 trên JSON chuẩn hóa của đối tượng có `schema` bằng `hdvia-qa-revoked-inventory-v1`, `candidate_sha` đầy đủ, `epoch` dạng UUID chuẩn, `generation` dạng số nguyên và danh sách `records`. Với cả bản ghi và đối tượng này, dùng UTF-8, sắp khóa, giữ ký tự Unicode, bỏ khoảng trắng phân cách và từ chối NaN.
3. Giữ danh mục gốc và biên nhận thu hồi riêng. Biên nhận mới cần được duyệt khi thay đổi đích, SHA, epoch, generation hoặc danh sách bản thu hồi. Khi chưa có biên nhận, kết quả giữ `HOLD`. Khi danh mục gốc còn khớp nhưng dấu vết thu hồi khác, kết quả giữ `HOLD` với `REVOKED_INVENTORY_MISMATCH`. Rà ID, revision, trạng thái, nội dung, nguồn và lịch sử có khóa trước khi quyết định khôi phục. Chỉ báo trạng thái tổng hợp trong chẩn đoán.


## Một kết quả chấm nội dung cho mỗi lần xét phát hành

Trang quản trị và lệnh kiểm chất lượng dùng chung `selected_result`. Điểm chẩn đoán
trên kho tệp, các kho đối chiếu, kết quả cũ và các cờ kiểm độc lập không quyết
định việc đạt ngưỡng nội dung. CI vẫn báo lỗi khi chạy thiếu câu, sai định danh,
sai chứng cứ, sai biên nhận hoặc hỏng bộ kiểm. Sổ 36 mục và nghiệm thu web
được kiểm riêng, không cung cấp điểm thay thế.

1. Trên runner được duyệt, giữ STOP và thực hiện kiểm kê đúng dự án, nhánh,
   vai trò, epoch và generation theo phần trên. Chạy một lượt
   `python -m qa.reviewed_qa_preflight --selfqa`. Giữ nguyên từng byte stdout
   trong `selfqa-stopped-diagnostic.json` ở ngoài Git. Một lần chạy kỹ thuật
   thành công chưa cấp quyền phát hành.
2. Người duyệt đối chiếu lần chạy, phiên bản bộ chấm, toàn bộ 300 câu, 15
   tham chiếu và chứng cứ trên cùng ảnh chụp. Kiểm độc lập dấu vân tay
   `target_sha256` bằng `qa.reviewed_qa_preflight.target_fingerprint` với cấu hình
   đích đã duyệt và cặp (epoch, generation). Hàm dùng tên máy chủ, cổng, tên
   cơ sở dữ liệu, vai trò, phiên bản kho và kiểm kê các bản thu hồi. Không
   đưa chuỗi kết nối vào báo cáo.
3. Phê duyệt đúng một lần đo theo quy trình ký hiện có. Đặt báo cáo,
   `manifest.json` và `signature.hex` của chính báo cáo đó trong thư mục
   `quality` dưới `HDVIA_QA_BOARD_DIRECTORY`. Khóa công khai Ed25519 tại
   `HDVIA_QA_BOARD_PUBLIC_KEY_FILE` và tệp JSON tại `HDVIA_QA_APPROVED_RESULT_FILE`
   phải do người duyệt kiểm soát, nằm ngoài thư mục báo cáo. Không cho runner
   tự chọn kết quả hoặc tự sao chép tham số phê duyệt từ báo cáo chưa duyệt.
4. Tệp phê duyệt chứa đúng một đối tượng với sáu trường sau. Dùng đối tượng
   `evaluation` hiện hành thay cho tệp chỉ có nhận diện bộ chấm trước đây.

| Trường | Căn cứ đối chiếu |
|---|---|
| `candidate_sha` | Commit đích đầy đủ của lần kiểm |
| `candidate_tree` | Cây Git độc lập của commit đích |
| `generation` | Phiên bản kho QA đã kiểm kê, số nguyên |
| `target_sha256` | Dấu vân tay của đúng kho QA đã duyệt |
| `content_sha256` | Mã băm nội dung đã kiểm duyệt, bao gồm thời điểm và từng quyết định |
| `evaluation` | Đối tượng do `evaluation_identity()` trả về trên mã đã duyệt |

Chạy `python -m qa.selfqa_quality_gate` trong môi trường đã cấu hình ở bước 3.
Lệnh dùng chính hồ sơ mà trang quản trị đọc. Nếu `HDVIA_UNIFIED_PREVIEW_SHA`
có mặt, SHA phải trùng với lần xét. Khi đổi phiên bản hoặc kho đích, gỡ lựa
chọn cũ trước khi xét lần mới. Lưu các hồ sơ lịch sử ở ngoài thư mục hiện hành.

| Mã thoát | Kết quả |
|---|---|
| 2 | HOLD, không hiển thị điểm khi chưa chọn hoặc không xác minh được |
| 1 | BELOW_QUALITY_GATE, biên nhận hợp lệ nhưng dưới 210/300 hoặc thiếu tham chiếu |
| 0 | QUALITY_PASS, chạy đủ, đạt ít nhất 210/300 và đủ 15/15 |

Ngay cả QUALITY_PASS cũng không cấp phép hợp nhất, triển khai, kích hoạt
worker hoặc thay đổi dữ liệu. Tiếp tục đối chiếu #59 và #64.

## Đồng bộ điểm, hồ sơ kỹ thuật và kiểm tra trình duyệt

Bảng quản trị và lệnh xét điểm dùng chung một lần đánh giá. Khi người duyệt
thay lựa chọn hoặc thay khóa trong lúc xác minh, bỏ kết quả đang đọc. Runner
đối chiếu lại môi trường sau khi kiểm kê và trước khi trả về kết quả. Nếu
phát hiện đổi kho, backend, cấu hình chạy hoặc phiên GitHub, giữ HOLD.

- Trong thư mục gốc của bảng, biên nhận kỹ thuật đã ký
  `hdvia-qa-readiness.json` cần đủ sáu trường nhận diện ở bảng trên để gắn với
  lượt chấm đã chọn. Bổ sung `generation` và `target_sha256` vào cùng cấp với
  `candidate_sha`. Ba số tổng phải khớp kết quả đã xác minh. Khi lệch, ẩn
  các trạng thái kỹ thuật liên quan và giữ nguyên điểm đã chọn.
- Trong thư mục `web`, người kiểm tra độc lập ký gói
  `selfqa-web-observations.json` phiên bản 2. Gói có đúng năm trường
  `version`, `web_sha`, `catalog_sha`, `observations` và `assessment`.
  Trường `assessment` là đối tượng gồm sáu trường ở trên, lấy theo hồ sơ
  đã đối chiếu. Dùng SHA của phiên bản web thực sự được quan sát. Lưu
  khóa công khai tại `HDVIA_WEB_REVIEW_PUBLIC_KEY_FILE` ngoài thư mục
  báo cáo. Không chuyển đổi biên nhận cũ bằng cách gắn thêm thông tin mới.
- Hồ sơ web phiên bản 1 chỉ cho phép xem thông tin kỹ thuật riêng nếu
  chưa cấu hình lựa chọn và phiên bản khớp biên nhận kỹ thuật. Khi đã
  chọn một kết quả, chỉ quan sát web phiên bản 2 đúng lượt mới được ghép
  với điểm. Các quan sát web không cộng điểm hoặc cấp quyền.
- CI ghi SHA, cây mã, số PR, lần chạy và lần thử vào biên nhận phiên bản.
  So sánh `/__version` trước và sau lượt thử với chính SHA đã checkout.
  Trên PR, hai bộ trình duyệt cách ly dùng bản ghép thử. Kiểm tra riêng
  đầu nhánh qua tác vụ `selfqa-pr-head`. So sánh cây mã, không tráo đổi
  hai SHA. Kiểm tra WebKit cách ly không thay thế Safari trên iPhone thật.

### Đọc các phiếu đã duyệt nội bộ

Khi đã có đủ cấu hình kiểm kê ở trên, chạy `python -m qa.curated_knowledge`
trên runner QA được bảo vệ để kiểm tra toàn bộ đợt. Thêm `--place "Hội An" --topic topic:26`
để đọc ví dụ ẩm thực trong phiên riêng. Có thể lọc kỳ lễ hội bằng `--year`
với `topic:19`. Kết quả có nội dung và liên kết nguồn chỉ dùng nội bộ.
Không gửi đầu ra có nội dung lên nhật ký CI công khai.

Mã băm trong module ràng buộc quyết định duyệt với từng bản ghi nguồn và
phạm vi sử dụng. Lần đọc thứ hai lấy quyết định và tất cả chứng cứ cùng lúc.
Thay đổi phiên bản, sai nội dung hoặc thiếu nguồn sẽ chặn cả đợt. Hồ sơ chưa
xác định được chủ thể không được trả về. Kết quả là thông tin tham khảo QA.
Quyết định này không sửa bảng tri thức công bố, không thay thế người duyệt
phát hành và không được đưa vào bộ chấm. Khi thu hồi một phiếu, phải vô hiệu
hóa đợt hiện tại trước khi trình đợt mới.

### Đối chiếu phiếu sau khi chấm

Để rà soát khoảng trống, chạy `python -m qa.reviewed_qa_preflight --review-notes`
trong môi trường QA đã dừng ở trên. Lệnh chấm đúng một lượt rồi đối chiếu
phiếu sau khi kiểm tra biên nhận gắn với phiên bản mã. Kết quả tổng hợp
`curated_review` nằm ngoài `selfqa`. Lệnh không ghi kho, chạy tác vụ, thay đổi
điểm hay cấp quyền công bố. Lỗi đọc phiếu hoặc thay đổi kho sẽ giữ trạng thái
`HOLD` và loại bỏ danh sách. Không bật tùy chọn này trong tác vụ phát hành.

Trong phiên QA riêng, `--private-queue` hiển thị mã phiếu và mã ca cần xem.
Tùy chọn này bị chặn trên CI. Mỗi phiếu chỉ vào một nhóm.

* `REVIEW_EXACT_QUESTION` dành cho một câu chưa đạt trùng nguyên văn và
  không cần ngữ cảnh. Người duyệt vẫn phải kiểm tra chủ thể, thời kỳ và nguồn.
* `REVIEW_INSCRIPTION_SCOPE` nối hai cách hỏi năm ghi danh của cùng một
  di sản khi khớp tên đã đăng ký, mã chủ thể và đường dẫn UNESCO. Cần đọc
  lại nguồn và kiểm tra quyền sử dụng. Việc nối phiếu không xác nhận năm.
* `REVIEW_RELATED_DOMAIN` gom việc theo địa điểm và lĩnh vực. Đây chỉ là gợi ý
  cho biên tập viên, không xác nhận phiếu trả lời được câu hỏi.
* `REVIEW_ORIGINAL_SCOPE` giữ phiếu ở phạm vi gốc để kiểm tra riêng.

Dùng `python -m qa.curated_knowledge --review-id MÃ_PHIẾU` để mở đúng một
phiếu trong phiên riêng. Khi tìm theo địa điểm và chủ đề, có thể thêm
`--slot` để chọn đúng mục đã duyệt hoặc `--subject` để lọc địa danh cụ thể.
Nếu không tìm được duy nhất một kết quả, hai bộ lọc này trả về danh sách rỗng.

### Thử riêng dữ liệu đã duyệt trước khi hợp nhất

Chỉ dùng trong phiên QA cách ly, ngoài CI, với `--selfqa`, STOP bằng 1 và
`HDVIA_PRODUCTION_LEDGER_READ=0`. Giữ nguyên các bước kiểm tra kho gốc,
bản ghi đã thu hồi, quyền và bàn giao ở trên. Không đặt các tệp riêng trong
kho mã. Mỗi tệp JSON UTF-8 có giới hạn 8 MiB. Cần nhận dấu SHA-256 của
đúng chuỗi byte từ bên duyệt độc lập. Tự tính dấu chỉ giúp thử kỹ thuật.

| Dữ liệu | Đường dẫn tuyệt đối | Dấu kiểm tra độc lập |
| --- | --- | --- |
| Dữ kiện tĩnh | `HDVIA_QA_SUPPLEMENT_PATH` | `HDVIA_QA_SUPPLEMENT_SHA256` |
| Biên nhận vận hành và hình ảnh | `HDVIA_QA_RECEIPTS_PATH` | `HDVIA_QA_RECEIPTS_SHA256` |

Có thể cung cấp một hoặc cả hai cặp. Thiếu một nửa của bất kỳ cặp nào,
hay tệp thay đổi khi đối chiếu cuối phiên, đều trả HOLD. Hai loại tệp
cùng yêu cầu `target_sha`, `target_tree`, `purpose=INTERNAL_QA_ONLY`,
`publication_authorized=false` và `execution_authorized=false`.

- Hồ sơ tĩnh dùng `schema=hdvia-approved-snapshot-v1`, `baseline_sha256`
  và `claims`. Dùng `qa.reviewed_snapshot.baseline_digest` trên toàn bộ
  bản ghi gốc đã giải mã, bao gồm hồ sơ thu hồi. Trước khi duyệt, dùng
  `partition_candidates` trên toàn bộ lô để tách các nhóm theo mã thực thể
  và chủ đề. Giữ riêng nhóm trùng kho gốc và toàn bộ nhóm có nhiều bản ghi
  cùng phạm vi để đối chiếu từng mệnh đề. Mỗi dòng bổ sung phải có phê duyệt
  công bố từ trước, phiên bản, câu hỏi, dữ kiện và căn cứ còn hiệu lực.
  Hệ thống từ chối cả tệp nếu phát hiện trùng hoặc thiếu căn cứ.
- Biên nhận dùng `schema=hdvia-reviewed-inputs-v1`, `review_time` dạng
  ISO 8601 có múi giờ, các mảng `provider_sources`, `media_sources`,
  `provider_receipts` và `media_receipts`. Dùng mảng rỗng cho kênh chưa có.
  Kiểm tra nguồn, mã câu, chủ thể, hạn dùng và tọa độ khi cần. Ảnh cần
  biên nhận kiểm tra nội dung và quyền hiển thị. Thời điểm cũ chỉ phục vụ
  phát lại tại thời điểm đó. Dừng khi thời điểm làm đổi hiệu lực dữ kiện tĩnh.

Kết quả `QA_REPLAY_ONLY` chỉ dùng so sánh. Cổng chất lượng từ chối kết quả
có `detached_inputs` kể cả khi đổi nhãn. Không cộng số hồ sơ vào số câu
đạt. Muốn nghiệm thu chính thức, cần hoàn tất quy trình duyệt kho thực,
đối chiếu lại bản kiểm kê và chạy trên đúng phiên bản đã duyệt.
