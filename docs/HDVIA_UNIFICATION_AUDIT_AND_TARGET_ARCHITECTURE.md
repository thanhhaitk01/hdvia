# HDVIA — Kiểm toán kiến trúc và chuẩn hợp nhất

Trạng thái: **Đề xuất kiến trúc / phát hiện cần xác minh bằng mã và kiểm thử**  
Phạm vi: nhánh `feature/hdvia-workspace-pc-mobile`, PR #54  
Nguyên tắc: tài liệu này không khẳng định các hạng mục đã được triển khai. Không xóa dữ liệu, module hoặc API trong quá trình chuẩn hóa nếu chưa có đối chiếu tương đương và phương án khôi phục.

## 1. Quyết định kiến trúc đích

HDVIA có một luồng điều phối yêu cầu và một hợp đồng kết quả hiển thị thống nhất. Các engine chuyên môn tiếp tục tồn tại nhưng chỉ sở hữu nhiệm vụ chuyên biệt. Dữ liệu được quản lý theo miền có chủ sở hữu rõ ràng, định danh ổn định, quan hệ tham chiếu, nguồn gốc, phiên bản, thời gian hiệu lực và trạng thái kiểm duyệt.

- Một năng lực nghiệp vụ có một nơi thực thi chuẩn; các màn hình khác gọi lại năng lực đó.
- Một thực thể du lịch có một định danh chuẩn; tên gọi, bí danh và tên hành chính cũ/mới là thuộc tính/quan hệ, không tạo thực thể trùng.
- Module không tự duy trì bản sao dữ liệu nghiệp vụ. Cache chỉ là bản đọc tạm thời, có TTL và quy tắc vô hiệu hóa.
- Dữ liệu thu thập tự động ở trạng thái ứng viên; chỉ dữ liệu đủ nguồn và được duyệt mới được công bố.
- Một kết quả AI phải mang theo trạng thái dữ liệu, nguồn/bằng chứng, thời điểm cập nhật, độ tin cậy và phần chưa xác minh.
- UI chỉ hiển thị kết quả dành cho người dùng; trace và log nội bộ không được lộ ra giao diện thông thường.

## 2. Luồng xử lý chuẩn

1. Tiếp nhận câu hỏi tại Hành Trình AI.
2. Chuẩn hóa ý định, địa danh, thời gian và bối cảnh hành trình.
3. Lập kế hoạch điều phối; chọn đúng engine chuyên môn cần thiết.
4. Truy xuất một lần từ nguồn dữ liệu chuẩn và các nguồn live phù hợp.
5. Liên kết điểm đến, hành chính, tri thức, trải nghiệm HDV, thời tiết/rủi ro, thị trường/dịch vụ, tư liệu và lineage.
6. Kiểm tra mâu thuẫn, độ mới, tính đầy đủ và khả năng sử dụng.
7. Tạo một kết quả thống nhất; các vùng giao diện chỉ là các góc nhìn của cùng kết quả.
8. Ghi nhận khoảng trống tri thức thành candidate; không tự nâng thành dữ liệu verified.

## 3. Phát hiện cụ thể trong mã hiện tại

### 3.1 Hai schema kho dữ liệu cùng tồn tại

- `warehouse.py` quản lý schema legacy gồm `destinations`, `knowledge`, `guide_scripts`, `experiences`, `media`.
- `data_core.py` quản lý 8 miền gồm `administrative`, `destinations`, `knowledge`, `experiences`, `weather_risk`, `journeys`, `market`, `lineage`.
- `app.py:init_db()` ghi cả seed legacy và seed core vào cùng bảng `warehouse_records`. Hai schema dùng bộ trường định danh khác nhau cho một số miền trùng tên, đặc biệt `destinations`, `knowledge` và `experiences`.
- Cơ chế kiểm tra tồn tại hiện dựa trên các trường ID khác nhau theo từng schema. Vì vậy cùng một thực thể logic có thể tồn tại dưới hai dạng bản ghi trong cùng kind; bridge core có thể bỏ qua bản ghi legacy không có ID core.

**Hướng xử lý:** chưa xóa một schema ngay. Trước tiên lập báo cáo đối chiếu theo natural key/alias, phân loại bản ghi trùng/khác/thiếu, sau đó tạo migration có backup, dry-run, thống kê trước-sau và rollback. Chọn một schema canonical; lớp legacy chỉ làm adapter đọc/ghi tương thích trong thời hạn chuyển đổi. Không tự động gộp hai nội dung mâu thuẫn.

