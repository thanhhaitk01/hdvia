# HDVIA MASTER ROADMAP & VERSION MASTER PLAN — 2026–2030

Ngày lập: 06/12/2026. Phiên bản tài liệu: 1.0.
Trạng thái: Lộ trình được thống nhất để theo dõi; các chỉ tiêu dưới đây là mục tiêu nghiệm thu, KHÔNG phải kết quả đã đạt. Số phiên bản dự kiến không thay đổi phiên bản phần mềm hiện hành.
Phạm vi: phát triển trí tuệ, sản phẩm, thương mại và đưa HDVIA ra thị trường.

## 1. Tầm nhìn và nguyên tắc

HDVIA — Trợ lý trí tuệ nhân tạo chuyên ngành hướng dẫn du lịch Việt Nam. Hiểu tour. Hiểu điểm đến. Hiểu nghề HDV.
Tiến hóa: Biết → Hiểu → Liên kết → Suy luận → Vận dụng → Tích lũy → Tiến hóa.
Bảy năng lực: nhận thức; không gian; thời gian; tri thức; nghiệp vụ; ngôn ngữ/thuyết minh; tự học và tiến hóa.
Ba trụ cột song song: trí tuệ/sản phẩm; thương mại; cộng đồng/thị trường.
Năm tài sản khác biệt hướng tới: bản đồ tri thức Việt Nam, bản đồ hành trình tri thức, kho kinh nghiệm HDV, bộ máy xử lý tình huống, trí nhớ tiến hóa có nguồn gốc. Đây là định hướng khác biệt, không phải tuyên bố độc quyền hoặc duy nhất trên thị trường.
Một điều phối trung tâm, một kho tri thức chuẩn, một sổ công việc; giữ chức năng đã nghiệm thu, không đại tu tùy tiện. Tự học ở cấp tri thức không đồng nghĩa tự huấn luyện lại mô hình hoặc tự sửa mã nguồn. Không tự nâng ứng viên thành VERIFIED/PUBLISHED. Bảo vệ dữ liệu cá nhân và quyền sử dụng tư liệu; nguồn có thể truy xuất trong chế độ phù hợp, không lộ log nội bộ.
Chi phí thấp, hạn chế commit/deploy thừa, không tự mở dịch vụ tính phí. Thương mại không làm sai lệch tri thức, đánh giá và gợi ý.
Chính sách đã thống nhất: miễn phí người dùng hai năm đầu tính từ thời điểm phát hành thương mại được ghi nhận; ưu tiên doanh thu hợp tác đối tác; sau đó mới xem xét gói nâng cao, không mặc định tự thu phí.

## 2. Quan hệ với sổ công việc đang thực hiện

Tài liệu này không thay thế 14 mốc và 5 đợt hiện hành. [Sổ công việc hiện hành](HDVIA_REMAINING_WORK_REGISTER_2026-12-05.md) là nguồn trạng thái kỹ thuật chi tiết; [kiến trúc hợp nhất](HDVIA_UNIFICATION_AUDIT_AND_TARGET_ARCHITECTURE.md) là tài liệu yêu cầu kỹ thuật.
Tại thời điểm lập: PR #55 còn mở, Draft, chưa merge. Mốc 00 đang thực hiện; mọi mốc tiếp theo chưa nghiệm thu. Không đánh dấu đã hoàn thành dựa trên tài liệu hoặc build Preview. Chỉ khóa baseline sau khi có bằng chứng nghiệm thu đúng SHA.
Ưu tiên hiện tại: giải quyết xung đột và bảo toàn dữ liệu → kiểm thử trước merge → hợp nhất main → xác minh production PC/mobile → sửa lỗi theo nguyên nhân gốc → đánh giá lại 25 năng lực → nghiệm thu Foundation. Không kéo yêu cầu của các phiên bản xa vào đợt hợp nhất.

## 3. Mốc phiên bản và thời gian dự kiến

| Mốc | Phiên bản | Tên | Khung năm dự kiến | Trạng thái |
|---|---|---|---|---|
| 00 | 3.0.0 | Foundation | 2026 | Đang thực hiện |
| 01 | 3.1.0 | Commercial Beta | 2026–2027 | Chưa nghiệm thu |
| 02 | 3.2.0 | Community | 2027 | Chưa nghiệm thu |
| 03 | 4.0.0 | Knowledge | 2027 | Chưa nghiệm thu |
| 04 | 4.1.0 | Thinking | 2027–2028 | Chưa nghiệm thu |
| 05 | 5.0.0 | Professional | 2028 | Chưa nghiệm thu |
| 06 | 5.1.0 | Partner Network | 2028 | Chưa nghiệm thu |
| 07 | 6.0.0 | Evolution | 2028–2029 | Chưa nghiệm thu |
| 08 | 7.0.0 | National | 2029 | Chưa nghiệm thu |
| 09 | 8.0.0 | Tourism Intelligence Platform | 2030 | Chưa nghiệm thu |

