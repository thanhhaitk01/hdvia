# HDVIA 1.0 · Nghiệm thu tiếp nối

| Cổng | Trạng thái |
|---|---|
| Giai đoạn 1 | **HOLD**. Còn thiếu bằng chứng vận hành đủ 28 quy trình, biên nhận độc lập cho đủ 11 điểm bàn giao và worker QA được phê duyệt trong môi trường giám sát độc lập theo Issue #64. |
| Giai đoạn 2 | **HOLD — chưa mở cổng**. Giữ mốc chất lượng nghiệp vụ tại checkpoint trước. |

## Phạm vi và tệp niêm phong

HEAD từ xa ban đầu là `24d86d550ead660acb2e996c97661fe8d46126a2`. Commit mã nguồn đã kiểm là `f343a6b5bd02eb16e15c4792d99bc62f7b2c33e4`, cây Git `f8d677b7e4310c460ffe5ff4e802e5ace101bff0`. Commit bàn giao bổ sung tài liệu và biên nhận. Bundle `89f5242b60d697be2db3a67fa0d9a732170b7c0ef2d5979346acd6422089410d` kết nối mã nguồn, các bước QA và phiên bản sản phẩm 1.0.0.

Tệp JSON **390.733 byte** có SHA-256 `615132b3295c94d6636d4ed8be68df7a6500fbba8154639b31b07e047dfa7138`. Tệp ZIP **27.379 byte** có SHA-256 `54a0d75ccd96230e3935d34aae6b6f1412713d3810c4a678f46431e3292fedd8`. Kiểm thử mục tiêu thực hiện trước tổng hồi quy đạt **21/21**, gồm 17 ca từng bị SKIP. Trình nhập QA đối chiếu 83 nhiệm vụ, giữ 68 bản ghi và thêm 53 con trỏ ở trạng thái ứng viên. Chạy lại bỏ qua đủ 53 con trỏ trùng. Các chỉ số xác minh mới, xuất bản mới, gọi nhà cung cấp và ghi Production đều bằng 0.

Bản sao chạy QA nằm trong thư mục chỉ tài khoản QA đọc được, bên ngoài cây Git. Trình hồi quy xác minh tên, kích thước và hash trước khi tạo snapshot riêng cho lane chứa ca niêm phong. Trình nhập chỉ phân tích các byte đã xác minh. Phiên làm việc mới dùng lại bản gốc do quản lý dự án giữ hoặc từ cặp tệp đính kèm. Git chỉ giữ manifest và bằng chứng đã lọc. [Hướng dẫn tái lập](PHASE1_REGRESSION.md) · [Biên nhận JSON](../qa_reports/hdvia_1_0_phase1_resumed.json)

## Thay đổi và bằng chứng tích hợp

