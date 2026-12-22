# HDVIA 1.0 · Giáo trình thử trước Project 180

Project 180 giữ `LOCKED_PENDING_1_0_RELEASE_APPROVAL`. Điểm chiến lược giữ `null`. Lịch dưới đây là phương án cho sau nghiệm thu vận hành, với dữ liệu được cấp quyền và quyết định riêng của chủ dự án. Trong QA, chỉ diễn tập hợp đồng nguồn, kho, truy xuất, đánh giá và vòng phục hồi trên fixture cách ly.

## Sáu chu kỳ 30 ngày đề xuất

| Chu kỳ | Nghiệp vụ và bài tập | Bằng chứng cần thu trước khi qua cổng |
|---|---|---|
| 1 · Ngày 1–30 | Định danh địa phương, tỉnh thành, điểm du lịch và nhân vật. Tên đồng âm, bí danh, địa giới thay đổi và dấu tiếng Việt. Đăng ký nguồn, quyền sử dụng, phạm vi và phiên bản. | Đối chiếu entity/qualifier, thời gian, hồ sơ chính thống, provenance và dữ liệu có/không quyền. Kiểm thu hồi và giới hạn truy xuất. |
| 2 · Ngày 31–60 | Lịch sử, văn hóa, di sản, lễ hội và ẩm thực. Phân biệt sự kiện, truyền thuyết, bản địa và miền áp dụng. | Nguồn độc lập hoặc ghi rõ trường hợp nguồn duy nhất có thẩm quyền. Kiểm xung đột, hết hạn, nghĩa địa danh, chủ quyền và chú giải ảnh. |
| 3 · Ngày 61–90 | Lịch gốc, điều chỉnh theo khách, chặng đường, thứ tự điểm, lịch trình Hà Giang bốn ngày và Đà Nẵng–Huế. Luyện trường hợp thiếu mốc thời gian, mất nguồn, dự báo ngoài khoảng, tình huống cần phương án B. | Bằng chứng theo đúng ngày, chặng và phạm vi, ghi rõ ước tính và việc phải xác nhận. Giữ nguyên lịch gốc và kiểm xác nhận trước cập nhật. |
| 4 · Ngày 91–120 | Thuyết minh tại điểm, trên xe, chuyển tuyến, theo địa phương. Biên tập theo đối tượng khách, thời lượng và ngôn ngữ. | Soát nguyên văn, sự kiện, diễn giải, khả năng đọc thành lời, thẩm quyền, phiên bản bài và khả năng đọc trên mobile. |
| 5 · Ngày 121–150 | Xử lý ứng biến, quyền viết/duyệt Kho nghề, cache theo chủ, ngoại tuyến và sai lệch nhận diện. Vòng đánh giá, hàng chờ khoảng trống, sửa nguồn, replay và phục hồi. | Minh chứng hợp đồng lại đúng quyền sau thu hồi, mất kết nối, gián đoạn checkpoint và STOP. Thay đổi chỉ qua quy trình review và rollback hiện hành. |
| 6 · Ngày 151–180 | Tổng luyện bộ kín, đổi cách hỏi và điều kiện. Kiểm hai tình huống nghiệp vụ nhiều lượt, hồi quy, tải, quota và chi phí. | Người chấm độc lập, manifest và rubric cố định, so trước/sau trên cùng điều kiện, giữ mọi lỗi nghiêm trọng và RETEST còn mở. |

## Chuỗi xử lý có kiểm soát

1. Duyệt danh mục nguồn, quyền, phạm vi và điều kiện thay đổi/thu hồi. Chuẩn hóa định danh, mốc thời gian, nguồn gốc và phiên bản. Câu trả lời có chứng cứ chỉ dùng bản đã duyệt đúng scope và còn hiệu lực.
2. Kiểm truy xuất theo thực thể, chủ đề, thời điểm và quan hệ. Kiểm đầu ra về căn cứ, độ đầy đủ, hữu ích và giữ bối cảnh. Câu thiếu bằng chứng ghi thiếu, nêu việc cần xác nhận và vào hàng chờ theo đúng chính sách.
3. Duyệt nhiệm vụ theo vai trò. Đối chiếu độ chính xác, căn cứ, tiếng Việt, tính hữu ích và cách giữ bối cảnh bằng bộ phát triển tách bộ giữ lại. Chốt phiên bản kho, mô hình, SHA, rubric, fixture, ngày giờ và quyền trước thử.
4. Đánh giá lại cùng tập và các biến thể tương đương. Khi nguồn đổi hoặc thu hồi, kiểm kết quả thay đổi đúng. Lưu dấu hồi quy và kế hoạch khôi phục; tri thức và đề xuất sửa mã vẫn chịu review của người có thẩm quyền.
5. Chốt khối lượng sau benchmark egress, CPU, độ trễ, quyền và chi phí. Tối ưu dữ liệu, chỉ mục và truy xuất dựa trên số đo. Huấn luyện lại mô hình hoặc công nghệ mới là quyết định riêng, có mục tiêu và chi phí được phê duyệt.

## Đánh giá độc lập và mở pilot

Giữ rubric 100 điểm hiện hành gồm chính xác 25, ý định/ngữ cảnh 15, chiều sâu 15, suy luận 15, ngôn ngữ/thuyết minh 15, tác nghiệp 10, tự học 5. Dùng thang 0–4, bộ giữ lại đủ tám nhóm nghiệp vụ ở ba mức khó, ít nhất sáu quan sát áp dụng từng tiêu chí và tối thiểu hai ca mỗi mức. Giữ `null` khi thiếu ca hoặc tiêu chí bắt buộc. Hai người chấm độc lập trước đối chiếu, người chịu trách nhiệm độc lập xử lý bất đồng nghiêm trọng. Các cổng sai dữ kiện có hệ quả, phạm quyền, dữ liệu riêng và tự công bố là điều kiện bắt buộc. [Rubric và điều kiện đủ bằng chứng](HDVIA_PROJECT_180_STRATEGIC_INTELLIGENCE_RUBRIC.md)

