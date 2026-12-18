# Sửa đổi 1 · Quản trị QA của HDVIA

**Revision** `hdvia-qa-governance-amendment-1`. Chủ sở hữu đã phê duyệt mô hình `SINGLE_OWNER` cho QA cách ly và cho phép chuẩn bị tiêu chuẩn cùng kiểm định kỹ thuật. Giai đoạn 1 giữ **HOLD**. Giai đoạn 2 chưa mở. Quyết định phát hành vẫn thuộc Issue #59. [Issue #64](https://github.com/thanhhaitk01/hdvia/issues/64) · [Issue #59](https://github.com/thanhhaitk01/hdvia/issues/59)

HDVIA hiện thuộc sở hữu cá nhân, định hướng công ty TNHH một thành viên. Một chủ sở hữu quản lý quyền tập trung, có thể giao các vai trò có thời hạn cho nhân sự nội bộ hoặc thuê ngoài. Chủ sở hữu giữ quyền ký cuối cùng trong `SINGLE_OWNER`. Quyền vận hành, kiểm toán, chăm sóc khách hàng và các dịch vụ thuê ngoài được cấp theo phạm vi nhiệm vụ. Bản sửa đổi này cấp phạm vi kỹ thuật cho luồng QA Issue #64. Các vai trò nghiệp vụ vẫn được quản lý tại các cổng tương ứng.

## Hợp đồng áp dụng

| Kiểm soát | Quy định |
|---|---|
| Nơi và thời điểm | Chỉ workflow thủ công `unified_preview` trên ref QA được bảo vệ `qa/issue-59-release-gate`, đúng SHA đã duyệt, trong `hdvia-preview-qa`. |
| Quyền chủ sở hữu | Dùng policy `hdvia-qa-governance-v1` với mode `SINGLE_OWNER`. ID chủ sở hữu và khóa công khai Ed25519 nằm trong policy bảo vệ. Chủ sở hữu ký ngay cả khi người được ủy quyền là người chạy workflow. |
| Phê duyệt kỹ thuật | Biên nhận `hdvia-qa-owner-technical-approval-v2` đưa SHA, fingerprint chuyển tiếp, digest policy, revision sửa đổi, GitHub actor, approver, run ID và attempt vào cùng chữ ký. Hiệu lực tối đa 300 giây và chịu hạn của quyền ủy nhiệm. Biên nhận v1 của `SINGLE_OWNER` chỉ dùng để đối chiếu, thiếu quyền chạy. |
| Checkpoint | Worker và bước kiểm tra đầu ra đối chiếu fingerprint đã ký với marker chuyển tiếp và bản bàn giao bất biến revision 2 dưới khóa catalog hiện hữu. Quy trình kiểm kê, phê duyệt và chuyển tiếp checkpoint được bảo vệ theo hợp đồng trước đó. Biên nhận chạy không cấp quyền áp dụng chuyển tiếp hoặc thay đổi lịch sử. |
| Monitor và giới hạn | Monitor ký riêng bằng khóa Ed25519 khác với khóa chủ sở hữu. Worker dùng login PostgreSQL quyền tối thiểu. Giữ stop, kiểm tra hạn dùng, chống phát lại từng bước, ngân sách gọi nguồn 45 giây, giới hạn hai nhiệm vụ và một nguồn ứng viên mỗi nhiệm vụ. |
| Biên nhận | Hai bước phải trả kết quả có cùng digest phê duyệt và fingerprint. Biên nhận tổng hợp ghi `governance_status=OWNER_APPROVED_TECHNICAL_QA`, `independent_human_acceptance_verified=false` và `release_authorized=false`. Hạng mục phê duyệt độc lập của hai người tiếp tục được ghi nhận riêng. |
| Mở rộng và thu hồi | Khi đủ người hoặc đơn vị được ủy quyền, cập nhật policy lên revision mới và chuyển sang `MULTI_OPERATOR`. Chế độ này giữ hợp đồng v1 và yêu cầu người ký khác người thực hiện. Biên nhận kỹ thuật của chủ sở hữu mất hiệu lực theo digest policy mới. Khi cần thu hồi quyền đang chạy, dùng stop và hủy job đang mở. |

## Cấu trúc biên nhận của chủ sở hữu

Ký đúng byte UTF-8 của JSON bằng khóa Ed25519 của chủ sở hữu. Đặt JSON và chữ ký Base64 vào các biến `HDVIA_QA_GOVERNANCE_RECEIPT` và `HDVIA_QA_GOVERNANCE_SIGNATURE` đã có trong môi trường QA được bảo vệ. Mẫu dưới đây mô tả tên trường. Các giá trị trong dấu góc lấy từ chính lần kiểm kê và workflow đã được duyệt.

```json
{
  "schema": "hdvia-qa-owner-technical-approval-v2",
  "action": "RUN_OWNER_TECHNICAL_QA",
  "standard_revision": "hdvia-qa-governance-amendment-1",
  "policy_digest": "<SHA-256 canonical policy>",
  "target_sha": "<SHA commit trên ref QA>",
  "checkpoint_fingerprint": "<SHA-256 inventory của marker chuyển tiếp>",
  "actor_id": "<GitHub actor ID>",
  "approver_id": "<GitHub ID của chủ sở hữu>",
  "run_id": "<GitHub run ID>",
  "run_attempt": "<GitHub run attempt>",
  "issued_at": 0
}
```

`issued_at` là thời điểm ký dạng Unix UTC, tính bằng giây. Digest policy tính bằng `policy_digest()` trong module quản trị, còn fingerprint lấy từ đúng kho QA đã kiểm kê. Monitor cung cấp biên nhận riêng, cùng SHA, run ID và attempt. [Hợp đồng kiểm tra chữ ký](../qa/preview_governance.py) · [Quy trình kiểm kê và xử lý stop](hdvia_1_0_phase1_governance.md#issue-64-và-thao-tác-của-chủ-sở-hữu)

## Ranh giới kiểm định

Phiên này chuẩn bị mã và tiêu chuẩn trên nhánh `1.0`. Dữ liệu thử, khóa ký và PostgreSQL dùng cho kiểm định là tài nguyên cách ly. Tích hợp ref được bảo vệ, xác minh fingerprint thật, thiết lập chính sách và thực thi workflow QA vận hành thuộc người đã được cấp quyền. Cổng #59, quyền công bố tri thức, quyền Production và trạng thái Giai đoạn 1 tiếp tục chịu quy trình nghiệm thu hiện hữu.
