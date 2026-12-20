# HDVIA 1.0 · Bàn giao quy trình 13 và Issue #64

**Giai đoạn 1 HOLD. Giai đoạn 2 chưa mở.** Quy trình 13 đã tạo dấu vết tích hợp trong QA. Việc dùng nguồn chính thức và nghiệm thu worker/monitor độc lập cần quyền đã xác nhận.

## Quy trình 13

- Commit nền `b170a5f919e5e032d80d370d855d2c0a42da2e2d`. Commit mã nguồn ứng viên `e6b319409853fe83a1c1c1ecbef69aa271ef2805`, cây `fe3ca0e38af919c84b66212638ad83bf49416130`. Commit bàn giao chỉ thêm báo cáo và biên nhận.
- Điểm kích hoạt QA `python -m qa.guide_license_cycle <application_id>` xét một hồ sơ đã chọn trong ngày UTC. Dùng ràng buộc checkout, epoch PostgreSQL cách ly, khóa checkpoint và cờ stop hiện có. Đầu vào fixture chỉ đi qua kiểm thử nội bộ. Đầu vào thiếu quyền nguồn tạo `HOLD_OFFICIAL_SOURCE_NOT_AUTHORIZED`. Hồ sơ chưa phù hợp, bằng chứng cũ hoặc sai định danh giữ HOLD. Hết hạn, thay thẻ và thu hồi được chuyển thành yêu cầu rà soát. Quyền của hồ sơ vẫn do luồng quản trị hiện hữu quyết định.
- Ca PostgreSQL sử dụng bảng hồ sơ và quyền thực của ứng dụng với dữ liệu giả lập. Hai worker không thể ghi cùng một slot. Sau khi PostgreSQL commit mà lượt chạy mất xác nhận, lần chạy lại đọc biên nhận cũ. Bằng chứng khác trong cùng slot được giữ lại để rà soát, và lệnh stop ngăn mở revision mới.
- Trang gốc `huongdanvien.vn` trả HTTP 200, có tiêu đề “Cơ sở dữ liệu trực tuyến hướng dẫn viên du lịch” và ghi tên Cục Du lịch Quốc gia. Cổng CSDL du lịch cũng trả HTTP 200. Cổng dịch vụ công trả 503 lúc kiểm tra. Kết quả truy cập trang gốc chỉ xác nhận đầu mối tham chiếu. Chưa có bằng chứng về API được phép, phạm vi quyền tra cứu tự động hay cách xác thực thay đổi và thu hồi. Lượt QA không tra số thẻ thật và không thực hiện cuộc gọi nguồn từ worker. [CSDL hướng dẫn viên](https://huongdanvien.vn/) · [CSDL du lịch](https://csdl.vietnamtourism.gov.vn/) · [Cổng dịch vụ công](https://dichvucong.gov.vn/)

Để mở xác minh nguồn thật, người phụ trách dữ liệu cần xác nhận với cơ quan cấp thẻ quyền kiểm tra có hệ thống, định danh đối chiếu, mốc hết hạn, cách nhận trạng thái đổi hoặc thu hồi, tần suất và thời hạn lưu. Giữ phê duyệt hồ sơ ở người có quyền khi bằng chứng thiếu hoặc mâu thuẫn. Lượt QA mô phỏng thời điểm đến hạn theo ngày UTC. Điểm chạy định kỳ Production vẫn ngoài phạm vi bàn giao.

## Thử tích hợp ref QA ở chế độ chỉ đọc

Ref `qa/issue-59-release-gate` được đọc ở SHA `9f1d8703e17450023d6180904c06a7844ced0768`. Merge-base với `1.0` là `5334754ed22a59149f48552622b2f802eb1ca827`. Ref QA có một commit riêng về giới hạn gói bàn giao quốc gia. Mô phỏng `git merge-tree` tìm đúng hai tệp xung đột.

- `national_review_cycle.py`. Bản `1.0` đã bảo toàn giới hạn hữu hạn cho gói báo cáo đầy đủ, đồng nhất producer/consumer và giữ SHA đối chiếu. Giữ nội dung ứng viên `1.0` để bảo toàn giới hạn 16 MiB đã có trong ứng viên.
- `tests/test_national_review_cycle.py`. Giữ ca báo cáo lớn trên 2 MiB, ca loại SHA sai và ca từ chối dữ liệu bị sửa ở `1.0`. Ca mục tiêu đã chạy thành công cùng kiểm thử quy trình 13.
- Sau chọn hai blob từ `1.0` trên chỉ mục tạm, cây mô phỏng trùng cây mã nguồn đã kiểm thử `fe3ca0e38af919c84b66212638ad83bf49416130` và không có chênh lệch tệp. Số này là hash cây, còn SHA commit merge thực tế chỉ được xác định sau khi người có quyền xử lý trên ref được bảo vệ. Nếu họ tích hợp commit bàn giao gồm báo cáo này, cây được chờ là cây của commit bàn giao. Nếu ref đã đổi, chạy lại so sánh trước khi duyệt. [So sánh ref QA và ứng viên](https://github.com/thanhhaitk01/hdvia/compare/9f1d8703e17450023d6180904c06a7844ced0768...e6b319409853fe83a1c1c1ecbef69aa271ef2805)

## Hướng dẫn phê duyệt trên iPhone

1. **Quản lý dự án.** Mở [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64) và [CI của nhánh 1.0](https://github.com/thanhhaitk01/hdvia/actions/workflows/hdvia-clean-foundation-1-0.yml?query=branch%3A1.0) trong Safari hoặc ứng dụng GitHub. Đối chiếu commit bàn giao với lượt CI thành công. Chuyển cho người bảo trì được quyền xử lý ref QA hai tệp xung đột ở trên. Nếu iPhone không có chức năng xử lý xung đột, người bảo trì thực hiện trên máy làm việc rồi gửi lại liên kết commit và CI.
2. **Người bảo trì ref QA.** Kiểm tra ref vẫn ở `9f1d870…`. Tích hợp qua quy trình được bảo vệ của dự án, giữ hai tệp từ ứng viên và xác nhận cây. Chạy kiểm thử đúng SHA kết quả. Ghi SHA đó cạnh SHA nguồn và hash cây để người quản lý kiểm tra trên GitHub. Xác nhận `hdvia-preview-qa` có người duyệt độc lập và secret trỏ vào QA được phép. Cổng checkout và nhánh giữ nguyên theo workflow.
3. **Chủ kho checkpoint QA và người duyệt độc lập.** Giữ `HDVIA_AUTOMATION_STOP=1`. Chủ kho dùng vai trò chuyển tiếp đã được cấp quyền để chạy `python -m qa.checkpoint_transition <SHA-đã-kiểm>` tại checkout QA đúng SHA. Đối chiếu bản gốc `278fafaec5eff5d7e8fd06ded0e91c82c448dc9d`, hai nhiệm vụ mở, ba hồ sơ con và ba dấu mốc bắt đầu. Fingerprint phê duyệt phải là đầu ra mới từ chính kho đó, không lấy giá trị từ fixture. Người duyệt xác nhận fingerprint trong luồng phê duyệt nội bộ. Chủ kho chạy lại với `--approved-inventory <fingerprint>` và xác nhận handoff revision 2 cùng review cũ còn nguyên.
4. **Người vận hành worker và monitor độc lập.** Mở [workflow Continuous Self-QA](https://github.com/thanhhaitk01/hdvia/actions/workflows/hdvia-continuous-self-qa.yml), chọn Run workflow, ref QA và chế độ `unified_preview`, rồi nhập đúng SHA đã được duyệt. Worker dùng vai trò append-only của QA. Monitor dùng kho khóa được bảo vệ để ký đúng SHA, run ID, run attempt và thời hạn 300 giây. Mở lượt chạy khi người duyệt xác nhận quyền, stop và hạn mức. Chờ biên nhận xét duyệt mới của checkpoint đã chuyển với 0 lần thu thập lại, sau đó chỉ cho một lượt thu thập có phê duyệt mới, tối đa hai nhiệm vụ và một nguồn mỗi nhiệm vụ. Kiểm tra cooldown, số lần thử, kết quả review và 0 công bố tự động.
5. **Dừng và phục hồi.** Nếu SHA, fingerprint, quyền, chữ ký, nguồn hoặc biên nhận lệch, giữ stop và dùng nút Cancel workflow đang chạy. Trước commit, giao dịch lỗi tự hoàn tác. Sau commit, giữ các revision bất biến và xác minh marker bằng đúng fingerprint trong cùng cửa sổ nếu bị mất xác nhận. Nếu cửa sổ đã tiến tiếp, người có thẩm quyền rà soát trước khi mở một chuyển tiếp khác. [Checkpoint và quy tắc hiện hữu](hdvia_1_0_phase1_gate.md#issue-64--thao-tác-thuộc-quyền-người-vận-hành) · [Cổng phát hành #59](https://github.com/thanhhaitk01/hdvia/issues/59)

## Kết quả nghiệm thu kỹ thuật

| Hạng mục | Kết quả |
|---|---:|
| Python | **3.305/3.305**, 0 FAIL, 0 ERROR, 0 SKIP |
| PostgreSQL, đã nằm trong tổng Python | **78/78** |
| Lịch sử, đã nằm trong tổng Python | **94/94** |
| JavaScript | **24/24** |
| Tệp QA Node | **2/2** |
| Dấu vết tích hợp QA | **28/28 quy trình**, **11/11 điểm bàn giao** |

Trình hồi quy xác minh hai fixture niêm phong, cây Git và bundle phiên bản `f7156f94c34f8dc4350e9a0a1eab16c03f001b487c87fc713f6685bfebcdb43f`. Ma trận gắn SHA và digest JUnit, và đánh dấu riêng xác nhận của người vận hành độc lập. [Biên nhận và ma trận](../qa_reports/hdvia_1_0_phase1_license.json)

## Các điều kiện còn lại

| Điều kiện | Trạng thái |
|---|---|
| Cơ chế thu hồi/hết hạn giấy phép, chống trùng và phục hồi | Đã kiểm định QA bằng dữ liệu giả lập. Nguồn thật giữ HOLD. |
| SHA worker trên ref QA | Có mã nguồn và cây tích hợp đã kiểm tra. Chờ người bảo trì chốt commit hợp lệ trên ref QA. |
| Fingerprint và chuyển tiếp checkpoint thực tế | Giữ HOLD đến khi chủ kho QA và người duyệt đối chiếu fingerprint trên đúng kho lịch sử. |
| Monitor độc lập và chữ ký Ed25519 | Cổng kỹ thuật hiện hữu đã được kiểm thử QA. Chờ người vận hành độc lập xác nhận run. |
| Vòng nghiên cứu QA có phê duyệt | Chưa chạy trên kho được quản lý độc lập. |