Thời gian là khung chiến lược, không phải cam kết. Có thể nghiên cứu song song khi không ảnh hưởng ổn định và nguồn lực; không tuyên bố đạt một mốc trước khi qua cổng nghiệm thu tương ứng.

## 4. Danh mục việc và cổng nghiệm thu theo phiên bản

### M00 — 3.0 Foundation
- [ ] M00.01 Hợp nhất các nhánh, đối chiếu dữ liệu, sao lưu và bảo toàn toàn bộ chức năng; chỉ dọn nhánh sau khi xác minh không mất thay đổi.
- [ ] M00.02 Một hệ điều phối, Hành Trình AI là điểm vào chính; tám miền dữ liệu liên kết; chuẩn định danh, nguồn gốc, chống trùng, migration dry-run/rollback.
- [ ] M00.03 Nhận diện ý định/địa danh, hội thoại, hành trình nhiều ngày/điểm, bản đồ, tuyến, thời tiết 7 ngày, rủi ro, Plan B, thuyết minh cơ bản.
- [ ] M00.04 UI PC/mobile, logo/nền đã chốt; tài khoản, OAuth, xác minh HDV/đối tác, phân quyền, Kho kinh nghiệm.
- [ ] M00.05 Tự nghiên cứu, tự QA, ghi nhớ có kiểm chứng; cuộc thi/vinh danh đủ điều kiện vận hành theo sổ cũ, 200 câu VERIFIED trước mỗi kỳ.
- [ ] M00.06 Kiểm thử 14 mốc hiện hành, CI, DB, bảo mật, quyền riêng tư, tốc độ, sao lưu/khôi phục, giám sát, giới hạn chi phí.
- [ ] M00.07 Kiểm kê lại kho dữ liệu và 25 năng lực, lưu baseline trên đúng SHA, kiểm thử production; đối chiếu phạm vi dữ liệu và ghi rõ giới hạn.
**Cổng đạt:** 14 mốc hiện hành nghiệm thu; 100% kiểm thử bắt buộc đạt; 0 lỗi nghiêm trọng chưa xử lý, 0 mất dữ liệu/chức năng được phát hiện trong đối chiếu; hợp nhất main, production và phục hồi đã kiểm chứng; đánh giá 25 năng lực hoàn thành. Không tự hạ cổng để kịp ngày công bố.

### M01 — 3.1 Commercial Beta
- [ ] M01.01 Hỏi đáp địa danh, chuẩn bị tour, viết thuyết minh cơ bản, phân tích lịch trình/rủi ro thực sự hữu ích.
- [ ] M01.02 Tài khoản dễ dùng, bộ giới thiệu, hướng dẫn, hành trình mẫu đã kiểm chứng.
- [ ] M01.03 Điều khoản/quyền riêng tư, kênh báo lỗi, hỗ trợ người dùng, đo tác vụ/chi phí.
- [ ] M01.04 Mời 30–50 HDV trải nghiệm miễn phí, ưu tiên Đà Nẵng – Hội An – Huế, xử lý lỗi pilot.
**Cổng mở pilot:** M00 đạt, demo thực tế và tài liệu hỗ trợ sẵn sàng, không có lỗi nghiêm trọng. **Cổng công nhận M01 sau pilot:** ≥30 HDV thực sự dùng; ≥80% đánh giá hữu ích; ≥90% tác vụ cốt lõi hoàn tất; ≥95% nhận diện đúng hành trình mẫu; 0 lỗi nghiêm trọng mở. Không cần đợi M01 nghiệm thu mới mời nhóm pilot; không công bố rộng trước khi có bằng chứng.

