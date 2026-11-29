# HDVIA Beta 1.90.3.4 – Continuous Knowledge & Media Learning

## Mục tiêu
HDVIA chuyển từ kho dữ liệu tĩnh sang pipeline bổ sung tri thức và hình ảnh liên tục, có nguồn gốc, phát hiện thay đổi và đồng bộ additive.

## Pipeline
External discovery → acquisition → provenance/quality selection → active reference → fingerprint/change detection → auto_seed → runtime warehouse → Journey/AI.

## 24/7 operation
GitHub Actions chạy mỗi 15 phút để xử lý batch giới hạn. Đây là cơ chế continuous polling; thời điểm chạy thực tế còn phụ thuộc GitHub Actions scheduler.

## Governance
- Không sao chép nguồn bị chặn.
- Không tự bịa dữ liệu.
- ACTIVE trong auto_seed nghĩa là **active reference**, không đồng nghĩa con người đã chứng thực.
- Dữ liệu có nguồn, license/attribution và fingerprint.
- Dữ liệu curated hiện có không bị ghi đè.
- Media lưu metadata/provenance; binary chỉ được lưu khi quyền nguồn cho phép.

## Runtime sync
`app.py` nạp `data/warehouse/auto_seed.json` theo kiểu additive vào `warehouse_records`, chỉ thêm ID chưa tồn tại.


## 1.90.3.4 change
- Hardened all GitHub Actions workflow trigger declarations by quoting the reserved `on` key.
- Preserved existing schedules and manual `workflow_dispatch` triggers.
- No application UI/module changes.
