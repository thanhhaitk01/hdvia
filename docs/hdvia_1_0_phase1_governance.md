# HDVIA 1.0 · Quản trị và cổng nghiệm thu Giai đoạn 1

Chủ sở hữu đã phê duyệt phạm vi QA cho đề xuất bên dưới. Quyết định và hợp đồng cập nhật được ghi tại [Sửa đổi 1 về quản trị QA](hdvia_qa_governance_amendment_1.md).

**Đề xuất giữ Giai đoạn 1 ở HOLD. Giai đoạn 2 chưa mở.** Kết quả dưới đây áp dụng cho QA cách ly. Issue #64 còn yêu cầu phê duyệt độc lập khi chuyển tiếp checkpoint và bằng chứng chạy trên kho QA được bảo vệ. Issue #59 đang NO-GO. Báo cáo cũ của Issue #64 ghi nhận `QUESTION_GATE` trên SHA `ae7688d`. Kết quả CI kỹ thuật dưới đây áp dụng cho ứng viên quản trị và không xác nhận cổng chất lượng phát hành trong Issue #59. [Báo cáo Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64#issuecomment-7759670039) · [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64) · [Issue #59](https://github.com/thanhhaitk01/hdvia/issues/59)

- Commit nền `42fd15ce27abd4f429d56d924ea317bf365f4fc5`.
- Commit mã nguồn đã hồi quy `95c3d36937260373bdc69ca1fe71383dd136c82a`, cây `58238609434327b151525496c709b5fa2f74b515`. Commit bàn giao kế tiếp thêm báo cáo này và biên nhận.
- Điểm nghẽn quản trị là sự khác nhau giữa danh tính kỹ thuật và thẩm quyền con người. Luồng cũ xác thực biên nhận monitor theo SHA và lượt chạy, còn quyền người duyệt dựa vào quy trình bên ngoài. Worker và bộ kiểm tra câu trả lời chạy riêng nhưng dùng cùng tài khoản QA. Một chủ sở hữu có thể giữ nhiều trách nhiệm. Để chứng minh hai người duyệt độc lập cần đối chiếu phân công thực tế bên ngoài worker.
- Điểm nghẽn kỹ thuật là phê duyệt người vận hành chưa có revision, thời hạn và biên nhận tiêu thụ gắn với lần chạy. Cổng mới buộc đúng chính sách, danh tính GitHub, SHA, run ID và attempt. Mỗi bước tiêu thụ quyền một lần trên checkpoint PostgreSQL.

## Hợp đồng dùng chung

| Chế độ | Chủ sở hữu và người được giao quyền | Phạm vi hiện hành |
|---|---|---|
| `SINGLE_OWNER` | Chủ sở hữu là người duy nhất ký quyết định cuối cùng, có thể trực tiếp khởi chạy hoặc giao người khác tác nghiệp. Worker dùng tài khoản cơ sở dữ liệu giới hạn. Monitor dùng khóa Ed25519 riêng. | Xác thực trên QA cách ly. Quyết định ghi rõ phạm vi một chủ sở hữu và chưa có xác nhận độc lập của hai người. Cổng #64 vẫn chặn chế độ này. |
| `MULTI_OPERATOR` | Chủ sở hữu giữ quyền quản lý chính sách. Nhân sự nội bộ và thuê ngoài có thể nhận vai trò vận hành hoặc duyệt, có thời điểm hết hạn. Người ký và người khởi chạy phải là hai tài khoản khác nhau. | Hỗ trợ đường chạy được bảo vệ sau khi có đủ quyền. Phân công thực tế và quyền giữ khóa do chủ sở hữu xác nhận theo quy trình độc lập hiện hành. |