### M02 — 3.2 Community
- [ ] M02.01 Cộng đồng HDV, Kho kinh nghiệm, đóng góp/kiểm duyệt tri thức, phản hồi thực tế có đồng thuận.
- [ ] M02.02 Cuộc thi, vinh danh tuần/tháng/quý; bảo mật, chống gian lận, quyền công khai, chỉ tổ chức khi đủ 200 câu VERIFIED và quy chế.
- [ ] M02.03 Nội dung hướng dẫn, SEO tự nhiên, mạng xã hội, theo dõi hoạt động và giữ chân người dùng.
**Cổng đạt:** ≥100 HDV cộng đồng, ≥50 HDV hoạt động/tuần, ≥20 HDV đóng góp phản hồi/tri thức; tỷ lệ quay lại ngày 30 ≥40%, theo dõi ít nhất 30 ngày; 200 câu duyệt/kỳ và kiểm thử cuộc thi đạt.

### M03 — 4.0 Knowledge
- [ ] M03.01 Danh mục hành chính hiện hành (mốc tham chiếu 34 tỉnh/thành, 3.321 xã/phường/đặc khu), mã, tên, hiệu lực, tên cũ/mới và quan hệ sáp nhập; cập nhật theo nguồn chính thức.
- [ ] M03.02 Danh mục điểm du lịch phân loại, định danh ổn định, loại trùng theo bằng chứng; tọa độ, ảnh đúng thực thể, quyền sử dụng.
- [ ] M03.03 Kho lịch sử, địa lý, văn hóa, kinh tế, ẩm thực, lễ hội, tín ngưỡng, danh nhân, sự kiện, di tích, làng nghề, chuyện địa phương.
- [ ] M03.04 Bản đồ tri thức và bản đồ hành trình tri thức; liên kết không gian, thời gian, điểm đến và tuyến.
**Cổng đạt:** 100% danh mục hành chính hiện hành theo nguồn chính thức; mục tiêu 17.000 điểm được định danh/xác minh, báo riêng ứng viên/đã xác minh/đã có nội dung sâu; ≥98% định danh và ảnh đúng trên mẫu độc lập; 100% tri thức công bố có bằng chứng; 0 liên kết hỏng. Không coi số tên thu thập là độ phủ kiến thức.

### M04 — 4.1 Thinking
- [ ] M04.01 Hiểu ý định, ngữ cảnh, câu hỏi nhiều lớp, địa danh trùng tên và thực thể mơ hồ.
- [ ] M04.02 So sánh, phân tích nguyên nhân–kết quả, liên kết đa miền và suy luận có bằng chứng.
- [ ] M04.03 Nhận ra thiếu dữ liệu/mâu thuẫn, kiểm tra câu trả lời; không suy đoán sai.
- [ ] M04.04 Đánh giá kết hợp quy tắc nghiệp vụ, đồ thị tri thức, mô hình ngôn ngữ phù hợp ngân sách; tập kiểm thử độc lập.
**Cổng đạt:** ≥98% đúng ý định, ≥98% đúng thực thể, ≥95% giữ ngữ cảnh, ≥98% kiến thức đã kiểm chứng, ≥90% suy luận phức tạp, ≥95% nhận ra thiếu dữ liệu. Đánh giá trên bộ mẫu giữ riêng, có người chuyên môn chấm.

### M05 — 5.0 Professional
- [ ] M05.01 Thuyết minh trên xe theo tuyến/địa phương đi qua, tại điểm, theo thời lượng, nhóm khách và phong cách.
- [ ] M05.02 Kho chuyện kể phân biệt lịch sử, truyền thuyết, giai thoại; tương tác/hoạt náo phù hợp.
- [ ] M05.03 Chuẩn bị tour, điều phối, tình huống nghề, phương án B và hỗ trợ quyết định an toàn; HDV con người chịu trách nhiệm cuối cùng.
- [ ] M05.04 Khả năng đa ngôn ngữ/giọng nói cơ bản được kiểm chứng; nâng cao tại 5.2.
**Cổng đạt:** ≥100 hành trình thực tế, ≥500 tình huống, ≥200 bài thuyết minh được chấm; ≥95% bài thuyết minh được HDV chấp nhận; ≥95% xử lý tình huống thông thường phù hợp; 0 bỏ sót cảnh báo nghiêm trọng trên tập kiểm thử.

### M06 — 5.1 Partner Network
- [ ] M06.01 Hồ sơ, xác minh, quyền truy cập đúng vai trò; kết nối lữ hành, vận chuyển, khách sạn, nhà hàng, Shopping.
- [ ] M06.02 Tìm đối tác phù hợp hành trình, đánh giá minh bạch, tiếp nhận tranh chấp; không bán thứ hạng AI trá hình.
- [ ] M06.03 Chính sách hợp tác, thử nghiệm doanh thu đối tác, đo giá trị và chi phí; giữ miễn phí người dùng hai năm đầu.
**Cổng đạt:** ≥10 đối tác xác minh mỗi nhóm, tổng ≥50; có hợp tác/giao dịch thực tế và mô hình doanh thu thử nghiệm minh bạch; quyền và trung lập đã kiểm tra. Ưu tiên miền Trung trước khi mở rộng.