### 3.2 Lớp liên kết dữ liệu chưa phải nguồn dữ liệu duy nhất

- `DataCoreBridge` truy xuất các bản ghi core ở trạng thái `PUBLISHED` hoặc `ACTIVE`.
- Bridge được gọi trong luồng phân tích hành trình; cần xác minh các luồng hỏi đáp không lập hành trình, các API, tác vụ học hỏi và màn hình quản trị có đang truy xuất cùng nguồn chuẩn hay không.
- `resolve_destination_ids()` dựa trên tên/slug/aliases của destination; cần bổ sung ánh xạ tên cũ/mới, mã hành chính, tọa độ và xử lý trường hợp trùng tên có disambiguation.

**Hướng xử lý:** tạo một repository/service truy xuất dữ liệu chuẩn; bridge chỉ là adapter tương thích. Mọi luồng cần tri thức phải đi qua cùng API miền, không tự đọc seed hoặc file riêng.

### 3.3 Nhiều engine và orchestrator

- `app.py` khởi tạo Journey Engine, Conversation Engine, HDVIA 2.x Intelligence và Intelligence Orchestrator cùng các engine chuyên môn.
- `_ai_query_analyze()` gọi bộ phân loại ý định/địa điểm và CNS, sau đó gọi Journey hoặc Conversation theo từng nhánh.
- CNS hiện là bước lập kế hoạch; khi lỗi có thể rơi về trạng thái degraded. Cần có test chứng minh degraded mode không tạo câu trả lời sai hoặc âm thầm bỏ qua nguồn bắt buộc.

**Hướng xử lý:** giữ engine chuyên môn nhưng định nghĩa hợp đồng input/output, timeout, lỗi, ownership và thứ tự gọi. Một orchestrator là cổng điều phối duy nhất; không chạy lại cùng một tác vụ nghiên cứu ở nhiều engine nếu đã có kết quả đủ mới.

### 3.4 Nhiều mô hình phân quyền

- `PERMISSIONS` trong `app.py` quyết định quyền qua decorator.
- Bảng `role_permissions` lưu ma trận quyền hiển thị/đánh giá/đăng/duyệt.
- Đây là hai biểu diễn quyền khác nhau; phải xác định rõ quyền thực thi server-side là nguồn chuẩn, quyền UI chỉ là projection, và không để bảng hiển thị cấp quyền vượt quá decorator.

**Hướng xử lý:** lập ma trận endpoint → role → permission → trạng thái xác minh; mọi API ghi dữ liệu/AI tốn chi phí/quản trị phải có xác thực, phân quyền, CSRF hoặc cơ chế service identity phù hợp. Kiểm thử cả quyền được phép và bị từ chối.

### 3.5 Giao diện và luồng tài khoản

- `templates/base.html` nạp nhiều stylesheet theo lớp; cần đo trùng selector, thứ tự cascade và kích thước trước khi gom file.
- `templates/journey.html` có phần trả lời và phần chi tiết hành trình; cần dùng chung dữ liệu đã chuẩn hóa, tránh trình bày lặp cùng một đoạn thông tin.
- `templates/login.html` có liên kết “Quên mật khẩu?” đang trỏ `#`; hiện không có luồng reset tương ứng được xác nhận. Không được để liên kết giả hoạt động; cần triển khai quy trình reset an toàn nếu có email delivery đã cấu hình, nếu không phải hiển thị hướng hỗ trợ rõ ràng.
- Các đường dẫn bị bỏ khỏi hồ sơ phải được đối chiếu với yêu cầu chức năng; không được coi việc xóa liên kết placeholder là hoàn tất hồ sơ chỉnh sửa/quyền truy cập.

## 4. Quy tắc chống trùng chức năng và dữ liệu

- Mỗi capability có owner, API contract, test contract và nơi hiển thị chính.
- Các module còn lại chỉ tiêu thụ capability; không tái cài đặt cùng logic.
- Mỗi entity có canonical ID và natural-key/alias registry.
- Mỗi bản ghi có provenance, status, valid-time, observed-time và version.
- Dedupe phải dựa trên nhiều tín hiệu; không gộp chỉ vì tên giống nhau.
- Quan hệ cũ/mới phải được biểu diễn theo thời gian; không ghi đè lịch sử địa giới.
- Cache không được trở thành kho dữ liệu thứ hai.
- Hình ảnh có entity binding riêng và publication gate; không lấy ảnh theo từ khóa chung để gắn nhầm POI.

## 5. Cổng kiểm thử trước khi hợp nhất

