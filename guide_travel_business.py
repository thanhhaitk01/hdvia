"""Tour operations examples, with practice references consulted on 2026-12-22."""

CARDS = (
    {
        "id": "complaints",
        "title": "Tiếp nhận và giải quyết phàn nàn",
        "anchors": ("khách phàn nàn", "khách than phiền", "xử lý phàn nàn", "khách không hài lòng",
                    "giải quyết phàn nàn", "khách phản ánh", "tiếp nhận phản ánh"),
        "question": "Khách phàn nàn về dịch vụ giữa chuyến đi thì hướng dẫn viên xử lý thế nào?",
        "explain": (
            "Khi khách phản ánh phòng quá ồn, có người muốn đổi phòng, có người chỉ cần bên cạnh giảm âm lượng. "
            "Nghe khách kể rõ điều đang ảnh hưởng đến họ và mong muốn của họ giúp chọn đúng cách xử lý."
        ),
        "actions": (
            "Mời khách trao đổi riêng, lắng nghe, xin lỗi về sự bất tiện rồi nhắc lại điều mình đã hiểu. "
            "Ghi thời điểm, sự việc và phương án khách mong muốn, liên hệ người có thẩm quyền và hẹn giờ phản hồi. "
            "Đến hẹn, cập nhật cho khách kể cả khi còn chờ và hỏi lại sau khi xử lý xem vấn đề đã được giải quyết chưa."
        ),
        "script": (
            "Em xin lỗi vì sự bất tiện này. "
            "Anh chị cho em biết việc nào cần giải quyết trước để em trao đổi đúng người nhé. "
            "Mình cùng hẹn thời điểm em báo lại, kể cả khi vẫn đang chờ phản hồi."
        ),
        "check": (
            "Xác nhận với trưởng ca của đơn vị cung cấp dịch vụ và điều hành tour về phương án có thể thực hiện "
            "trước khi hứa đổi dịch vụ hoặc hoàn tiền."
        ),
        "sources": (
            "https://business.gov.au/people/customers/handle-customer-complaints",
            "https://business.gov.au/people/customers/communicate-with-customers",
        ),
    },
    {
        "id": "survey",
        "title": "Khảo sát chất lượng sau tour",
        "anchors": ("khảo sát sau tour", "khảo sát chất lượng", "phiếu đánh giá tour", "góp ý sau tour",
                    "lấy ý kiến khách", "phản hồi sau chuyến đi", "khảo sát mức độ hài lòng"),
        "question": "Làm phiếu khảo sát sau tour ra sao để biết nên sửa phần nào?",
        "explain": (
            "Một câu hỏi gộp cả bữa ăn và xe đưa đón sẽ khó lý giải nếu khách thích món ăn nhưng phải đợi xe lâu. "
            "Tách từng dịch vụ thành một câu hỏi giúp điều hành biết khâu nào cần xem lại."
        ),
        "actions": (
            "Giữ phiếu ngắn, dùng lời trung tính và cùng một thang đánh giá từ rất không hài lòng đến rất hài lòng. "
            "Cho khách chọn mức ở giữa hoặc ghi chưa sử dụng, rồi thêm một câu hỏi mở về điều họ muốn thay đổi. "
            "Tổng hợp theo từng dịch vụ, tách câu chưa sử dụng khỏi số lượt đánh giá dịch vụ đó."
        ),
        "script": (
            "Mời anh chị góp ý riêng về xe, bữa ăn và hoạt động tham quan trong chuyến vừa rồi. "
            "Nếu có một điều muốn thay đổi cho chuyến sau, anh chị sẽ chọn điều gì ạ?"
        ),
        "check": (
            "Thống nhất với bộ phận chăm sóc khách hàng về kênh nhận góp ý, thời hạn tổng hợp và người phụ trách "
            "từng việc cần cải thiện."
        ),
        "sources": (
            "https://blog.essex.gov.uk/insight-blog/top-tips-designing-meaningful-surveys",
            "https://analysisfunction.civilservice.gov.uk/policy-store/questionnaire-design-guidance/",
        ),
    },
    {
        "id": "budget",
        "title": "Lập dự toán tour và khoản dự phòng",
        "anchors": ("dự toán tour", "dự trù chi phí tour", "ngân sách tour", "dự phòng chi phí",
                    "chi phí dự phòng", "bảng chi phí tour", "chi phí tổ chức tour"),
        "question": "Lập dự toán tour thế nào khi số người tham gia còn thay đổi?",
        "explain": (
            "Nếu nhà xe báo theo chuyến và nhà hàng báo theo suất, tiền xe có thể giữ nguyên khi bớt khách "
            "còn tiền ăn phụ thuộc số suất được phép điều chỉnh. Dự toán cần tách chi phí chung của đoàn "
            "và chi phí theo khách, đồng thời ghi rõ điều kiện của từng báo giá."
        ),
        "actions": (
            "Liệt kê từng dịch vụ, đơn vị tính, số lượng và khoản nào còn là ước tính. "
            "Thử lại tổng chi phí với hai quy mô đoàn, chú ý ngưỡng phải đổi xe hoặc thêm phòng. "
            "Ghi riêng khoản dự phòng cho tình huống như phải đổi điểm tham quan khi mưa và chỉ rõ ai được duyệt dùng."
        ),
        "script": (
            "Đoàn mình đang rà lại số khách để chốt xe và số suất ăn. "
            "Nếu phương án thay thế có khoản phát sinh, em sẽ báo rõ nội dung để anh chị cân nhắc trước khi quyết định."
        ),
        "check": (
            "Hỏi nhà cung cấp về thời hạn báo giá, dịch vụ đã bao gồm và hạn đổi số lượng. "
            "Xác nhận khoản dự phòng và người phê duyệt với điều hành tour."
        ),
        "sources": (
            "https://www.tourismni.com/business-guidance/sector/activities-attractions/activities-and-attractions-getting-started/pricing-for-profit-for-tourism-businesses/",
            "https://www.kirklees.gov.uk/beta/events/indoor-event-guidance.aspx",
        ),
    },
    {
        "id": "coach",
        "title": "Phối hợp xe đón trả khách theo đoàn",
        "anchors": ("xe đón trả khách", "xe đón đoàn", "điểm đón trả", "điểm xe đón", "đón trả đoàn",
                    "phối hợp với tài xế", "tập trung lên xe"),
        "question": "Hướng dẫn viên phối hợp với tài xế ra sao khi đón đoàn ở điểm đông người?",
        "explain": (
            "Điểm xe dừng cho khách lên xuống có thể cách bãi đỗ chờ của tài xế một quãng đường. "
            "Ở một điểm tham quan có nhiều cổng, chỉ nhắn tên điểm rất dễ khiến khách ra một cổng "
            "còn xe lại đến cổng khác."
        ),
        "actions": (
            "Thống nhất với tài xế tên cổng, phía đường, mốc dễ nhận, giờ đón và một vị trí dự phòng. "
            "Hẹn khách ở nơi chờ an toàn, thông báo số xe rồi gọi xe vào khi đoàn sẵn sàng. "
            "Điểm danh theo từng xe sau khi lên và báo đủ người cho tài xế trước khi khởi hành."
        ),
        "script": (
            "Mời quý khách tập trung bên bảng tên đoàn, mình sẽ cùng đi ra xe khi có thông báo. "
            "Nếu chưa thấy nhóm, xin gọi cho em và cho biết tên cổng nơi quý khách đang đứng."
        ),
        "check": (
            "Nhờ tài xế đối chiếu biển báo và hỏi nhân viên điều tiết tại điểm về nơi được dừng, "
            "khung giờ và loại xe được đón trả trước khi hẹn đoàn."
        ),
        "sources": (
            "https://visityork.org/visitor-information/coach-and-parking-information",
            "https://www.manchester.gov.uk/parking/city-centre-parking/coach-parking",
        ),
    },
    {
        "id": "privacy",
        "title": "Bảo vệ danh sách khách trong tour",
        "anchors": ("bảo mật danh sách", "dữ liệu cá nhân", "bảo vệ thông tin khách", "gửi danh sách khách",
                    "chia sẻ danh sách đoàn", "lộ thông tin khách", "gửi nhầm danh sách"),
        "question": "Gửi danh sách khách cho nhà cung cấp thế nào để hạn chế lộ thông tin?",
        "explain": (
            "Mỗi bên chỉ cần những thông tin phù hợp với phần việc của mình. "
            "Chẳng hạn, khi nhà hàng chỉ cần chuẩn bị bàn ăn, số lượng suất theo từng loại và ký hiệu bàn "
            "có thể đã đủ, không cần cả bảng số điện thoại và giấy tờ của đoàn."
        ),
        "actions": (
            "Tạo bản riêng chỉ gồm các trường cần dùng, kiểm tra đúng người nhận và đúng tệp trước khi gửi qua kênh của đơn vị. "
            "Tránh đưa danh sách đầy đủ lên nhóm chat chung. Nếu gửi nhầm, báo ngay người phụ trách, "
            "hạn chế quyền truy cập nếu có thể và làm theo quy trình xử lý sự cố."
        ),
        "script": (
            "Nếu thông tin đăng ký của anh chị cần sửa, xin trao đổi riêng với em. "
            "Anh chị vui lòng tránh đăng ảnh giấy tờ hoặc danh sách có thông tin của người khác lên nhóm chung."
        ),
        "check": (
            "Xác nhận với điều hành tour về đầu mối được nhận dữ liệu, mục đích sử dụng và cách thu hồi "
            "hoặc xử lý bản sao sau khi xong việc."
        ),
        "sources": (
            "https://www.oaic.gov.au/privacy/privacy-guidance-for-organisations-and-government-agencies/handling-personal-information/protecting-customers-personal-information",
            "https://staff.derbyshire.gov.uk/information-security/data-breaches/data-breaches.aspx",
        ),
    },
)
