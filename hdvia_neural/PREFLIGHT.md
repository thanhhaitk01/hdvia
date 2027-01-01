# HDVIA · Kiểm tra trước khi huấn luyện

Dùng `hdvia_neural.preflight` trên máy Linux riêng, từ thư mục gốc dự án, với Python 3.12. Lệnh mặc định chỉ kiểm tra tệp và ước tính kích thước. Muốn chạy thử trên CPU, thêm `--rehearse` và dùng môi trường có NumPy. Không thêm NumPy vào ứng dụng web.

## Tự kiểm tra bằng dữ liệu mẫu

```bash
python -m hdvia_neural.preflight /tmp/hdvia-preflight --demo
OPENBLAS_NUM_THREADS=1 python -m hdvia_neural.preflight /tmp/hdvia-preflight \
  --demo --rehearse --epochs 2 --seconds 60 --quota-mib 128
```

Bộ mẫu có 78 ca học, 13 ca xác thực và 26 ca kiểm thử. Sáu đầu phân loại dùng chung 34.477 tham số. Số liệu đo từ bộ này chỉ xác nhận quy trình kỹ thuật chạy được. Chưa thể dựa vào đó để dự tính thời gian hoặc giá thuê GPU cho dữ liệu thật.

## Dữ liệu đã qua duyệt

Chỉ dùng bản JSONL nội bộ đã được duyệt về quyền sử dụng, loại bỏ thông tin nhận dạng và tách theo nguồn. Dùng SHA-256 của **chính tệp đã qua duyệt**, nhận từ bước duyệt độc lập. Mã băm dùng để đối chiếu nội dung, không chứng minh quyền sử dụng. Quy tắc dò dữ liệu riêng tư trong mã chỉ nhận ra một số mẫu thường gặp. Không nối công cụ với cơ sở dữ liệu hoặc nhật ký web.

```bash
python -m hdvia_neural.preflight /tmp/hdvia-preflight \
  --input "$HDVIA_REVIEWED_JSONL" --approved-digest "$HDVIA_APPROVED_SHA256"

OPENBLAS_NUM_THREADS=1 python -m hdvia_neural.preflight /tmp/hdvia-preflight \
  --input "$HDVIA_REVIEWED_JSONL" --approved-digest "$HDVIA_APPROVED_SHA256" \
  --rehearse --epochs 2 --seconds 60 --quota-mib 128
```

Cả hai lệnh đối chiếu mã băm 64 ký tự hex chữ thường trước khi phân tích và một lần nữa trên dữ liệu thực sự đã đọc. Đổi thứ tự dòng hoặc kiểu xuống dòng sẽ làm thay đổi mã băm. Tệp ngoài phải có nguồn `reviewed`. Chỉ `--demo` dùng nguồn `synthetic`.

| Thành phần | Yêu cầu |
| --- | --- |
| Tệp | JSONL UTF-8, tối đa 64 MiB, mỗi dòng tối đa 32 KiB, mỗi tập tối đa 50.000 dòng |
| Trường chung | `id`, `group`, `head`, `label`, `split`, `source`, không có trường bổ sung ngoài đầu vào |
| Phân loại văn bản | `head` thuộc `semantics`, `context`, `relations`, `routing`, `language`, thêm `text` tối đa 4.096 ký tự |
| Phân loại ảnh | `head` là `vision`, thêm `pixels` gồm 192 số nguyên từ 0 đến 255 cho ảnh RGB 8×8 |
| Nhãn | Mỗi đầu có từ 2 đến 256 lớp. Mã nhãn bắt đầu bằng chữ cái ASCII, tiếp theo được dùng chữ cái ASCII, chữ số, dấu gạch dưới và gạch nối, tổng tối đa 80 ký tự |
| Tách tập | `train`, `validation`, `test` đều phải đủ sáu đầu và đủ mọi lớp |
| Chống trùng | Mã ca duy nhất. Mọi biến thể từ cùng một nguồn phải giữ chung `group` trong một tập. Kiểm tra văn bản đã chuẩn hóa và ảnh có cùng hướng vectơ RGB giữa các tập |

Phải gán nhóm theo nguồn gốc ngay khi chuẩn bị dữ liệu. Chương trình không thể tự nhận ra mọi câu diễn đạt lại, ảnh đã cắt hoặc nguồn bị gán sai nhóm.

## Đọc kết quả và xử lý giới hạn

- Mã thoát 0 trả JSON tổng hợp qua đầu ra chuẩn. `validated_only` xác nhận kiểm tra đầu vào. `cpu_rehearsed` xác nhận chạy xong số vòng yêu cầu trên CPU. Mã 2 trả `blocked` và mã lý do qua đầu ra lỗi. Công cụ không in đường dẫn, mã mẫu, nhãn cụ thể, câu văn hay ảnh.
- `dataset.fp32_weight_bytes` là dung lượng trọng số. `fit_feature_matrix_bytes` chỉ tính ma trận đặc trưng của hai tập học và xác thực. `process_peak_rss_bytes` ghi đỉnh bộ nhớ toàn tiến trình. Các số này không tương đương VRAM.
- `measurement.epochs` ghi thời gian thực, thời gian CPU, số lượt mẫu học mỗi giây và tổng byte của hai bản lưu ở cuối từng vòng. Từ vòng thứ hai, công cụ tiếp tục từ bản lưu gần nhất. Mỗi lần đo bao gồm chuẩn bị lại đặc trưng, xác thực và ghi bản lưu. Thời gian kiểm tra lại bản lưu sau từng vòng nằm trong tổng thời gian lệnh. Không chấm tập kiểm thử hoặc xuất trọng số.
- Dùng thư mục riêng của tài khoản chạy, quyền 0700, không qua liên kết tượng trưng. Công cụ khóa thư mục khi chạy, cộng các tệp đã có và yêu cầu dư ít nhất 100 MiB trong hạn mức lẫn trên ổ đĩa. Mặc định hạn mức thư mục là 128 MiB. Lệnh chỉ xóa thư mục tạm do nó tạo khi hoàn tất hoặc khi gặp lỗi đã xử lý. Nếu tiến trình bị tắt đột ngột, phần còn lại vẫn được tính vào lần sau.
- Chạy thử từ 1 đến 3 vòng. Thời hạn mềm từ 1 đến 3.600 giây áp dụng chung cho cả lệnh. Một thao tác dở dang có thể kết thúc sau hạn. Kết quả quá hạn bị loại.
- `estimated_external_compute_units` bằng 0 vì lệnh này chỉ dùng CPU cục bộ. Chỉ số này không đo điện năng. `gpu_cost_estimate` và `cuda_measurement` vẫn trống. Chưa có phép đo CUDA độc lập, ngân sách được duyệt và cơ chế tắt máy bên nhà cung cấp. Lệnh không cấp quyền thuê máy, phát hành hay tích hợp web.

Kiểm tra tự động bằng `python -m pytest -q tests/test_hdvia_neural_preflight.py`. Các ca kiểm tra đường dẫn dữ liệu đã duyệt cũng dùng bản ghi giả lập.
