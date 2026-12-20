# HDVIA 1.0 · Hồ sơ phê duyệt vận hành cho quy trình 13, 27 và 28

**Trạng thái HOLD.** Hai ref `1.0` và `qa/issue-59-release-gate` cùng ở `ec33f9e7ab6b45b9726ccb01ea58590e763a5fa4` khi đối chiếu. Cây Git `d4cf7cd2cbbd0f5f4dfef2cd37627da77094fdb8`, bundle `b5c759b7212407985bb0fdf38eeb68b22e74a039b06e96bb3f480b8d4286d2fd`. Lượt CI `50344269989` đạt admission với STOP=1 và cả năm bước kỹ thuật. Quy trình 13, 27, 28 có `ISOLATED_TRACE_OBSERVED` và `acceptance=NOT_VERIFIED`. Biên nhận chung ghi `independent_operator_verified=false` và `runtime_verified=false`. [Biên nhận CI](https://github.com/thanhhaitk01/hdvia/actions/runs/50344269989/job/155304793899) · [Điều kiện #64](https://github.com/thanhhaitk01/hdvia/issues/64) · [Quyết định #59](https://github.com/thanhhaitk01/hdvia/issues/59)

Các ô dưới đây chờ người có quyền điền bằng bằng chứng thật trong kênh QA được bảo vệ. Ghi liên kết tới quyết định, fingerprint và kết quả đã lọc. Giữ thông tin xác thực, khóa ký và dữ liệu cá nhân trong các hệ thống được cấp quyền.

## 13 · Cơ quan cấp thẻ và nguồn được phép

Theo Điều 60 khoản 2 và Điều 61 khoản 2 Luật Du lịch số 09/2017/QH14, cơ quan chuyên môn về du lịch cấp tỉnh cấp thẻ hướng dẫn viên quốc tế, nội địa và tại điểm. Điều 62–64 giao cấp đổi, cấp lại và thu hồi cho cơ quan nhà nước có thẩm quyền cấp thẻ. Điều 64 khoản 2 quy định cơ quan có thẩm quyền quyết định thu hồi và công bố trên trang quản lý hướng dẫn viên du lịch cùng trang của cơ quan thu hồi. Trước khi đối chiếu, ghi đúng đơn vị hiện có thẩm quyền đối với thẻ và địa phương theo thủ tục đang có hiệu lực, gồm căn cứ phân cấp hoặc ủy quyền nếu có. Đầu mối quản lý CSDL xác nhận điều kiện truy cập và chất lượng kênh dữ liệu. Phạm vi hành nghề còn chịu các điều kiện tại Điều 58. Thời hạn 5 năm tại Điều 58 khoản 4 áp dụng cho thẻ quốc tế và nội địa. [Luật Du lịch, Điều 58–64, trang 26–30](https://vanban.chinhphu.vn/?pageid=27160&docid=190290) · [CSDL trực tuyến hướng dẫn viên](https://huongdanvien.vn/)

| Ô phê duyệt | Hồ sơ cần ghi |
| --- | --- |
| Thẩm quyền đối chiếu | Tên cơ quan cấp thẻ cụ thể, tỉnh/thành, loại thẻ, thủ tục và kỳ hiệu lực. Ghi đầu mối cơ quan xác nhận cấp đổi, cấp lại và thu hồi. Với dữ liệu tổng hợp, ghi đơn vị quản lý CSDL và nguồn quyết định gốc. |
| Quyền truy cập nguồn | Văn bản hoặc điều khoản chính thức, đầu mối ký/xác nhận, mục đích xác minh, môi trường QA được cấp quyền, phương thức được phép, phạm vi hồ sơ và trường dữ liệu tối thiểu, tần suất/giới hạn, thời hạn lưu và xử lý thu hồi quyền. Ghi rõ quyền nếu dự kiến tra định kỳ hoặc tự động. URL trang tra cứu công khai chỉ là đầu mối tham chiếu. |
| Hợp đồng bằng chứng | Định danh thẻ và cá nhân trong phạm vi được duyệt, loại thẻ, cơ quan cấp, ngày cấp và ngày/giờ hết hạn nếu có, trạng thái, mã hoặc tham chiếu quyết định đổi/cấp lại/thu hồi, thời điểm có hiệu lực, thời điểm nguồn cập nhật, thời điểm kiểm tra UTC, revision hoặc digest. Ghi cách xử lý dữ liệu thiếu, cũ, trùng, mâu thuẫn và mất kết nối. |
| Bộ ca đã được cấp quyền | Khớp còn hiệu lực, hết hạn, có đổi/cấp lại, bị thu hồi, sai định danh, thiếu hoặc cũ, nguồn lỗi/mâu thuẫn. Mỗi ca có trạng thái mong đợi do người kiểm duyệt chốt trước. Giữ nguyên quyền tài khoản và gửi kết quả về người có thẩm quyền xử lý hồ sơ. |
| Nghiệm thu | Người phụ trách dữ liệu xác nhận quyền và nguồn. Người kiểm duyệt đối chiếu trạng thái, thời điểm và chứng cứ với đầu mối cấp thẻ. Người vận hành xác nhận không ghi trùng, phát lại giữ lịch sử và stop ngăn lượt mới. |

Luồng `qa.guide_license_cycle` hiện chỉ xét hồ sơ QA theo ngày UTC và nhận fixture nội bộ. Không có adapter nguồn chính thức. Hồ sơ đủ điều kiện nhưng thiếu nguồn nhận `HOLD_OFFICIAL_SOURCE_NOT_AUTHORIZED`. Thay đổi đánh giá trong cùng ngày trả `HOLD_SLOT_ASSESSMENT_CHANGED` và giữ revision cũ. Cổng xử lý hồ sơ hiện hữu tiếp tục quyết định quyền. [Mã kiểm định](guide_license_cycle.py) · [Kết quả QA trước](../docs/hdvia_1_0_phase1_license.md)

## 27 · Đề xuất tiến hóa có giám sát

| Ô phê duyệt | Hồ sơ cần ghi |
| --- | --- |
| Phạm vi đề xuất | Căn cứ từ Self-QA, revision nền chính xác, ID đề xuất, đường dẫn/hàm cho phép, hash nội dung trước và sau, digest bộ ca, các cờ tĩnh, kết quả cơ sở và thử nghiệm. |
| Kiểm định độc lập | Người kiểm định, định danh ứng viên, kết quả trong sandbox trên cùng bộ ca, ca đối chứng hồi quy, khả năng trở lại ứng viên trước và digest các biên nhận. Thay đổi lời gọi nhạy cảm giữ `HOLD_NEW_CAPABILITY_REVIEW`. Kiểm tra tĩnh cung cấp tín hiệu để duyệt. |
| Quyết định áp dụng | Quyết định riêng của người có quyền cho chính bản vá đã kiểm. Đề xuất, điểm QA, hồ sơ huấn luyện, biên nhận #64 và chữ ký của monitor đều giữ phạm vi hiện hữu. Mã chỉ thay đổi qua luồng xét duyệt mã của dự án. |

Biên nhận `ec33f9e` ghi nhận `EDITORIAL_QUALITY_REVIEW` với `execution_authorized=false`. Đây là dấu vết bàn giao hợp lệ để kiểm định kỹ thuật. Bằng chứng vận hành quy trình 27 cần đề xuất đúng SHA được người có thẩm quyền độc lập kiểm định và định danh rõ kết quả dự kiến. [Quy tắc bảo vệ đề xuất](evolution_safety.py) · [Thử nghiệm cố định](evolution_patch_trial.py)

## 28 và #64 · Chuyển tiếp và lượt QA có kiểm soát

| Giai đoạn | Ô phê duyệt và điều kiện xác nhận |
| --- | --- |
| Nhận ứng viên | Ghi ref QA bảo vệ, SHA đầy đủ, cây Git, biên nhận CI trùng SHA và vai trò người bảo trì. Đọc được commit lịch sử `278fafaec5eff5d7e8fd06ded0e91c82c448dc9d` từ checkout đầy đủ. Cấu hình kho và nguồn xác nhận QA riêng. |
| Kiểm kê đang dừng | Chủ kho xác nhận STOP=1, job trước đã dừng và DSN thuộc QA, dùng vai trò bảo trì đã được cấp quyền. Ghi digest hai payload revision 1, cursor, hai completion mở, ba child và ba marker bắt đầu chưa hoàn thành, phân bố 1+2. Dùng lệnh kiểm kê ở dưới. |
| Phê duyệt chuyển tiếp | Người duyệt độc lập ghi quyết định và fingerprint đầu ra từ đúng kho, đúng SHA. Dùng cùng fingerprint khi áp dụng. Handoff revision 2 và marker revision 1 phải cùng commit. Review lịch sử vẫn ở SHA cũ. Sau mất ACK chỉ xác nhận lại đúng cùng cửa sổ và khi các hồ sơ phụ thuộc vẫn khớp. |
| Cổng chạy worker | Người quản lý môi trường `hdvia-preview-qa` xác minh reviewer, login append-only khớp policy, SHA hiện hành khớp SHA được phê duyệt, ngân sách và quyền nguồn. Biên nhận owner v2 trong `SINGLE_OWNER` khớp SHA, fingerprint, actor, run ID, attempt và hạn tối đa 300 giây. Monitor giữ riêng khóa Ed25519, chữ ký cùng SHA/run/attempt, latch và bằng chứng giao cảnh báo. `OWNER_APPROVED_TECHNICAL_QA` không cấp xác nhận độc lập của hai người. |
| Lượt 1 và lượt 2 | Lượt đầu xét lại checkpoint và có `executed_tasks=0`. Khi review mới đã commit đúng revision, một quyết định và chữ ký mới mới cho phép đúng một lượt thu thập giới hạn. Tối đa hai nhiệm vụ, một nguồn tham chiếu mỗi nhiệm vụ, ngân sách gọi nguồn 45 giây, giữ cooldown và giới hạn lần thử. |
| Bằng chứng ra | Ghi receipt marker và review trước/sau, lần thử/dedupe, run ID/attempt, cảnh báo/stop và biên nhận phục hồi. Tách kết quả nghiên cứu khỏi chất lượng câu trả lời. Ghi retest theo claim/revision nếu đủ chứng cứ. Xác nhận `published=0`, `production_writes=0`, `quality_gaps_closed=0`. |

Lệnh hiện hữu cho người bảo trì đã được cấp quyền. Duy trì STOP=1 và các backend PostgreSQL chỉ trên kho QA khi kiểm kê hoặc chuyển tiếp. Chọn đúng SHA đã duyệt và nhận fingerprint từ chính kho QA.

```bash
test "$(git rev-parse HEAD)" = "$APPROVED_QA_SHA" &&
  python -m qa.checkpoint_transition "$APPROVED_QA_SHA"
# Chỉ sau phê duyệt độc lập cho đúng fingerprint:
test "$(git rev-parse HEAD)" = "$APPROVED_QA_SHA" &&
  python -m qa.checkpoint_transition "$APPROVED_QA_SHA" --approved-inventory "$APPROVED_QA_FINGERPRINT"
```

Lượt worker dùng workflow Continuous Self-QA thủ công trên ref `qa/issue-59-release-gate`, `checkpoint_mode=unified_preview`, `target_sha` trùng SHA đã duyệt và `scoped_live=false`. Admission của job này yêu cầu STOP=0 trong một cửa sổ vận hành được cấp phép riêng. Khi thiếu quyền, chữ ký, trạng thái hoặc fingerprint, giữ stop. Nếu kiểm soát thay đổi trong lúc job đang chạy, người có quyền dùng stop và hủy job. [Runbook QA](UNIFIED_PREVIEW_RUNBOOK.md#issue-64-checkpoint-transition) · [Điều khoản quản trị hiện hành](../docs/hdvia_qa_governance_amendment_1.md) · [Đối chiếu hai hash legacy](https://github.com/thanhhaitk01/hdvia/pull/62#issuecomment-7754675219)
