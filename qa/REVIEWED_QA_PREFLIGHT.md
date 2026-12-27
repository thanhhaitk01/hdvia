# Kiểm tra chỉ đọc trước khi chạy QA

Dùng trong môi trường QA riêng đã được duyệt khi worker dừng. Không chạy trên Production hoặc trên web Preview. Đây là bước chẩn đoán độc lập cho nhánh dùng kho đóng gói hoặc kho đã chuyển tiếp theo #64. Không thay thế kiểm tra quyền của worker lúc thực thi.

1. Kiểm tra đúng SHA được duyệt, cây Git sạch và có đủ lịch sử cho bản chuyển tiếp. Trường hợp kho đóng gói đã được gỡ, phải có biên nhận chuyển tiếp được kiểm tra bởi `inspect_worker`. Nếu thiếu biên nhận, giữ HOLD. Không phục hồi kho cũ vào ứng dụng.
2. Trong runner QA được bảo vệ, giữ `VERCEL_ENV=qa`, `HDVIA_AUTOMATION_STOP=1`, hai backend `HDVIA_KNOWLEDGE_LEDGER_BACKEND` và `HDVIA_TASK_CHECKPOINT_BACKEND` ở `postgres`. Dùng `HDVIA_UNIFIED_PREVIEW_SHA` đã duyệt, `HDVIA_QA_EXPECTED_WORKER_ROLE` từ hồ sơ cấp quyền độc lập và `HDVIA_QA_KNOWLEDGE_DATABASE_URL` từ kho bí mật QA. Không đưa kết nối khác vào tiến trình này. Không dùng vai trò chủ sở hữu, không nới quyền khi gặp HOLD.
3. Chạy `python -m qa.reviewed_qa_preflight`. Mã trả về 1 giữ chặn và cho biết giai đoạn cần đối chiếu. Mã 0 chỉ xác nhận khớp dữ liệu tại thời điểm đọc. Bảng đếm không chứa nội dung hồ sơ. Không lưu thông tin kết nối trong biên nhận.
4. Lưu kết quả cùng biên nhận SHA, phiên bản kho và xác nhận độc lập của reviewer. Không dùng kết quả này làm bằng chứng web, chứng nhận 300 câu, quyền triển khai, quyền chạy worker hoặc thay đổi #59. Kiểm tra riêng môi trường Preview, thời gian phản hồi, nguồn gốc và các cổng phát hành theo quy trình của dự án.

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

## Đánh giá chất lượng với biên nhận độc lập

Lưu stdout chẩn đoán thành `selfqa-stopped-diagnostic.json` ở ngoài checkout.
Reviewer kiểm kê runner, ảnh chụp kho, phiên bản bộ chấm và bằng chứng từng ca
trước khi ký các byte báo cáo bằng `release_integrity_signature`. Khóa công
khai và JSON kỳ vọng của `evaluation_identity()` phải lấy từ hồ sơ phê duyệt
độc lập, khác quyền ghi báo cáo của runner. Giữ nguyên báo cáo và phiên bản
nguồn cũ; mọi thay đổi sổ nguồn cần so sánh hai phiên bản và duyệt riêng.

    python -m qa.selfqa_quality_gate selfqa-stopped-diagnostic.json manifest.json \
        manifest.sig reviewer.pem approved-evaluator.json \
        --expected-sha "$APPROVED_CANDIDATE_SHA" --expected-tree "$APPROVED_CANDIDATE_TREE" \
        --expected-generation "$APPROVED_QA_GENERATION"

Mã 2 là HOLD khi thiếu hoặc sai bằng chứng. Mã 1 xác nhận báo cáo hợp lệ về kỹ
thuật nhưng thấp hơn 210/300 hoặc thiếu tham chiếu. Mã 0 chỉ là QUALITY_PASS
khi đạt ít nhất 210/300, đủ 15/15 và không có lỗi. Thiếu cấu hình trên máy
cục bộ chỉ mô tả máy đang chạy. Trạng thái chính sách GitHub lấy từ GitHub.
Bước đọc snapshot dùng claim và dispatch đã đóng băng cho các tham chiếu
chuyên biệt, giữ STOP=1 và không gọi luồng phục hồi trực tuyến.