### Kiến trúc và dữ liệu
- Không có canonical ID trùng; không có broken reference.
- Báo cáo duplicate theo natural key, alias, tọa độ và nội dung; mọi gộp có audit.
- Mọi dữ liệu đã công bố có nguồn và trạng thái phù hợp.
- Kiểm tra chuyển đổi legacy → canonical bằng dry-run và rollback.

### Nghiệp vụ
- Hành trình nhiều điểm đến; hỏi đáp độc lập; câu hỏi nối tiếp dựa trên hành trình đã lưu.
- Bản đồ, route, weather, risk, Plan B, thuyết minh, lễ hội, đặc sản và dịch vụ dùng chung entity context.
- Thiếu dữ liệu phải nói rõ thiếu gì; không bịa số liệu hoặc nguồn.

### Bảo mật
- Ma trận kiểm thử USER/GUIDE/PARTNER/ADMIN/SUPER_ADMIN.
- Pending/rejected/suspended không được thừa hưởng quyền nghiệp vụ.
- Endpoint nội bộ/AI acquisition có auth, permission, rate limit và service identity phù hợp.
- Không lộ stack trace, internal trace hoặc dữ liệu cá nhân không cần thiết.

### Trải nghiệm và vận hành
- Browser QA PC/mobile cho đăng nhập, menu, chat, kết quả, bản đồ, thời tiết, hồ sơ và admin.
- Kiểm tra accessibility, console/network errors, tốc độ tải và chi phí mỗi yêu cầu.
- Có health checks, monitoring, rollback và báo cáo QA gắn đúng commit SHA.

## 6. Cuộc thi HDVIA và Vinh danh cộng đồng — yêu cầu bắt buộc

Đây là một khu vực công khai, đặt trong **Cộng đồng HDVIA**, có thể truy cập và xem mà không cần đăng nhập. Không đặt nội dung vinh danh sau màn hình đăng nhập hoặc chỉ dành cho tài khoản HDV.

### Phạm vi hiển thị công khai
- Trang tổng quan **Cuộc thi & Vinh danh** với các mục Cuộc thi tuần, Vinh danh tuần, Vinh danh tháng, Vinh danh quý, Bảng xếp hạng và Hồ sơ thành tích.
- Người xem chưa đăng nhập vẫn xem được thể lệ, chủ đề, thời gian thi, kết quả đã công bố, thứ hạng, danh hiệu, huy hiệu và lịch sử các kỳ.
- Thiết kế responsive cho PC và mobile; có trạng thái đang diễn ra, đã kết thúc và sắp mở.
- Hiển thị công khai chỉ dùng tên hiển thị/avatar được người tham gia cho phép; không lộ email, số điện thoại, giấy phép HDV, thông tin xác minh hoặc dữ liệu riêng tư.

### Nghiệp vụ có xác thực
- Đăng ký thi, làm bài, nộp bài và xem dữ liệu cá nhân cần đăng nhập.
- Tạo đề, duyệt câu hỏi, chấm/điều chỉnh kết quả, xử lý khiếu nại và công bố chính thức cần quyền phù hợp.
- Chống gian lận, giới hạn lượt thi và lưu audit log; không cho phép sửa kết quả đã công bố mà không có lịch sử điều chỉnh.

### Chu kỳ và tiêu chí vinh danh
- Tuần: kết quả cuộc thi và danh hiệu theo kỳ tuần.
- Tháng: tổng hợp thành tích các kỳ tuần trong tháng.
- Quý: tổng hợp thành tích tháng/tuần trong quý.
- Điểm thi và đóng góp tri thức phải là hai nhóm chỉ số riêng; quy tắc tính điểm, điều kiện tham gia, xử lý đồng điểm và thời điểm chốt phải công khai trước kỳ thi.
- Không ưu tiên số lượng đóng góp chưa kiểm duyệt; chỉ tính đóng góp đã được duyệt và có chất lượng.

### Bảo toàn dữ liệu và tiêu chí nghiệm thu
- Kiểm kê code, route, template, bảng dữ liệu, migration và PR cũ liên quan competition/championship/quiz/leaderboard trước khi triển khai; phân biệt tính năng đã có với yêu cầu còn thiếu.
- Bảo toàn lịch sử cuộc thi, bài thi, điểm, thứ hạng và danh hiệu cũ khi hợp nhất; migration phải có dry-run, backup và rollback.
- Kiểm thử người chưa đăng nhập có thể xem; USER/GUIDE/PARTNER không thể gọi API quản trị; người dùng chỉ xem dữ liệu cá nhân được phép.
- Kiểm thử tổng kết tuần → tháng → quý, đồng điểm, khiếu nại, công bố, kỳ không có dữ liệu và timezone Việt Nam.
- Không đánh dấu DONE nếu chưa có commit triển khai, kiểm thử quyền truy cập công khai/riêng tư và bằng chứng QA.