| Bề mặt | Nguyên nhân và kiểm chứng |
|---|---|
| Fixture, runner và bundle phiên bản | Trình nhập đã kiểm tra bytes ZIP rồi mở lại theo tên tệp. Nay dữ liệu được mở trực tiếp từ bytes đã xác minh và runner từ chối thiếu/sai tệp trước pytest. Bundle bao gồm trình hồi quy và trình nhập. |
| ID 27–28 | Biên nhận CI công bố `hdvia-process-identity-v1`. ID kỹ thuật 27 là `supervised_evolution`, 28 là `bounded_recovery`. Ánh xạ về cách gọi ở bản giao việc cũ chỉ dùng để đọc. Các payload lưu trữ, khóa checkpoint và đầu vào hash của `recovery_request`, `monitor-feedback` và `candidate-retest` giữ nguyên hợp đồng. |
| Hệ sinh thái, cuộc thi và Hành Trình AI | Luồng PostgreSQL bắt đầu từ hồ sơ HDV chưa duyệt. Người dùng bị từ chối quyền tự duyệt và dự thi chuyên nghiệp. Quản trị viên duyệt qua HTTP, người dùng nhận quyền dự thi, bộ đề 200 câu tổng hợp chỉ trả dữ liệu được phép, và cổng cuộc thi tạm giữ API AI. Bốn tab ghi đồng thời, chấm được bốn đáp án đúng và trả hạng 1. Khóa giao dịch khắc phục nguyên nhân mất cập nhật: nhiều tab ghi lại cùng một JSON từ snapshot cũ. Sau nộp bài, lần thi thứ hai bị từ chối và quyền vào Hành Trình được mở lại. |
| Điều phối nghiên cứu và thời tiết | Hai lane chồng thời gian qua hai provider tổng hợp, giữ guard chống chạy trùng, dừng trước khi ghi dự báo và đối soát checkpoint. Chỉ slot mới được chạy lại, công việc nghiên cứu hoàn tất sẵn không bị thu thập lại. |
| Giám sát QA và Issue #64 | Dùng gate Ed25519 hiện hữu ở đường chạy QA có yêu cầu giám sát. Thử chữ ký quá hạn, lệnh dừng và lệnh dừng đến sau chọn nhiệm vụ nhưng trước khi lưu biên nhận bắt đầu. Cả ba bị chặn với 0 lần gọi nguồn. Thử nghiệm quyền worker và chuyển checkpoint PostgreSQL xác minh quyền tối thiểu, giao dịch và khả năng khôi phục trước commit. Signer dùng khóa test trong phiên QA, chưa có xác nhận của người vận hành monitor độc lập cho worker cùng SHA. |
| Vòng tự học | Ba vòng trên Shared Knowledge Ledger qua lịch sử Mỹ Sơn, lịch sử Hội An và văn hóa Hội An. Kho rỗng ban đầu, vòng sau dùng lại worker và ledger qua checkpoint. Câu trả lời thực chỉ dùng đúng revision đã được fixture xét, Self-QA chuyển sang `TRACEABLE_SCOPE`, yêu cầu lặp bị loại và dữ kiện lịch sử thu hồi rời khỏi câu trả lời. |
| Bản vá và phục hồi | Giữ giới hạn 65.536 byte. Chạy lại hai miền tuyến thay thế và bộ đếm thế hệ nghiên cứu trong namespace cách ly. Mỗi miền đi từ 6/8 qua 7/8 tới 8/8. Biến thể giảm còn 7/8 bị loại và biến thể trước được chạy lại. Biên nhận xung đột, hồi quy và xác nhận ghi bị mất được kiểm tra trong bộ hồi quy. Quyền sửa mã, công bố và triển khai của worker vẫn bị khóa. |

## Độ phủ 28 quy trình và 11 điểm bàn giao

