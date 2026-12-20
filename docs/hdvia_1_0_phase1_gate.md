# HDVIA 1.0 · Bàn giao cổng nghiệm thu

| Cổng | Kết luận |
|---|---|
| Giai đoạn 1 | **HOLD.** Hồi quy kỹ thuật và dấu vết QA là hai phần bằng chứng đã tách riêng. Còn thiếu kiểm tra giấy phép định kỳ cho quy trình 13 và đợt xác nhận được người vận hành độc lập phê duyệt. |
| Giai đoạn 2 | **HOLD — chưa khởi động.** Cổng phụ thuộc Giai đoạn 1. Bộ chẩn đoán 12 ca HDV tại checkpoint trước vẫn là mốc so sánh. |

## Phạm vi và truy nguyên

- Nhánh `1.0`, nền `beabc6aab40977590d0b42e1212c7a09eabc2693`, mã nguồn QA `6c0b133beda1a466b21ec01a61b34f984690021c`, cây Git `f94c72ef574723d7b53bb29223e9a4631d787fa2`. Commit bàn giao bổ sung biên nhận và báo cáo. Bundle phiên bản `660fde9c312e9a6e6b9bfb631d9d767f7cdba39025df6cebb67b7d2da96d9fc3`.
- Cả hai tệp niêm phong giữ nguyên dung lượng và SHA-256. Bản sử dụng vẫn ở `/workspace/scratch/hdvia-sealed-qa` với quyền thư mục 0700 và quyền tệp 0400. Trình hồi quy đối chiếu hash và cấp snapshot cho đúng lane.
- Luồng QA dùng PostgreSQL 16 dùng một lần, fixture kiểm thử và nhà cung cấp tổng hợp. Các giữ chỗ, chữ ký test và thử nghiệm mất phản hồi diễn ra ở QA. [Checkpoint trước](hdvia_1_0_phase1_resumed.md) · [Cách chạy hồi quy](PHASE1_REGRESSION.md)

## Nguyên nhân gốc và phần đã xử lý

| Vấn đề | Thay đổi và kiểm chứng |
|---|---|
| Bằng chứng dừng ở cấp ca thành phần | Pytest ghi dấu vết từ kết quả thực thi vào JUnit. Trình đọc chỉ nhận ca đạt, kiểm tra SHA và digest, chặn trùng và ghim hash báo cáo JUnit. Mỗi dòng quy trình hoặc bàn giao liên kết với ca kiểm thử, định danh và revision quan sát được. |
| Chuyển tiếp đã commit có thể mất xác nhận | `apply_carryover` có thể đọc lại đúng marker kết thúc và xác nhận lại hash gốc. Lặp lại cùng phê duyệt trả cùng biên nhận. Ứng viên khác, phê duyệt khác hoặc cửa sổ đã tiến tiếp đều bị từ chối. Dữ liệu cũ vẫn nằm ở revision 1. |
| Cổng worker đòi dữ liệu đóng gói cũ đã được rút khỏi cây sạch | Sau khi khớp marker và SHA chuyển tiếp, preflight đọc bản tham chiếu lịch sử ghim từ Git vào bộ nhớ và kiểm tra checksum trước khi đối chiếu kho QA. Cơ chế lịch sử giữ tiêu chuẩn đối chiếu sẵn có. Nhánh có đủ dữ liệu đóng gói vẫn dùng preflight cũ. Workspace QA thiếu commit, checksum sai, marker sai hoặc kho không khớp đều bị giữ. |
| Worker chỉ xác minh monitor trước khi chạy cả lô | Cổng Ed25519 được kiểm tra tại các điểm dừng hiện hữu của đường chạy nghiên cứu, gồm sau chọn và sau khi nguồn trả về. Một lần nhận hold giữ hiệu lực đến hết lượt. Thử nghiệm hai lane kiểm tra stop lúc nguồn đang chạy và không lặp lại lượt nghiên cứu khi khởi động lại. |
| Các nhóm thiếu ca tích hợp | Luồng đối tác Shopping chạy qua quyền quản trị và CSRF. Phê duyệt làm phiên cũ hết hiệu lực, phiên mới nhận quyền đối tác và bị chặn trên chat, yêu cầu bổ sung đưa hồ sơ về `PENDING`. Luồng ảnh thử quyền sử dụng, trạng thái yêu cầu ảnh mới nhất, truy xuất ảnh QA đã duyệt và loại ảnh đã thu hồi qua bộ trả lời thực. |

