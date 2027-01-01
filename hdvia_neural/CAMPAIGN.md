# HDVIA · Huấn luyện cục bộ có kiểm soát

## Phân biệt hai phép thử

- `qa.rehearse_comparison` tái tạo bộ phân loại ý định so sánh bằng các mẫu giả lập có sẵn. Chỉ dùng CPU, trình biên dịch GNU C++ và các phụ thuộc dự án. Mã gốc dùng 8.000 mẫu huấn luyện, 100 triệu bước cập nhật. Lệnh so khớp từng byte với hệ số hiện hành rồi mới chạy hai nhóm kiểm tra nhận diện. Điểm đo gồm cả luật nhận diện có sẵn. Kết quả không cho biết độ chính xác riêng của mạng sáu đầu hoặc mức cải thiện trên người dùng thật.
- `hdvia_neural.pilot` huấn luyện mạng nhỏ sáu đầu. Bộ mẫu đi kèm phục vụ kiểm tra kỹ thuật. Tệp huấn luyện thật phải được phê duyệt riêng. Không lấy câu hỏi nghiệm thu, bản ghi người dùng, dữ liệu truy xuất hoặc nhãn QA để tự tạo tệp đã duyệt.

Chạy lệnh dưới đây từ gốc dự án trên máy Linux riêng, với Python 3.12. Thư mục kết quả so sánh phải ở ngoài mã nguồn và chưa tồn tại. Lệnh không ghi đè trọng số ứng dụng.

```bash
python -m qa.rehearse_comparison /tmp/hdvia-comparison-run-01
```

Hai tệp kết quả là `comparison_weights.py` và `comparison.training.json`. Nếu trình biên dịch hoặc mã đầu vào cho hệ số khác, công cụ dừng trước khi báo kết quả hồi quy.

## Chuẩn bị mạng sáu đầu

Dùng [hướng dẫn kiểm tra đầu vào](PREFLIGHT.md) để hiểu yêu cầu JSONL, phạm vi phê duyệt và giới hạn. Kiểm tra trên CPU trước khi quyết định thời lượng. Không dùng tốc độ CPU để suy ra chi phí hay dung lượng VRAM của GPU.

```bash
mkdir -m 700 /tmp/hdvia-campaign
OPENBLAS_NUM_THREADS=1 python -m hdvia_neural.preflight /tmp/hdvia-campaign \
  --input "$HDVIA_REVIEWED_JSONL" --approved-digest "$HDVIA_APPROVED_SHA256" \
  --rehearse --epochs 2 --seconds 60 --quota-mib 256
```

Đường dẫn dưới `/tmp` chỉ minh họa. Thực tế cần thư mục riêng trên ổ bền vững. Giữ nguyên thư mục cha suốt chiến dịch. Khi đủ quyền huấn luyện, dùng cùng tệp, cùng mã băm đã duyệt và một tên đợt mới. Ví dụ sau yêu cầu 10 vòng, tối đa mềm 120 giây, dùng CPU.

```bash
OPENBLAS_NUM_THREADS=1 python -m hdvia_neural.pilot \
  "$HDVIA_REVIEWED_JSONL" /tmp/hdvia-campaign/run-01 \
  --approved-digest "$HDVIA_APPROVED_SHA256" --backend cpu \
  --epochs 10 --seconds 120 --quota-mib 256
```

Tập xác thực quyết định bản tốt nhất. Khi hoàn tất, thư mục đợt có `best.npz`, `latest.npz` và `receipt.training.json`. Với tệp đã duyệt, trường `test_scored` giữ giá trị sai và `evaluation` trống. Nếu quá hạn, chỉ tiếp tục đợt bị gián đoạn có bản lưu hợp lệ bằng cùng lệnh thêm `--resume`. Giữ nguyên tệp, đích, số vòng mục tiêu và môi trường tính toán. Thời hạn được tính mới cho mỗi lần gọi. Nếu cần kế thừa bản tốt nhất, tạo đợt mới trong cùng thư mục cha và thêm `--initial-checkpoint /tmp/hdvia-campaign/run-01/best.npz`.

## Đánh giá độc lập một lần

Sau khi đã chọn xong ứng viên bằng tập xác thực, người đánh giá mới chạy lệnh sau cho ứng viên đó. Lệnh kiểm tra lại tệp đã duyệt và mã băm của trọng số rồi ghi `review.training.json`.

```bash
python -m hdvia_neural.pilot "$HDVIA_REVIEWED_JSONL" /tmp/hdvia-campaign/run-01 \
  --approved-digest "$HDVIA_APPROVED_SHA256" --score-once --quota-mib 256
```

- Mỗi tập đã duyệt được ghi dấu theo mã ca, nhóm nguồn và đầu vào đã chuẩn hóa. Các đợt trong cùng thư mục không được đổi vai trò của chúng giữa tập học, xác thực và kiểm thử. Ảnh có cùng hướng vectơ sau chuẩn hóa được xem là trùng. Cần gán đúng nhóm cho mọi biến thể trước khi chia dữ liệu.
- Công cụ đánh dấu tập kiểm thử đã dùng trước khi tính điểm. Nếu lệnh bị gián đoạn sau khi đánh dấu, cần điều tra riêng. Không xóa dấu để xem lại. Khi đã dựa vào kết quả để sửa mô hình, cần tập kiểm thử mới độc lập. Bộ nghiệm thu cuối cùng của HDVIA phải nằm ngoài các tệp huấn luyện.
- Cơ chế này chỉ bảo vệ những đợt chạy cùng thư mục qua CLI trên máy tin cậy. Người vận hành có quyền đọc JSONL vẫn có thể xem nhãn. Cần quy trình tách quyền riêng. Không chia sẻ các tệp ẩn, mã băm hoặc trọng số ra ngoài phạm vi được duyệt.

## Dung lượng và chi phí

- Khóa độc quyền thư mục cha trong lúc chạy. Hạn mức mặc định 256 MiB tính cả tệp cũ. Cần dư 100 MiB cho hai bản lưu, tệp thay thế khi ghi và biên bản. Tệp dấu phân tập mới được tính thêm trước khi bắt đầu. Không dò Neon hay tự xóa đợt cũ.
- CPU cục bộ không phát sinh tiền thuê từ công cụ. Điện năng và chi phí máy chưa được đo. CUDA cần phép đo độc lập, hạn mức được duyệt và tắt máy tại nhà cung cấp. Xem các trường ngân sách trong [README](README.md).
- Với một đợt CUDA đã được cấp quyền riêng, công cụ giữ trước chi phí tối đa đã làm tròn theo đơn vị tính tiền, gồm thời gian tắt máy và phí cố định. Mỗi lần tiếp tục có khoản giữ mới. Không tự hoàn khoản giữ khi lỗi. Cộng các khoản trong cùng thư mục và tháng UTC. Khai báo chi phí ngoài các khoản giữ này trong `spent`, chi phí khác cần dành trước trong `reserved`. Hạn mức tháng thấp nhất đã ghi có hiệu lực đến hết tháng. Lệnh từ chối kỳ tính tiền kéo qua hai tháng.
- Sổ cục bộ không gom được các máy hoặc thư mục khác và không thay thế hạn mức tại nhà cung cấp. Phải cập nhật ngân sách bên ngoài mỗi lần chạy. Công cụ không thuê máy, gửi dữ liệu, tích hợp lên web hoặc cấp phép phát hành.
