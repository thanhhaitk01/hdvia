"""Guide service scenarios. Sources read on 2026-12-22. Confirm each booking locally."""

CARDS = (
    {
        "id": "hotel",
        "title": "Nhận phòng khách sạn theo đoàn",
        "anchors": ("nhận phòng", "rooming list", "danh sách chia phòng", "danh sách xếp phòng",
                    "check-in khách sạn", "làm thủ tục nhận phòng", "phát thẻ phòng",
                    "phòng chưa xong", "phòng chưa sẵn sàng", "phòng chưa dọn xong", "chưa có phòng giao"),
        "question": "Dẫn đoàn nhận phòng khách sạn cần chuẩn bị gì?",
        "explain": (
            "Rooming list là danh sách chia phòng, ghi rõ ai ở cùng ai, loại phòng và ngày đến, ngày đi. "
            "Hai khách ở chung có thể nằm trên hai dòng của danh sách. Đếm số nhóm ở chung và số người "
            "ở riêng sẽ cho biết cần đối chiếu bao nhiêu phòng với lễ tân."
        ),
        "actions": (
            "Trước khi đến, đối chiếu bản danh sách mới nhất với xác nhận đặt phòng, đánh dấu những ai vừa đổi bạn cùng phòng. "
            "Tại sảnh, nhờ lễ tân tách phòng đã sẵn sàng và phòng còn chờ. Phát thẻ theo từng nhóm, "
            "trao đổi riêng với khách nếu có sai tên hoặc sai loại phòng."
        ),
        "script": (
            "Mời quý khách ngồi nghỉ ở sảnh, em sẽ mời từng nhóm lên nhận thẻ. "
            "Nếu quý khách vừa đổi người ở cùng, xin báo riêng cho em trước khi nhận phòng."
        ),
        "check": (
            "Hỏi trưởng ca lễ tân về tình trạng phòng, thời điểm có thể bàn giao và chỗ gửi hành lý cho khách đang chờ."
        ),
        "sources": (
            "https://docs.oracle.com/en/industries/hospitality/opera-cloud/25.5/ocsuh/t_manually_entering_a_block_reservation.htm",
            "https://docs.oracle.com/en/industries/hospitality/opera-cloud/21.4/ocsuh/t_auto_assign_rooms_check_in_multiple_reservations.htm",
        ),
    },
    {
        "id": "vegetarian",
        "title": "Đặt thực đơn cho khách ăn chay",
        "anchors": ("khách ăn chay", "suất chay", "thực đơn chay", "đoàn ăn chay", "ăn thuần chay",
                    "đặt món chay", "bữa ăn chay"),
        "question": "Đặt suất chay ở nhà hàng cho đoàn cần hỏi gì trước?",
        "explain": (
            "Có khách ăn chay vẫn dùng trứng hoặc sữa, còn người ăn thuần chay tránh các thành phần có nguồn gốc động vật. "
            "Với một tô phở nấm, phần cần hỏi kỹ là nước dùng được nấu từ gì và bếp đã nêm những gì."
        ),
        "actions": (
            "Hỏi riêng từng khách về trứng, sữa và những thành phần cần tránh rồi tổng hợp số suất theo từng yêu cầu. "
            "Nhờ bếp xác nhận nước dùng rau củ, gia vị và nước chấm, kể cả nước mắm. "
            "Thống nhất ký hiệu trên từng phần với nhân viên phục vụ để đưa đúng món cho khách."
        ),
        "script": (
            "Quý khách ăn chay vui lòng cho em biết "
            "mình có dùng trứng, sữa hay cần tránh thêm thành phần nào để em trao đổi với bếp."
        ),
        "check": (
            "Trước khi phục vụ, hỏi bếp trưởng hoặc người phụ trách ca xem món có đổi nguyên liệu hay nước chấm không. "
            "Nếu bếp chưa xác nhận, báo khách và cùng chọn món khác có thành phần rõ ràng."
        ),
        "sources": (
            "https://vietnam.travel/things-to-do/vegetarian-guide-vietnam/",
            "https://www.vegansociety.com/go-vegan/definition-veganism",
        ),
    },
    {
        "id": "mice",
        "title": "Điều phối đoàn hội nghị MICE",
        "anchors": ("mice", "đoàn hội nghị", "du lịch hội nghị", "đoàn hội thảo",
                    "lịch hội nghị", "du lịch khen thưởng"),
        "question": "Điều phối đoàn hội nghị kết hợp tham quan thế nào?",
        "explain": (
            "MICE gồm các chuyến đi gắn với hội họp, khen thưởng, hội nghị hoặc triển lãm. "
            "Chẳng hạn, một đoàn họp ở Đà Nẵng có thể chia thành nhiều nhóm dự các phiên khác nhau "
            "rồi cùng đi tham quan. Giờ kết thúc từng phiên quyết định khi nào nhóm đó ra xe được."
        ),
        "actions": (
            "Lập bảng theo từng phiên, ghi phòng họp, giờ kết thúc, người phụ trách và xe đón. "
            "Chọn điểm tập trung dễ nhận ra trong sảnh, chừa thời gian đi từ phòng họp ra xe. "
            "Nếu một phiên kéo dài, báo điều hành để thống nhất nhóm nào đi trước và ai ở lại đón khách."
        ),
        "script": (
            "Mời quý vị kiểm tra tên phiên họp và phòng ghi trên chương trình. "
            "Khi phiên họp kết thúc, xin tập trung tại bảng tên đoàn ở sảnh. "
            "Nếu phiên của quý vị kéo dài, vui lòng báo người phụ trách nhóm."
        ),
        "check": (
            "Chốt lịch mới nhất với ban tổ chức, kiểm tra phòng và biển chỉ dẫn với bộ phận sự kiện, "
            "rồi xác nhận lại vị trí đón với tài xế."
        ),
        "sources": (
            "https://2025.vietnam.travel/da-nang-day-manh-thu-hut-khach-du-lich-mice-va-du-lich-cuoi/",
            "https://vietnam.travel/Vinpearl-Nha-Trang-New-Venues",
        ),
    },
    {
        "id": "wheelchair",
        "title": "Tham quan cùng khách sử dụng xe lăn",
        "anchors": ("xe lăn", "du lịch tiếp cận", "lối đi không bậc", "lối đi cho xe lăn",
                    "lối vào không bậc", "khách hạn chế vận động"),
        "question": "Chọn tuyến tham quan bảo tàng cho khách dùng xe lăn thế nào?",
        "explain": (
            "Cần xem cả đường đi từ chỗ xuống xe đến điểm tham quan rồi quay về. "
            "Một bảo tàng có lối vào không bậc vẫn có thể có phòng trưng bày trên tầng chỉ đi được bằng "
            "thang máy hoặc nhà vệ sinh ở một khu khác."
        ),
        "actions": (
            "Hỏi khách muốn tham quan phần nào và có cần hỗ trợ gì. "
            "Kiểm tra trước lối từ xe vào cửa, mặt đường, bậc cấp, độ rộng cửa, thang máy và nhà vệ sinh phù hợp. "
            "Cùng khách chọn phương án thay thế nếu một đoạn bị gián đoạn, luôn hỏi ý trước khi giúp đẩy xe."
        ),
        "script": (
            "Anh chị muốn ưu tiên xem khu trưng bày nào ạ? "
            "Em sẽ cùng anh chị xem sơ đồ để chọn lối đi thuận tiện. "
            "Anh chị cứ cho em biết nếu muốn em hỗ trợ ở đoạn nào."
        ),
        "check": (
            "Nhờ bộ phận đón khách của điểm tham quan xác nhận lối không bậc, tình trạng thang máy và nhà vệ sinh "
            "trong ngày. Hỏi nhà xe về cách lên xuống xe phù hợp với nhu cầu của khách."
        ),
        "sources": (
            "https://www.visitbritain.org/business-advice/make-your-business-accessible-and-inclusive/providing-accessibility-information",
            "https://www.visitbritain.org/media/2754/download",
            "https://www.visitbritain.com/en/plan-your-trip/accessible-britain/accessible-guide-london",
        ),
    },
    {
        "id": "souvenirs",
        "title": "Chọn quà lưu niệm có trách nhiệm",
        "anchors": ("quà lưu niệm", "mua sắm có trách nhiệm", "mua quà có trách nhiệm", "mua quà ở làng nghề",
                    "mua đồ thủ công", "mua gốm bát tràng"),
        "question": "Gợi ý khách chọn quà lưu niệm thế nào để hỗ trợ người làm nghề?",
        "explain": (
            "Ở làng gốm Bát Tràng, khách có thể thử làm gốm tại xưởng hoặc xem những sản phẩm đã hoàn thiện ở chợ. "
            "Muốn biết món quà có gắn với nghề tại địa phương hay không, hãy tìm hiểu ai làm ra nó và công đoạn nào được làm tại làng."
        ),
        "actions": (
            "Mời người thợ giới thiệu cách tạo dáng hoặc trang trí một sản phẩm. "
            "Giúp khách hỏi rõ nơi sản xuất, giá và cách đóng gói trước khi quyết định. "
            "Hẹn giờ và điểm gặp chung để cả người mua lẫn người chỉ muốn tham quan đều thoải mái."
        ),
        "script": (
            "Quý khách thử chọn một món đồ có họa tiết mình thích rồi hỏi người thợ cách họ tạo ra hoa văn ấy. "
            "Quý khách có thể chỉ xem và trò chuyện, việc mua quà hoàn toàn tùy ý."
        ),
        "check": (
            "Hỏi trực tiếp chủ xưởng về nguồn gốc từng món, thời gian hoàn thiện sản phẩm tự làm và các khoản phí giao nhận nếu có."
        ),
        "sources": (
            "https://vietnam.travel/things-to-do/inspired-ideas-responsible-travellers/",
            "https://vietnam.travel/things-to-do/full-day-trip-bat-trang-pottery-village/",
        ),
    },
    {
        "id": "interpreter",
        "title": "Thuyết minh qua phiên dịch",
        "anchors": ("qua phiên dịch", "có phiên dịch", "với phiên dịch", "người phiên dịch", "dịch nối tiếp",
                    "phiên dịch viên", "thuyết minh đa ngôn ngữ"),
        "question": "Thuyết minh qua phiên dịch cần chia lời dẫn ra sao?",
        "explain": (
            "Khi dịch nối tiếp, người phiên dịch nghe trọn một đoạn rồi mới chuyển lời sang ngôn ngữ của đoàn. "
            "Ví dụ khi giới thiệu Hội An, hãy nói xong ý về vị trí bến sông, dừng cho người phiên dịch chuyển lời "
            "rồi mới kể về việc buôn bán ngày trước."
        ),
        "actions": (
            "Trao đổi trước tên địa danh, mốc lịch sử và thuật ngữ dễ nhầm với phiên dịch viên. "
            "Nhìn về phía khách, nói vài câu ngắn cho trọn một ý rồi dừng. "
            "Sau phần dịch, mời khách đặt câu hỏi trước khi chuyển sang chi tiết mới."
        ),
        "script": (
            "Em sẽ giới thiệu từng ý ngắn và dừng để anh chị nghe phần phiên dịch. "
            "Khi có điều muốn hỏi, anh chị cứ ra hiệu để cả đoàn mình cùng trao đổi."
        ),
        "check": (
            "Xác nhận với trưởng đoàn và phiên dịch viên về ngôn ngữ khách sử dụng, cách gọi tên riêng "
            "và tín hiệu xin dừng khi cần làm rõ một ý."
        ),
        "sources": (
            "https://commission.europa.eu/about/departments-and-executive-agencies/interpretation/conference-interpreting-types-and-terminology_en",
            "https://www.bristol.gov.uk/residents/people-and-communities/translation-and-interpreting/good-practice-about-working-with-interpreters",
        ),
    },
    {
        "id": "rail",
        "title": "Tổ chức đoàn đi tàu hỏa",
        "anchors": ("đoàn đi tàu hỏa", "đi tàu hỏa theo đoàn", "đoàn đi tàu hoả", "du lịch đường sắt",
                    "đi tàu lửa", "vé tàu tập thể", "đưa đoàn ra ga"),
        "question": "Đưa đoàn ra ga đi tàu hỏa cần kiểm tra những gì?",
        "explain": (
            "Với đoàn đi tàu hỏa từ Hà Nội đến Hải Phòng, cần phân biệt tên thành phố với tên ga ghi trên từng vé. "
            "Khách đi cùng một chuyến có thể ngồi ở nhiều toa, nên chia nhóm theo số toa sẽ giúp kiểm đếm thuận tiện hơn."
        ),
        "actions": (
            "Đối chiếu danh sách đoàn với vé theo ngày đi, giờ khởi hành, mác tàu, ga đi và ga đến. "
            "Nhờ từng khách tự kiểm tra thông tin trên vé với giấy tờ của mình. "
            "Hẹn một điểm gặp ở ga, phân công người phụ trách từng toa và điểm danh lại khi mọi người đã vào chỗ."
        ),
        "script": (
            "Mời quý khách xem lại tên ga, số toa và số chỗ trên vé của mình. "
            "Nếu thông tin chưa khớp, xin báo riêng cho em để cùng hỏi nhân viên nhà ga trước khi lên tàu."
        ),
        "check": (
            "Xác nhận với nhà ga hoặc đơn vị vận tải về giờ tàu, cửa lên tàu, giấy tờ cần mang và điều kiện vé tập thể "
            "áp dụng cho đúng chuyến đi."
        ),
        "sources": (
            "https://vietnam.travel/things-to-do/beautiful-train-route-paradise-typical-cuisine-hai-phong/",
            "https://vr.com.vn/tin-tuc--su-kien/nguoi-dan-thuan-loi-khi-mua-ve-tau-tet-giap-thin-2024.html",
            "https://giavere.dsvn.vn/dsvn/quydinh/quydinhvanchuyen",
        ),
    },
)
