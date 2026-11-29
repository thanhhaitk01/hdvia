# HDVIA BETA 2.0 — Vercel 404 + GitHub Actions Patch

Phạm vi patch nhỏ, chỉ ghi đè các tệp liên quan:
- `hdvia2_intelligence.py`: runtime state dùng `/tmp/hdvia` khi chạy trên Vercel.
- `app.py`: Flask khởi tạo theo runtime `/tmp/hdvia` và dùng HDVIA 2.0 intelligence layer.
- `api/index.py`: entrypoint Flask ổn định cho Vercel.
- `.github/workflows/*.yml`: cập nhật `actions/checkout` và `actions/setup-python` sang runtime Node 24 hiện hành.

Không thay đổi giao diện, module nghiệp vụ, dữ liệu kho, hay cấu trúc UI.