### M07 — 6.0 Evolution
- [ ] M07.01 Trí nhớ dài hạn, phát hiện lỗ hổng/lỗi thời/mâu thuẫn, tự đặt câu hỏi và nghiên cứu.
- [ ] M07.02 Đối chiếu nguồn, kiểm duyệt, lưu bằng chứng, phiên bản, lịch sử sửa sai; tiếp thu kinh nghiệm HDV có đồng thuận.
- [ ] M07.03 Kiểm thử vận dụng tri thức đã học, đánh giá tiến bộ so với baseline; chống trùng, không tự công bố dữ liệu chưa xác minh, giới hạn chi phí.
**Cổng đạt:** ≥30 ngày chu kỳ tự học ổn định; 100% tri thức mới công bố có bằng chứng; có số liệu lỗ hổng và lịch sử xử lý mâu thuẫn; test ghi nhớ/vận dụng/sửa sai đạt; cải thiện đo được trên tập độc lập và không hồi quy nghiêm trọng; chi phí trong ngân sách.

### M08 — 7.0 National
- [ ] M08.01 Mở rộng độ phủ tri thức và cộng đồng HDV, mạng lưới đóng góp địa phương toàn quốc.
- [ ] M08.02 Web/Mobile ổn định, kiểm thử chịu tải, giám sát, hỗ trợ, SEO và thương hiệu.
- [ ] M08.03 Mạng đối tác đa tỉnh, tài chính bền vững; đánh giá gói nâng cao chỉ sau thời hạn miễn phí.
**Cổng đạt:** ≥10.000 tài khoản đăng ký, ≥5.000 MAU, ≥1.000 HDV xác minh, ≥500 đối tác xác minh; độ sẵn sàng ≥99,9% trong kỳ đo 30 ngày; doanh thu thực tế đủ bù chi phí vận hành, đo ít nhất ba tháng liên tiếp (quy ước đo đề xuất).

### M09 — 8.0 Tourism Intelligence Platform
- [ ] M09.01 Nền tảng trí tuệ du lịch đa miền, liên kết HDV, du khách, đối tác và doanh nghiệp.
- [ ] M09.02 Web, ứng dụng Mobile, API cho doanh nghiệp; phân tích xu hướng và chất lượng dịch vụ, dữ liệu hợp pháp, bảo mật.
- [ ] M09.03 Nghiên cứu/phát triển dài hạn, kiểm toán độc lập, hiệu quả kinh doanh và khả năng vận hành bền vững.
**Cổng đạt:** ≥100.000 người đăng ký, ≥30.000 MAU, ≥10.000 HDV xác minh, ≥5.000 đối tác xác minh; Web/Mobile/API được nghiệm thu; trí tuệ chuyên ngành được đánh giá độc lập; tài chính bền vững có số liệu thực tế.

## 5. Mốc phát hành trung gian (17 mốc dự kiến)

| Phiên bản | Trọng tâm |
|---|---|
| 3.0.0 | Foundation |
| 3.0.1 | Sửa lỗi sau nghiệm thu |
| 3.1.0 | Commercial Beta |
| 3.2.0 | Community |
| 4.0.0 | Knowledge |
| 4.0.1 | Chuẩn hóa dữ liệu/liên kết |
| 4.1.0 | Thinking |
| 4.2.0 | Suy luận đa miền |
| 4.3.0 | Kiểm chứng và hiểu ngữ cảnh nâng cao |
| 5.0.0 | Professional |
| 5.1.0 | Partner Network |
| 5.2.0 | Giọng nói và đa ngôn ngữ nâng cao |
| 6.0.0 | Evolution |
| 6.1.0 | Tích lũy kinh nghiệm nghề |
| 6.2.0 | Tự đánh giá và cải thiện tri thức |
| 7.0.0 | National |
| 8.0.0 | Tourism Intelligence Platform |

Bản vá phải có test lỗi gốc và regression liên quan; bản nâng cấp năng lực phải có kết quả so sánh baseline. Không đổi số phiên bản đang chạy chỉ vì tài liệu được lưu.

## 6. Lộ trình thương mại và thị trường

