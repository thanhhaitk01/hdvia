# HDVIA · Đo thử hai thế hệ mô hình trên CPU

Lệnh này chạy trong môi trường Linux riêng với Python 3.12 và NumPy. Mọi dữ liệu đều do mã mẫu tạo ra. Sáu đầu phân loại cùng dùng một lớp ẩn. Chương trình không tải dữ liệu, ghi Neon, gọi AI khác, thuê GPU, ghép mô hình vào HDVIA hoặc đổi phiên bản web.

## Chạy lại

Từ thư mục gốc dự án, chọn thư mục lưu riêng có thư mục cha tồn tại. Dùng một tiến trình mới cho mỗi lần đo để chỉ số bộ nhớ dễ so sánh.

```bash
OPENBLAS_NUM_THREADS=1 python -m hdvia_neural.evolution /tmp/hdvia-lab \
  --epochs 10 --seconds 60 --quota-mib 256 --repeats 3
python -m pytest -q tests/test_hdvia_neural*.py tests/test_iai_pilot.py
```

Kết quả in ra JSON và được ghi tại `/tmp/hdvia-lab/<run_id>/receipt.training.json`. Mỗi lần tạo một thư mục mới, giữ nguyên các lần trước. Để xem cả tệp ZIP ẩn, dùng `ls -la /tmp/hdvia-lab/cpu-*`.

1. Chương trình kiểm tra 78 mẫu học, 13 mẫu xác thực và 26 mẫu kiểm thử khác bộ ví dụ cũ. Mỗi lớp có mặt ở cả ba tập. Mã mẫu, nhóm nguồn và đầu vào đã chuẩn hóa được kiểm tra trùng giữa các tập.
2. Mô hình gốc học 3 vòng. Mô hình kế thừa lấy trọng số tốt nhất của mô hình gốc và học thêm số vòng ở `--epochs` trên cùng tập học. Cả hai được chọn bằng tập xác thực. Bộ kiểm thử chỉ được chấm sau khi đã chọn xong cả hai.
3. Hai mô hình cùng trả lời từng ca. `gained` là số ca chuyển từ sai sang đúng, `lost` là chiều ngược lại. `both_wrong` và `both_correct` là số ca cả hai cùng sai và cùng đúng. Chỉ các lần đo thời gian suy luận được lặp lại, có làm nóng và đổi thứ tự giữa hai mô hình. Mẫu số độ chính xác luôn là 26.
4. Tệp `.hdvia-bundle.zip` chứa hai bản trọng số tốt nhất, hai tệp JSONL học và xác thực, cùng danh mục kích thước và SHA-256. Bộ kiểm thử nằm riêng trong `samples.training.jsonl` cùng các mẫu học và xác thực để đối chiếu. Không dùng tệp đầy đủ đó làm dữ liệu huấn luyện. Gói ZIP cần mã nguồn phiên bản tương ứng và NumPy khi sử dụng. Hàm băm cho phép đối chiếu tính toàn vẹn, không cấp quyền phát hành.

## Kết quả một lần chạy thử

Đo trên CPU x86_64, Python 3.12.16, NumPy 2.3.5 với lệnh ở trên. Mô hình có 34.477 tham số. Thời gian đến lúc tạo biên bản khoảng 0,396 giây, đỉnh bộ nhớ toàn tiến trình 29.749.248 byte, gói ZIP 347.882 byte. Các số đo tốc độ và bộ nhớ sẽ thay đổi theo máy.

| Bài phân loại | Mô hình gốc | Mô hình kế thừa |
| --- | ---: | ---: |
| Chủ đề tôn giáo hoặc ẩm thực | 2/4 | 2/4 |
| Yêu cầu lặp lại hoặc thay đổi | 3/4 | 4/4 |
| Vị trí hoặc tên cũ | 4/4 | 4/4 |
| Thời tiết, tuyến đường hoặc lịch trình | 3/6 | 5/6 |
| Thuyết minh trên xe hoặc tại điểm | 1/4 | 3/4 |
| Cạnh ngang hoặc dọc trên ảnh 8×8 | 4/4 | 4/4 |
| Tổng | 17/26 | 22/26 |

Có 5 ca sửa được, 0 ca chuyển từ đúng sang sai và 4 ca cả hai cùng sai. Đây là phép thử kỹ thuật trên tập nhỏ được công bố trong mã. Không dùng kết quả để suy ra chất lượng HDVIA thực tế, chi phí GPU, mức VRAM cần thiết hoặc làm căn cứ bật mô hình. Muốn đánh giá phiên bản đã tinh chỉnh theo các lỗi này, cần thay tập kiểm thử độc lập và dùng dữ liệu thực đã được duyệt.

## Giới hạn tài nguyên

- `--quota-mib` áp dụng cho tổng dung lượng tệp trong cùng thư mục lưu. Các lần chạy chung thư mục dùng khóa độc quyền. Cần dư tối thiểu 200 MiB trong hạn mức và trên ổ đĩa cho 4 tệp trọng số, 2 bản sao trong ZIP và phần phụ. Đây là mức dự phòng, không phải dung lượng bị chiếm cố định. Chương trình từ chối đường dẫn liên kết, không tự xóa bản cũ và kiểm tra lại dung lượng trước khi hoàn tất. Hạn mức này chỉ điều phối các lần chạy lệnh này trên cùng máy và thư mục riêng.
- `--seconds` là thời hạn mềm dùng chung cho hai lần huấn luyện, đối chiếu và đóng gói. Nếu quá hạn khi kiểm tra, chương trình hủy thư mục tạm và không xuất biên bản thành công. Một thao tác đang chạy có thể hoàn tất sau hạn. Khi tiến trình bị dừng đột ngột, thư mục tạm còn lại vẫn tính vào dung lượng. Lệnh đo thử luôn chạy từ đầu. Với API `train`, tiếp tục từ bản lưu bằng `resume=True` sẽ dùng hạn thời gian mới và kiểm tra cặp bản lưu.
- `training_cases_per_second` tính số lượt mẫu trong các vòng đã chạy, gồm cả thời gian xác thực và ghi bản lưu. `process_peak_rss_bytes` là đỉnh bộ nhớ tiến trình. `latency_by_head` là thời gian phân loại một mẫu trên CPU tính bằng nano giây, gồm chuẩn hóa đầu vào. Các giới hạn cho phép là 1–100 vòng bổ sung, 1–100 lượt đo, 1–3.600 giây và tối đa 16.384 MiB.