## 7. Quy tắc hợp nhất

Không merge hoặc deploy production khi một trong các điều kiện sau chưa đạt:
- CI không xanh trên đúng head commit.
- Có lỗi nghiêm trọng hoặc kiểm thử quyền chưa đạt.
- Chưa xác minh dữ liệu legacy/canonical và nguy cơ trùng/mất dữ liệu.
- Chưa kiểm tra PC/mobile có đăng nhập.
- Chưa có kế hoạch backup/rollback.

Tài liệu này là bản kiểm toán và kế hoạch chuẩn hóa; các mục chỉ được chuyển sang **DONE** khi có commit triển khai và bằng chứng kiểm thử tương ứng.

## 8. Chiến lược công khai lần đầu — chất lượng trước độ phủ

Mục tiêu là biến lần công khai đầu tiên thành một cột mốc đáng tin cậy trong cộng đồng HDV và ngành du lịch, không phải chỉ mở URL cho mọi người truy cập. Không quảng bá rộng khi các cổng chất lượng chưa đạt.

### Trải nghiệm trước đăng nhập
- Trang giới thiệu HDVIA phải giải thích rõ đây là AI đồng hành nghiệp vụ du lịch Việt Nam, phạm vi hỗ trợ, giới hạn hiện tại và cách gửi phản hồi.
- Cho phép khách xem thử các năng lực an toàn: hỏi đáp tri thức có dẫn nguồn, trang điểm đến, mẫu hành trình, thời tiết/rủi ro khi dữ liệu live khả dụng, cuộc thi & vinh danh công khai.
- Không yêu cầu tài khoản chỉ để đọc nội dung công khai; đăng nhập chỉ bắt buộc cho tính năng cá nhân hóa, lưu hành trình, tham gia thi và thao tác ghi dữ liệu.
- Trước khi gửi câu hỏi tốn chi phí, hiển thị giới hạn sử dụng và thông báo khi hệ thống chuyển sang chế độ dữ liệu dự phòng.

### Công bố có kiểm soát
- Giai đoạn nội bộ: kiểm tra dữ liệu, bảo mật, quyền, phục hồi và chi phí.
- Giai đoạn pilot: nhóm HDV được mời dùng theo tuyến thực tế, có kênh báo lỗi và thu thập phản hồi có đồng thuận.
- Giai đoạn mở công khai: chỉ mở rộng sau khi xử lý lỗi nghiêm trọng của pilot, xác nhận sức tải, giới hạn chi phí và quy trình hỗ trợ.
- Công bố thay đổi theo phiên bản; không tuyên bố “AI chính xác tuyệt đối”, “bao phủ toàn quốc đầy đủ” hoặc năng lực chưa được đo kiểm.

### Điều kiện sẵn sàng công khai
- Tất cả luồng chính hoạt động trên PC/mobile và có trạng thái lỗi dễ hiểu.
- Các câu trả lời nhạy cảm theo thời gian (thời tiết, giờ mở cửa, giá, sự kiện) có timestamp/nguồn và cảnh báo khi không có dữ liệu live.
- Kiểm thử bảo mật, quyền riêng tư, rate limit, chống lạm dụng, backup/restore và rollback.
- Có dashboard theo dõi lỗi, độ trễ, chi phí, tỷ lệ trả lời có nguồn, tỷ lệ dữ liệu thiếu/sai và phản hồi pilot.
- Có trang điều khoản, quyền riêng tư, xóa dữ liệu, liên hệ hỗ trợ và quy trình tiếp nhận yêu cầu.
- Có bộ demo thực tế được kiểm chứng trên một số tuyến mẫu; không dùng kết quả giả hoặc số liệu chưa đo.
- Có kế hoạch xử lý sự cố và người chịu trách nhiệm trong thời gian công khai.

### Chỉ số sau công khai
Theo dõi theo tuần: người dùng hoạt động, tỷ lệ hoàn tất tác vụ, câu trả lời có bằng chứng, lỗi theo luồng, thời gian phản hồi, chi phí mỗi tác vụ, phản hồi HDV và số lỗi dữ liệu được xác nhận/khắc phục. Không tối ưu lượt truy cập bằng cách đánh đổi độ tin cậy.