## Ma trận và biên nhận

Biên nhận máy đọc lưu danh mục đủ **28 quy trình** và **11 điểm bàn giao**. Mỗi dấu vết giữ SHA, hash JUnit, định danh ca, nơi chuyển giao và các trường đầu ra đã quan sát. Bảng chỉ xem các ca tích hợp có dấu vết được phát từ kiểm thử. Bảng thành phần trước đây vẫn được giữ riêng.

- **27/28 quy trình có dấu vết tích hợp QA**. Quy trình **13** vẫn thiếu đầu mối chính thức cấp bằng chứng giấy phép và điểm kích hoạt kiểm tra định kỳ. Registry hiện ghi rõ nhánh này chỉ xét khi có yêu cầu xử lý hồ sơ. Chính sách shadow về hiệu lực giấy phép có kiểm thử thành phần.
- **11/11 điểm bàn giao có dấu vết QA riêng**. Mười dấu vết đến từ chuỗi nghiên cứu–kho tri thức–trả lời. Bàn giao đánh giá → nghiên cứu có ca lưu checkpoint, đọc lại từ worker khác và chặn truy cập nguồn. Các dấu vết cùng dùng dữ liệu tổng hợp và chưa được ký xác nhận bởi người vận hành độc lập.
- Bằng chứng quy trình 27 gồm xét duyệt đúng revision và thử hai bản vá cố định trong namespace cách ly. Mỗi miền đạt 6 → 7 → 8 trên tám ca, đối chứng hồi quy 7/8 bị loại, replay phương án trước đạt 8/8. Giới hạn 65.536 byte và ID `hdvia-process-identity-v1` được giữ.
- Bằng chứng quy trình 28 gồm stop khi hai lane chạy, khóa trùng, đối soát checkpoint, mất xác nhận commit và chạy tiếp ở slot thời tiết mới. Vòng tự học có ba lượt lịch sử/văn hóa, truy đúng revision, loại bản thu hồi, và trả khoảng trống về nghiên cứu chờ duyệt. Thực thi lại bỏ qua công việc đã xong. [Ma trận 28 quy trình và 11 bàn giao](../qa_reports/hdvia_1_0_phase1_gate.json)

## Hồi quy, hiệu suất và bảo mật

| Kiểm thử | Kết quả |
|---|---:|
| Python với hai tệp niêm phong | **3.304/3.304**, 0 FAIL, 0 ERROR, 0 SKIP |
| PostgreSQL trong tổng Python | **77/77** |
| Lịch sử trong tổng Python | **94/94** |
| JavaScript | **24/24** |
| Tệp QA Node | **2/2** |