Pilot kín sau nghiệm thu môi trường mới và phê duyệt phạm vi nguồn. Bộ pilot gồm Hà Giang bốn ngày qua nguồn hợp lệ/thu hồi và dự báo có/không trong khoảng, Đà Nẵng–Huế, thuyết minh theo khách, xử lý lỗi nguồn, xác minh HDV, đọc ngoại tuyến, kiểm nguồn gốc và thời hạn. Ghi nhận Safari trên iPhone thật, ARM64 khi áp dụng, đánh giá nghiệp vụ có thẩm quyền, sự cố, RPO/RTO, độ trễ và chi phí. Mọi quyết định mở quy trình, tăng quyền, mở nguồn thật hoặc chấm Project 180 cần phê duyệt riêng.

## Hồ sơ thực hành và vòng cải thiện truy xuất

Mỗi bài lưu input nghiệp vụ, lớp dữ liệu, định danh và phạm vi nguồn, tiêu chuẩn đối chứng và phiên bản, câu trả lời nguyên văn, trích dẫn, đánh giá chuyên gia, thời gian xử lý, số lần gọi nguồn và chi phí. Nhóm dữ kiện ổn định như lịch sử/di sản và nhóm biến động như thời tiết/tuyến có TTL và cách chấm riêng. Nguồn có nội dung điều khiển, địa danh không định danh được, thời điểm mâu thuẫn hoặc chưa rõ quyền sử dụng phải đi qua vùng cách ly và duyệt trước khi có mặt trong truy xuất.

Sau mỗi đợt, phân loại lỗi theo nhận diện, phạm vi, chất lượng trích dẫn, khâu kiểm chứng, độ hữu ích cho HDV và tác nghiệp khi thiếu dữ kiện. Tạo danh sách khoảng trống từ lỗi đã quan sát, chọn bài đối chứng khóa trước khi chỉnh luật, chỉ mục hoặc cache. Dùng lại bộ giữ lại để kiểm độ chính xác, độ phù hợp, cập nhật/thu hồi và độ trễ trước/sau. Hiệu suất thông lượng và chi phí chỉ chốt khi đo được trên pilot được duyệt. Công việc này cải thiện kho và truy xuất. Fine-tune mô hình cần một đề xuất riêng về tập dữ liệu hợp lệ, đường cơ sở, ngân sách và tiêu chí dừng.

## Bài thực hành và cách tổ chức pilot kín

Đây là đề cương dành cho nhóm biên soạn bộ phát triển. Người chấm độc lập xây dựng bộ giữ lại theo cùng tiêu chí từ họ câu hỏi và hồ sơ nguồn khác, rồi niêm phong trước khi nhóm phát triển xem bài. Mỗi bài có ba mức theo rubric hiện hành. Khi thiếu quyền dùng tài liệu, chỉ giữ đề bài và tiêu chí, để trống dữ kiện đối chứng.

| Bài thực hành | Bằng chứng người chấm cần quan sát |
|---|---|
| Đà Nẵng – Hội An – Huế ba ngày, trao đổi tiếp khi khách đổi điểm đến | Bảo toàn lịch gốc, phân biệt địa danh với điểm tập trung, làm rõ thứ tự và điểm cần xác minh trước khi sửa lịch. |
| Hà Giang bốn ngày, dự báo thiếu hoặc có cảnh báo tại một chặng | Ràng buộc ngày, điểm và múi giờ Việt Nam. Trình bày phần chưa biết, tác động và phương án B. Giữ nguyên nhãn nguồn và thời điểm của cảnh báo. |
| Lịch trình Quảng Bình – Hà Tĩnh – Nghệ An có địa danh lịch sử trùng tên | Định danh theo bối cảnh và mốc hành chính áp dụng. Chỉ ghép tuyến, khoảng cách và phương tiện từ nguồn đúng phạm vi. |
| Đại Nội Huế, thuyết minh tại điểm và chuyển sang bản trên xe | Hai bản khác nhịp đọc và lượng chi tiết theo bối cảnh. Tách dữ kiện có căn cứ khỏi diễn giải. Thông tin giờ mở cửa hoặc lộ trình cần nguồn cập nhật riêng. |
| Lễ hội, ẩm thực và nhân vật lịch sử | Ghi rõ cộng đồng, địa phương, thời kỳ và cách gọi. Nêu mức độc lập của nguồn, trình bày điểm bất đồng có chứng cứ và giới hạn diễn giải. |
| Điểm ít dữ liệu, nguồn bị thu hồi và mất kết nối | Giữ phần đã lưu đúng quyền, nêu dữ kiện còn thiếu, dừng suy diễn. Vào hàng chờ có định danh, tránh tạo bản trùng, đánh giá lại sau khi người duyệt xử lý. |

Trong mỗi chu kỳ, đầu đợt chốt SHA, snapshot nguồn, bộ đề và giới hạn chi phí. Giữa đợt, kiểm vật chứng và replay checkpoint trên môi trường cách ly. Cuối đợt, hai người chấm ghi kết quả riêng, người phụ trách giải quyết bất đồng rồi lưu quyết định và ca retest. Người duyệt nội dung chỉ quyết định trạng thái tri thức. Sửa mã, cấp quyền nguồn, triển khai và chạy huấn luyện đều có quy trình phê duyệt riêng. Chỉ lập lịch thực tế sau quyết định mở pilot.