- `qa/preview_governance.py` dùng chung schema `hdvia-qa-governance-v1`. Chính sách cố định ID tài khoản GitHub, khóa công khai Ed25519, login PostgreSQL của worker và SHA-256 của khóa monitor ở dạng DER. Một danh tính được giao một vai trò trong mỗi revision. Thu hồi bằng cách bỏ grant, tăng revision và thay policy trong môi trường được bảo vệ. Digest mới làm mất hiệu lực biên nhận cũ ở lần đọc policy tiếp theo. Với job đang chạy, dùng stop và **Cancel workflow** ngay. Job đã nhận biến môi trường giữ bản chụp của policy.
- Hai entrypoint kiểm tra quyền trước khi xử lý hồ sơ. PostgreSQL đối chiếu `session_user` và `current_user` với login đã định danh, sau đó kiểm tra quyền hiệu lực. Worker phải nhận grant trực tiếp. Cổng từ chối login có tư cách thành viên vai trò khác, kể cả vai trò không kế thừa quyền. Login chỉ được đọc tri thức và thêm checkpoint qua hàm hiện có. Biên nhận audit lưu revision qua digest, SHA, run ID, attempt, ID người chạy và người duyệt, hạn dùng và bước đã tiêu thụ. Khóa bí mật nằm trong kho khóa của từng bên.
- Monitor tiếp tục ký riêng và có quyền báo dừng theo lệnh stop, cảnh báo hoặc khi biên nhận hết hạn. Luồng giữ ngân sách gọi nhà cung cấp 45 giây, thời hạn job 6 phút, tối đa hai nhiệm vụ, một nguồn ứng viên cho mỗi nhiệm vụ và các giới hạn số lần thử và cooldown đã có. Khi mất kết nối sau ghi checkpoint, lần gửi lại cùng quyền bị chặn. Checkpoint bàn giao đang chờ có thể chuyển tiếp sang bước kiểm tra mà không lặp thu thập. Lượt mới cần chữ ký đúng attempt và vẫn chịu trạng thái nhiệm vụ đã lưu.
- Phân quyền ứng dụng, CNS, Shared Knowledge Ledger, Self-QA, vòng tự học và mã định danh `hdvia-process-identity-v1` dùng các đường hiện có. Quy trình 27 là `supervised_evolution`, quy trình 28 là `bounded_recovery`. Vai trò QA mới không cấp quyền mã nguồn, cập nhật chính sách dự án, công bố tri thức hay triển khai. Policy này kiểm soát worker Issue #64. Quyền ở GitHub và hạ tầng tiếp tục do các cổng bảo vệ tương ứng thực thi.

## Kiểm định

| Hạng mục | Nền | Ứng viên |
|---|---:|---:|
| Python | 3.305 | **3.313/3.313** |
| PostgreSQL, tính trong tổng Python | 78 | **79/79** |
| Lịch sử, tính trong tổng Python | 94 | **94/94** |
| JavaScript | 24 | **24/24** |
| Tệp QA Node | 2 | **2/2** |
| FAIL / ERROR / SKIP | 0 / 0 / 0 | **0 / 0 / 0** |
| Quy trình / bàn giao có dấu vết QA | 28 / 11 | **28/28 và 11/11** |

