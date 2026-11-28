# HDVIA Beta 1.30.2 – Account Policy

- Chỉ có một tài khoản quản trị duy nhất: tài khoản có email `HDVIA_ADMIN_EMAIL`.
- Tài khoản quản trị được bootstrap thành `SUPER_ADMIN`.
- Tài khoản đăng ký mới luôn bắt đầu ở `USER / UNVERIFIED`.
- HDV và đối tác phải được quản trị viên duyệt trước khi nhận quyền tương ứng.
- Không chạy xoá tài khoản trong `init_db()`; cleanup tài khoản là thao tác một lần bằng `scripts_cleanup_accounts.py` để tránh xoá dữ liệu người dùng ở các lần khởi động sau.
