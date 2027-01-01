# Đăng nhập HDVIA 1.0

Người dùng có thể đăng ký miễn phí bằng email và mật khẩu. Biểu mẫu đăng ký cho phép chọn người dùng hoặc hướng dẫn viên. Quyền hướng dẫn viên vẫn cần phê duyệt. Danh sách cộng đồng thông thường ẩn các doanh nghiệp đối tác. Hồ sơ hiện có, đường dẫn nghiệp vụ và công cụ kiểm duyệt của quản trị viên vẫn được giữ.

## Đăng nhập nhanh

Trang đăng nhập hiển thị “Chưa bật” cho phương thức chưa được cấu hình. Trang đăng ký chỉ hiển thị phương thức đã bật. Đăng nhập dùng liên kết tài khoản có sẵn. Để tạo tài khoản mới, chọn đăng ký và xác nhận chính sách trước. Nếu đã có tài khoản HDVIA, vào mục Kết nối tài khoản sau khi đăng nhập để liên kết thêm phương thức. Không tự ghép tài khoản theo email.

| Nhà cung cấp | Biến cấu hình riêng tư | Đường dẫn trả về |
| --- | --- | --- |
| Google | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | `/auth/google/callback` |
| Facebook | `FACEBOOK_CLIENT_ID`, `FACEBOOK_CLIENT_SECRET` | `/auth/facebook/callback` |
| Apple | `APPLE_CLIENT_ID`, `APPLE_CLIENT_SECRET` | `/auth/apple/callback` |

Đăng ký URL HTTPS đầy đủ cho từng tên miền được sử dụng. Với Apple, dùng Services ID cho web và JWT bí mật do chủ ứng dụng ký, còn hiệu lực. Để khóa riêng ngoài ứng dụng. Đặt bí mật trong kho cấu hình của môi trường phù hợp và xoay vòng trước khi JWT hết hạn. Tên miền cần khớp `HDVIA_ALLOWED_HOSTS`, mặc định gồm `hdvia.vn` và `www.hdvia.vn`.

Luồng Apple chỉ dùng định danh `sub` từ ID token đã xác minh. Ứng dụng không yêu cầu Apple cung cấp tên hoặc email. Luồng trả mã qua HTTPS GET để giữ cookie phiên `SameSite=Lax`. Cần kiểm tra trực tiếp trên tên miền đã đăng ký trước khi xác nhận đăng nhập thật. Kiểm thử cách ly dùng khóa tạm và dữ liệu giả, không kết nối đến nhà cung cấp.