Đã xác minh SHA-256 và kích thước của hai fixture niêm phong. **17/17** ca phụ thuộc fixture đã chạy. Kiểm thử mục tiêu đạt **17/17**. Fingerprint bundle `4084756322bca2791651d64cc397da6ead280f7136393315d0524f4b6b74fec0` xác nhận cùng hợp đồng trên 28 quy trình, 11 điểm bàn giao, 12 nhóm năng lực và 10 nhóm công nghệ. [CI commit nền](https://github.com/thanhhaitk01/hdvia/actions/runs/50219534079) · [CI các commit bàn giao trên nhánh 1.0](https://github.com/thanhhaitk01/hdvia/actions/workflows/hdvia-clean-foundation-1-0.yml?query=branch%3A1.0)

Các ca quản trị kiểm tra hai chế độ, đổi policy, hết hạn và thu hồi quyền, tự duyệt, sai vai trò, sai SHA và lượt chạy, chữ ký sai, tái sử dụng khóa monitor và stop giữa chu trình. PostgreSQL xác nhận login quyền tối thiểu và từ chối login lệch policy. Hai kết nối cạnh tranh chỉ tiêu thụ một biên nhận. Kết nối lại vẫn từ chối phát lại. Giao dịch chuyển tiếp được kiểm định với checkpoint giả lập, gồm từ chối inventory thay đổi, gián đoạn và mất xác nhận sau commit. [Ma trận, dấu vết và digest JUnit](../qa_reports/hdvia_1_0_phase1_governance.json)

Các tệp mã nguồn đã thay đổi gồm `qa/preview_governance.py`, `qa/preview_unified_cycle.py`, `qa/unified_review_feedback.py`, `qa/preview_unified_preflight.py`, `qa/preview_security_gate.py`, `qa/unified_cycle_pair.py` và `qa/foundation_version_contract.py`. Kiểm thử và CI cập nhật `tests/test_preview_governance.py`, `tests/test_knowledge_ledger_postgres.py`, `.github/workflows/hdvia-clean-foundation-1-0.yml` và `.github/workflows/hdvia-continuous-self-qa.yml`. Các tệp bàn giao là báo cáo này và JSON liên kết ở trên.

## Issue #64 và thao tác của chủ sở hữu

| Điều kiện | Trạng thái |
|---|---|
| Đối chiếu ref và SHA | Ref QA đọc được ở `9f1d8703e17450023d6180904c06a7844ced0768`. Mô phỏng có hai xung đột đã biết, `national_review_cycle.py` và `tests/test_national_review_cycle.py`. Sau khi chọn hai blob từ ứng viên trong chỉ mục tạm, cây trùng SHA cây ứng viên. SHA merge bảo vệ thực tế còn chờ người được quyền xác nhận. |
| Chuyển tiếp lịch sử | Bộ kiểm thử xác nhận rollback, phát lại và không gán review cũ thành review mới. Chờ kiểm kê fingerprint của kho QA thật và phê duyệt độc lập cho hai nhiệm vụ mở, ba hồ sơ con và ba lần bắt đầu nghiên cứu của `278fafaec5eff5d7e8fd06ded0e91c82c448dc9d`. |
| Worker và monitor | Kiểm thử kỹ thuật xác nhận cổng SHA, khóa tách biệt, quyền tối thiểu, dừng và chống lặp. Quyền trên ref và môi trường được bảo vệ, phê duyệt worker, khóa monitor thật và lần chạy thật còn chờ. |
| Nguồn giấy phép quy trình 13 | QA cách ly có biên nhận xử lý. Xác minh nguồn thật giữ `HOLD_OFFICIAL_SOURCE_NOT_AUTHORIZED` đến khi có quyền nguồn chính thức. |
| Trạng thái sau lượt thật | Cần biên nhận đối chiếu checkpoint, kết quả hai nhiệm vụ tối đa, chất lượng câu trả lời, cảnh báo và số công bố bằng 0. |

1. Trên iPhone, mở Issue #64 và đối chiếu mục đề xuất bên dưới với biên nhận kỹ thuật. Ghi quyết định trong Issue #64 hoặc phân công một người có thể duyệt độc lập theo tiêu chuẩn hiện hành. Quyết định chấp nhận đề xuất cho phép chuẩn bị bản điều chỉnh chính sách riêng để rà soát. Việc chạy thật còn cần các điều kiện trong bảng. [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64)
2. Với chuẩn hiện hành, người bảo trì được quyền đối chiếu ref QA và SHA `1.0`, tích hợp qua luồng ref bảo vệ, giữ hai blob của `1.0` và xác nhận cây kết quả. Kiểm thử SHA merge thực tế. Chủ kho QA giữ stop, chạy kiểm kê checkpoint ở checkout đó và ghi nhận fingerprint. Người duyệt độc lập đối chiếu inventory và phê duyệt fingerprint trước khi áp dụng chuyển tiếp. [Hướng dẫn kiểm kê và hoàn tác hiện hành](hdvia_1_0_phase1_license.md#hướng-dẫn-phê-duyệt-trên-iphone)
3. Người quản lý môi trường xác nhận `hdvia-preview-qa` dùng DSN QA với login quyền tối thiểu, reviewer bảo vệ và khóa monitor thuộc phạm vi riêng. Khi đã có quyền, dùng policy `MULTI_OPERATOR` trong riêng môi trường QA được bảo vệ. Khai báo `HDVIA_QA_GOVERNANCE_POLICY`, `HDVIA_QA_GOVERNANCE_RECEIPT`, `HDVIA_QA_GOVERNANCE_SIGNATURE` cùng các thiết lập monitor hiện hữu. Dùng kho khóa được cấp quyền để ký byte UTF-8 của JSON `hdvia-qa-approval-v1`, theo các trường trong hợp đồng. Policy digest lấy bằng `policy_digest` trong module quản trị. Chữ ký dùng Ed25519 và mã hóa Base64. Cả hai biên nhận phải khớp SHA, GitHub run ID, attempt và thời hạn 300 giây. Chỉ nhập khóa **công khai** vào policy. [Hợp đồng dữ liệu](../qa/preview_governance.py) · [Môi trường GitHub](https://github.com/thanhhaitk01/hdvia/settings/environments)
4. Mở đúng manual workflow, chọn ref QA và `unified_preview`. Cửa sổ đầu xác nhận review mới cho checkpoint chuyển tiếp với 0 lần thu thập lại. Sau đó một phê duyệt mới chỉ cho đúng một lượt thu thập giới hạn. Sai SHA, quyền, fingerprint, stop hoặc chữ ký thì giữ stop và hủy lượt chạy. Quyết định phát hành tiếp tục qua Issue #59. [Continuous Self-QA](https://github.com/thanhhaitk01/hdvia/actions/workflows/hdvia-continuous-self-qa.yml) · [Issue #59](https://github.com/thanhhaitk01/hdvia/issues/59)

## Đề xuất thay đổi tiêu chuẩn QA cho SINGLE_OWNER · Chờ chủ sở hữu duyệt

**Quyết định cần ghi rõ.** Cho phép chủ sở hữu ký mở một lượt QA cách ly theo phạm vi Issue #64 bằng cơ chế một chủ sở hữu, với kết quả ghi là `OWNER_APPROVED_TECHNICAL_QA`. Nhãn này xác nhận người chịu trách nhiệm và sự tách biệt kỹ thuật. Bằng chứng phê duyệt độc lập của hai người vẫn là một hạng mục riêng. Phạm vi đề xuất chỉ gồm dự án một chủ sở hữu và hết hiệu lực khi dự án chuyển sang `MULTI_OPERATOR`.

**Điều kiện.** Xét duyệt theo đúng SHA và fingerprint của checkpoint. Người thực hiện ghi thời điểm dừng, kiểm kê trước và sau, số lần nghiên cứu và kết quả kiểm tra. Worker vẫn giữ quyền tối thiểu. Monitor chạy ngoài quyền điều khiển của worker và ký khóa khác với chủ sở hữu. Hạn mức, stop, cấm tự công bố, cổng #59 và quy tắc Production vẫn được áp dụng. Báo cáo chính thức ghi rõ thiếu phê duyệt hai người và chỉ đề nghị nghiệm thu sau khi có biên nhận vận hành thực tế và các điều kiện còn lại.

**Trình tự.** Chủ sở hữu ghi chấp thuận hoặc giữ chuẩn phê duyệt độc lập tại Issue #64. Nếu chấp thuận, công bố revision tiêu chuẩn và phạm vi giới hạn, rồi mới rà soát thay đổi cổng và workflow theo revision đó. Mã ứng viên hiện tại giữ yêu cầu `MULTI_OPERATOR` cho runtime. [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64)