| Năm dự kiến | Sản phẩm/trí tuệ | Thị trường/thương mại |
|---|---|---|
| 2026 | Foundation, chuẩn bị Commercial Beta | Pilot 30–50 HDV sau khi đạt cổng vào |
| 2027 | Community, Knowledge, Thinking | 100 HDV, phản hồi, SEO tự nhiên, thử kết nối đối tác |
| 2028 | Professional, Partner Network, Evolution | Mạng 50 đối tác đầu tiên, doanh thu đối tác thử nghiệm |
| 2029 | Evolution, National | Mở rộng toàn quốc, đánh giá bền vững |
| 2030 | Tourism Intelligence Platform | Hệ sinh thái, API doanh nghiệp, nguồn thu bền vững |

Mở rộng cộng đồng chỉ khi kết quả pilot và chất lượng đủ; thương mại không đồng nghĩa thu phí người dùng. Chưa cam kết ngân sách, ngày ra mắt, doanh thu cụ thể hay vị thế thị trường nếu chưa có bằng chứng. Kỳ thi và mọi công bố phụ thuộc cổng chất lượng riêng.

## 7. Sáu cổng nghiệm thu áp dụng cho mọi phiên bản

1. Chức năng: đủ phạm vi, có kiểm thử thực tế, bảo toàn năng lực trước.
2. Trí tuệ: đánh giá độc lập, kết quả so với baseline, không chỉ đếm dữ liệu.
3. Dữ liệu: provenance, độ mới, quyền sử dụng, chống trùng, không mất dữ liệu; backup/migration/rollback nếu liên quan.
4. Kỹ thuật: CI đúng SHA, PC/mobile, phân quyền, bảo mật, vận hành ổn định, không lỗi nghiêm trọng.
5. Thị trường: chỉ tiêu người dùng/đối tác của mốc; ghi N/A kèm lý do nếu mốc không có yêu cầu thị trường mới.
6. Vận hành: ngân sách, tải, giám sát, khả năng phục hồi, quy trình hỗ trợ.

Cách đo: tỷ lệ = số trường hợp đạt / tổng trường hợp hợp lệ, ghi mẫu số và kỳ đo; tập test tách khỏi dữ liệu dùng phát triển. MAU là người dùng duy nhất có hoạt động sử dụng thực trong 30 ngày, không chỉ đăng ký; đối tác/HDV xác minh không đếm trùng; tỷ lệ quay lại D30 theo nhóm người dùng đủ 30 ngày. Mức hữu ích/thuyết minh đo từ đánh giá thực, báo số người/bài và rubric. Chỉ tiêu về chi phí cần ngân sách được phê duyệt; độ sẵn sàng đo bằng giám sát thực, không tính READY của Vercel là uptime.
Các quy ước đo bổ sung là đề xuất quản trị; phải thống nhất trước khi dùng để nghiệm thu, không sửa sau khi thấy kết quả.

## 8. Sổ theo dõi và quy tắc khóa

Trạng thái công việc: CHƯA TRIỂN KHAI → ĐANG TRIỂN KHAI → ĐÃ TRIỂN KHAI → ĐANG KIỂM THỬ → ĐÃ NGHIỆM THU → ĐÃ KHÓA. Nếu thiếu phụ thuộc/bằng chứng ghi BLOCKED/NOT VERIFIED. Checkbox chỉ đánh dấu khi có bằng chứng.
Mỗi mục Mxx.yy ghi: yêu cầu, người/nhóm phụ trách, phụ thuộc, trạng thái, SHA/PR, môi trường, test và mẫu số/kết quả, số liệu thị trường (nếu có), bằng chứng, lỗi/tồn tại, chi phí, quyết định nghiệm thu, ngày xác nhận, bước tiếp theo.
Mỗi bản phát hành lưu bảng sáu cổng với PASS/FAIL/NOT VERIFIED/N/A có lý do, ngày đo, liên kết bằng chứng, SHA/tag, kết quả kiểm thử hồi quy, kế hoạch rollback và quyết định phát hành. Không đánh dấu hoàn thành nếu thiếu cổng bắt buộc; không chạy lại việc đã khóa trừ khi có thay đổi liên quan, hồi quy hoặc bằng chứng mới.
Tại thời điểm lưu: M00 đang triển khai, M01–M09 chưa nghiệm thu; chưa gán phần trăm kỹ thuật giả. Lần đánh giá tiếp theo dựa trên bản sau hợp nhất và kết quả kiểm thử thực tế.
