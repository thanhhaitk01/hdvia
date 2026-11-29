# HDVIA 1.90.3 – Authentication & Identity Governance

## Mục tiêu
Hoàn thiện luồng đăng nhập nhanh, đăng ký xác thực và phân quyền theo nguyên tắc:

- Mọi tài khoản mới đăng nhập nhanh mặc định là Khách du lịch (`USER`).
- Hồ sơ HDV/Đối tác chưa được quản trị viên xác thực vẫn dùng quyền Khách du lịch.
- Chỉ khi `verification_status=VERIFIED` mới được nâng lên quyền nghiệp vụ.
- Không tạo tài khoản mới khi nâng vai trò.
- Một tài khoản có thể liên kết nhiều phương thức đăng nhập.
- Luồng đồng ý chính sách giữ đúng nhà cung cấp đã chọn, không gây vòng lặp Login → Register → Login.
- Tài khoản quản trị giữ quyền `SUPER_ADMIN` và có audit log.

## Trạng thái chuẩn
`UNVERIFIED → PENDING → VERIFIED | REJECTED | SUSPENDED`

Quyền nghiệp vụ:
`USER` = Khách du lịch; `GUIDE` = HDV đã xác thực; `PARTNER` = Đối tác đã xác thực.

## Luồng HDV
`USER → gửi hồ sơ → PENDING + USER → quản trị duyệt → VERIFIED + GUIDE`

Từ chối:
`PENDING → REJECTED + USER`

## Luồng Đối tác
`USER → gửi hồ sơ → PENDING + USER → quản trị duyệt → VERIFIED + PARTNER`

Loại đối tác được lưu ở `user_identity_profiles.account_type`:
`TOUR_OPERATOR`, `TRANSPORT`, `HOTEL`, `RESTAURANT`, `SHOPPING`.

## Bảo vệ quyền
Backend tính `effective_role`. GUIDE/PARTNER chưa VERIFIED không nhận quyền nghiệp vụ dù dữ liệu role cũ còn sót lại trong DB.

## Kiểm thử bắt buộc
1. Google/Facebook quick login từ phiên mới.
2. Consent → quay lại đúng provider.
3. Tạo USER mới và đăng nhập lại.
4. HDV PENDING vẫn dùng được chức năng USER.
5. Admin approve → GUIDE + VERIFIED.
6. Admin reject → USER + REJECTED.
7. Partner PENDING → USER.
8. Partner VERIFIED → PARTNER.
9. Logout → session kết thúc.
10. Không cho non-admin tự nâng quyền.

## 1.90.3.1 – Authentication Identity Patch
- Bổ sung luồng đăng ký xác thực Đối tác thật sự: hồ sơ được lưu `PENDING_REVIEW` và tài khoản vẫn giữ quyền USER/Khách du lịch.
- Bổ sung các nhóm đối tác: lữ hành, vận chuyển, khách sạn/resort, nhà hàng, cửa hàng mua sắm.
- Giữ nguyên luồng xác thực HDV và quy tắc nâng quyền chỉ khi `VERIFIED`.
- Không thay đổi giao diện nền 1.30.2; chỉ bổ sung trang hồ sơ đối tác cần thiết.