Ma trận 28 mục và danh mục 10 nhóm công nghệ tại checkpoint trước vẫn là sổ đối chiếu. Biên nhận mới chứa danh sách các ca đại diện gắn nhóm quy trình, công nghệ và bàn giao với kết quả pytest. Bằng chứng mới xác nhận sự phối hợp thực tế giữa quản trị hồ sơ, cuộc thi và Hành Trình cùng một ứng dụng. Hai lane thời tiết và nghiên cứu phối hợp qua stop/checkpoint. Local QA chưa có luồng chéo đủ các nhóm còn lại như đối tác, ảnh, kiểm tra giấy phép định kỳ và vận hành giám sát độc lập. [Ma trận checkpoint trước](hdvia_1_0_phase1_checkpoint.md#bảng-28-quy-trình)

| Bàn giao | Bằng chứng trong các luồng QA |
|---|---|
| Nhận diện → suy luận | Thực thể và miền được chuyển vào CNS của ba vòng. |
| Suy luận → nghiên cứu | Thiếu phạm vi dẫn đến kế hoạch nghiên cứu chờ duyệt. Quyền thực thi đến từ fixture QA riêng. |
| Nghiên cứu → kiểm chứng | Collector tổng hợp tạo bằng chứng có nguồn và định danh nhiệm vụ. |
| Kiểm chứng → tri thức | Revision được giữ theo quyền fixture. Trường hợp thiếu quyền giữ trạng thái hold. |
| Tri thức → tổng hợp | Câu trả lời truy xuất đúng revision. Bản thu hồi không còn được chọn. |
| Suy luận → tổng hợp | Kế hoạch đúng miền và thực thể đi vào bộ trả lời. |
| Tổng hợp → đánh giá | Câu trả lời thực và trace được Self-QA đọc lại. |
| Đánh giá → nghiên cứu | Thiếu bằng chứng có kế hoạch tìm bổ sung; một ca tách biệt kiểm tra giữ và replay phản hồi. |
| Nghiên cứu → bộ nhớ | Biên nhận phản ánh lần thử, hoàn tất và các việc con. |
| Bộ nhớ → nghiên cứu | Worker khởi động lại đọc checkpoint, bỏ trùng và tiếp tục task con đủ điều kiện. |
| Đánh giá → tiến hóa | Yêu cầu kỹ thuật đi vào xét duyệt có giới hạn, cùng ca kiểm soát hồi quy trên bản vá cố định. |

Bảng mô tả các đường dữ liệu đã quan sát. Các kiểm thử dùng chung một số chuỗi thực thi. Chưa có 11 biên nhận độc lập trên một đợt QA được người giám sát phê duyệt.

## Hồi quy và hiệu suất

| Phạm vi | Kết quả |
|---|---:|
| Python toàn bộ | **3.301/3.301**, 0 FAIL, 0 ERROR, 0 SKIP |
| PostgreSQL trong tổng Python | **75/75** |
| Lịch sử trong tổng Python | **94/94** |
| JavaScript | **24/24** |
| Tệp QA Node | **2/2** với 27 kiểm tra nội bộ |
| So khớp bundle sau hồi quy | **PASS** |

Python dùng 4 lane sạch, PostgreSQL dùng một lần qua loopback và fixture lịch sử ghim theo commit. Bằng chứng CI được gắn theo SHA của commit tài liệu trên workflow nhánh `1.0`. Hai tệp niêm phong vẫn được dùng trong tổng hồi quy có quyền đọc ở workspace. [CI nhánh 1.0](https://github.com/thanhhaitk01/hdvia/actions/workflows/hdvia-clean-foundation-1-0.yml?query=branch%3A1.0)

Probe qua handler Flask và SQLite cục bộ, dùng cấu hình offline của workflow hiệu suất, đạt **100/100** mẫu hội thoại bắt buộc và **10/10** yêu cầu trang chủ qua 5 luồng. p50/p95 lần lượt là **21,40/25,76 ms** cho hành trình và **27,69/54,09 ms** cho trang chủ đồng thời. RSS đỉnh của tiến trình Python là **58.828 KiB**. Cổng probe đạt, 0 lần thử truy cập mạng. Lượt chẩn đoán ban đầu với ít cờ tắt provider hơn bị chặn 63 lần thử kết nối và đo p95 hành trình 3.316,60 ms, cho thấy chi phí chờ khi chạy offline với cấu hình nguồn không phù hợp. Các số đo là phía máy chủ QA. p95 người dùng thật, bộ nhớ toàn triển khai và dự toán dưới 100 USD/tháng còn cần workload và giá theo đơn vị được phép.

## Điều kiện mở cổng

- Hoàn thiện bằng chứng runtime cho các nhóm còn thiếu. Issue #64 cần người bảo trì được cấp quyền xác nhận worker và monitor độc lập, gắn đúng SHA, chuyển tiếp checkpoint được duyệt và hoàn thành một vòng kiểm định kết quả thực tế. Phiên này dùng PostgreSQL loopback và chứng cứ tổng hợp. [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64) · [Cổng phát hành #59](https://github.com/thanhhaitk01/hdvia/issues/59)
- Giữ Giai đoạn 2 tại mốc trước. Chỉ sau khi Giai đoạn 1 đạt đủ cổng mới chạy đánh giá nghiệp vụ độc lập trước/sau nâng cấp. Tách chất lượng câu trả lời, dữ liệu được phép, độ trễ Provider và giới hạn chi phí thật.