Kết quả chạy lại dùng cây mã trùng SHA và bundle trước/sau giống nhau. Workflow GitHub công bố biên nhận kỹ thuật trên commit bàn giao. Cặp tệp niêm phong được kiểm trong lượt đầy đủ ở workspace cách ly. [GitHub Actions nhánh 1.0](https://github.com/thanhhaitk01/hdvia/actions/workflows/hdvia-clean-foundation-1-0.yml?query=branch%3A1.0)

Probe vẫn đạt **100/100** ca hội thoại và **10/10** yêu cầu trang chủ qua 5 luồng, với **0** lần thử kết nối ngoài. Hành trình p50/p95 **26,55/33,50 ms**. Trang chủ song song p50/p95 **5,85/14,96 ms**. RSS tiến trình Python đạt đỉnh **58.740 KiB** (khoảng 57,4 MiB). p95 hành trình ở checkpoint trước là 25,76 ms. Đây là hai lần đo nhỏ qua handler Flask, đều đạt cổng hiệu suất hiện hữu. Chưa đo đủ để kết luận xu hướng độ trễ hoặc chi phí Production.

Kiểm tra chỉ đọc các blob Git ghim của `278fafaec5eff5d7e8fd06ded0e91c82c448dc9d` xác nhận checksum và 142 bản ghi tham chiếu hợp nhất (gồm 10 dòng trong archive). Lượt này không dùng chúng để khởi tạo DB. Kiểm thử chuyển tiếp PostgreSQL dùng dữ liệu tổng hợp, xác minh giữ nguyên checkpoint và thử lại sau mất xác nhận. Kiểm thử quyền hoạt động dùng hai lane cách ly và giữ giới hạn của provider cùng khóa checkpoint.

## Issue #64 · Thao tác thuộc quyền người vận hành

Bài thử PostgreSQL tái hiện đúng cấu trúc cần bảo toàn gồm hai nhiệm vụ mở, ba bản ghi con và ba dấu mốc bắt đầu, bằng dữ liệu tổng hợp. Nó kiểm tra sai phê duyệt trước giao dịch, gián đoạn trong giao dịch, mất xác nhận sau commit, rồi truy vấn lại bằng kết nối mới. Bản ghi đánh giá cũ không được chuyển thành kết quả mới. Do chưa được cấp quyền vào kho QA quản lý độc lập, lượt này chưa đọc hoặc chuyển dữ liệu lịch sử thật từ `278fafaec5eff5d7e8fd06ded0e91c82c448dc9d`.

1. **Xác nhận đích QA và một SHA đủ điều kiện.** Workflow hiện bảo vệ môi trường `hdvia-preview-qa` và chỉ nhận ref `refs/heads/qa/issue-59-release-gate` cho chế độ `unified_preview`. Ref này đã phân kỳ với `1.0`. Người có thẩm quyền đưa mã đã duyệt vào ref được bảo vệ theo quy trình của dự án, kiểm tra CI và bundle trên đúng SHA kết quả, rồi phê duyệt chính SHA đó trong môi trường QA. Giữ các giới hạn branch, quyền và ký như hiện tại. Xác nhận DSN dành riêng QA qua cơ chế bí mật của môi trường.
2. **Đối chiếu và chuyển tiếp khi dừng.** Với vai trò QA có quyền giao dịch chuyển tiếp và `HDVIA_AUTOMATION_STOP=1`, chạy `python -m qa.checkpoint_transition <sha-QA>` lấy fingerprint đối chiếu từ đúng checkout. Người duyệt độc lập kiểm tra hash gốc, 2 nhiệm vụ, 3 hồ sơ con và 3 dấu mốc. Khi được phê duyệt, người vận hành chạy cùng lệnh với `--approved-inventory <fingerprint>`. Runner đọc lại trạng thái dưới khóa và xác nhận revision 2. Lặp lại chỉ để xác nhận khi mất phản hồi trong cùng cửa sổ. Nếu dữ liệu hoặc revision lệch, giữ stop và điều tra theo biên nhận.
3. **Ký và kiểm tra một lượt giới hạn.** Dùng danh tính worker append-only của QA và monitor độc lập. Người vận hành monitor giữ khóa Ed25519 riêng, cấp biên nhận cho chính xác SHA, run ID và run attempt khi job được phép chạy. Cổng kiểm tra hiệu lực tối đa 300 giây và stop. Phiên đầu sau chuyển tiếp ưu tiên xét duyệt mới các mục cũ với 0 lần thu thập lại. Khi xét duyệt đó hoàn tất, chỉ một lượt nghiên cứu giới hạn có phê duyệt mới được phép đánh giá. Người vận hành dùng cơ chế stop/cancel của môi trường cho job đã chạy, vì biến môi trường của tiến trình đang chạy là snapshot.
4. **Xác nhận kết quả.** Lưu biên nhận monitor, worker và các đầu ra tìm kiếm/trả lời đã lọc, theo đúng SHA và revision. Kiểm tra tiếp tục checkpoint, quyền tối thiểu, chi phí, cooldown và dữ liệu không tự công bố. Khoá cấp quyền và chữ ký vẫn do người vận hành giữ trong hệ thống QA. [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64) · [Cổng phát hành #59](https://github.com/thanhhaitk01/hdvia/issues/59) · [Workflow QA](../.github/workflows/hdvia-continuous-self-qa.yml)

Sau khi có các bằng chứng được xác nhận, đối chiếu lại toàn bộ cổng Giai đoạn 1 trước khi chuyển sang đo chất lượng Giai đoạn 2.
