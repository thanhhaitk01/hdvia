"""Local culture for guides. Editorial examples checked 2026-12-22.

Actions are suggestions. Site-specific permissions, services and availability
must be checked directly with the host.
"""

CARDS = (
    {
        "id": "localfood",
        "title": "Kể chuyện ẩm thực qua tô mì Quảng",
        "anchors": ("ẩm thực vùng miền", "văn hóa ẩm thực", "du lịch ẩm thực", "mì Quảng", "mỳ Quảng"),
        "question": "Giới thiệu mì Quảng cho đoàn lần đầu ăn món này thế nào?",
        "explain": (
            "Người làm mì Quảng tráng bột gạo thành lá, để nguội rồi xắt thành sợi. "
            "Phần nước nhưn đậm vị thường chỉ được chan vừa đủ để khi trộn, vị của nhưn quyện vào sợi mì và rau. "
            "Bánh tráng mè nướng góp thêm độ giòn."
        ),
        "actions": (
            "Hỏi khách trước về món cần kiêng và chuyển thông tin cho bếp. "
            "Nhờ người nấu giới thiệu phần nhưn của quán, sau đó mời khách quan sát lượng nước trước khi trộn mì."
        ),
        "script": (
            "Quý khách thử nhìn xem nước nhưn trong tô cao đến đâu nhé. "
            "Khi mình đảo nhẹ, phần nước đậm vị dưới đáy sẽ bám lên những sợi mì gạo. "
            "Nếu có bánh tráng mè, mời quý khách bẻ một miếng nhỏ để cảm nhận vị giòn xen với sợi mì mềm."
        ),
        "check": (
            "Hỏi trực tiếp bếp về thành phần từng suất, kể cả dầu phụng có thể dùng khi xắt mì. "
            "Nếu bếp chưa xác nhận, đừng cam kết với khách rằng món ăn không có đậu phộng."
        ),
        "sources": (
            "https://dsvh.gov.vn/my-quang-22259",
            "https://danang.nssc.gov.vn/mi-quang/",
        ),
    },
    {
        "id": "craft",
        "title": "Thăm làng nghề gốm Bát Tràng",
        "anchors": ("du lịch làng nghề", "thăm làng nghề", "tham quan làng nghề", "làng gốm Bát Tràng",
                    "gốm Bát Tràng", "làng nghề Bát Tràng", "vuốt gốm"),
        "question": "Dẫn đoàn thăm làng nghề gốm Bát Tràng cần chuẩn bị gì?",
        "explain": (
            "Ở Bát Tràng, một cách tạo dáng đồ gốm là chuốt đất trên bàn xoay. "
            "Chiếc bát vừa rời bàn xoay vẫn là đồ mộc. "
            "Người thợ còn phải hong cho đất se lại, sửa dáng rồi mới trang trí, tráng men và nung tùy loại sản phẩm."
        ),
        "actions": (
            "Đề nghị chủ xưởng cho khách xem một món đồ mộc cạnh một món đã nung. "
            "Chia đoàn theo số bàn xoay có người hướng dẫn, để nhóm chờ quan sát mẫu và giữ lối làm việc cho thợ."
        ),
        "script": (
            "Mời quý khách nhìn đôi tay người thợ khi chiếc bát dần mở miệng trên bàn xoay. "
            "Đến lúc chiếc bát đã tròn, theo quý khách còn công đoạn nào trước khi mình dùng được nó trong bữa cơm?"
        ),
        "check": (
            "Hỏi chủ xưởng trước về số khách mỗi lượt, phí trải nghiệm, công đoạn được tự làm và cách nhận đồ sau khi nung. "
            "Chỉ hẹn khách mang sản phẩm về trong ngày nếu xưởng xác nhận."
        ),
        "sources": (
            "https://dsvh.gov.vn/nghe-gom-lang-bat-trang-3211",
            "https://hanoi.nssc.gov.vn/lang-gom-bat-trang/",
        ),
    },
    {
        "id": "spiritual",
        "title": "Ứng xử tại nơi thờ tự ở chùa Hương",
        "anchors": ("du lịch tâm linh", "nơi thờ tự", "khu thờ tự", "ứng xử khi đi chùa",
                    "đi lễ chùa", "chùa Hương", "động Hương Tích"),
        "question": "Trước khi vào nơi thờ tự ở chùa Hương, nên nhắc khách điều gì?",
        "explain": (
            "Tên chùa Hương thường dùng cho cả quần thể Hương Sơn ở Hà Nội. "
            "Trên một tuyến hành hương quen thuộc, khách đi thuyền dọc suối Yến, qua chùa Thiên Trù rồi lên động Hương Tích. "
            "Ở đây, người đến ngắm cảnh và người đang hành lễ có thể cùng đi một tuyến."
        ),
        "actions": (
            "Dừng đoàn ở khoảng trống bên ngoài để thuyết minh và hẹn điểm tập trung. "
            "Nhắc khách mặc kín đáo, nói khẽ, chuyển điện thoại sang chế độ im lặng và nhường lối cho người hành lễ."
        ),
        "script": (
            "Quý khách vừa đi qua cảnh núi và suối, còn phía trước là nơi có người đang lễ Phật. "
            "Em xin kể chuyện ở ngoài sân để khi vào trong, cả đoàn có thể lặng yên ngắm cảnh và giữ sự trang nghiêm."
        ),
        "check": (
            "Xem biển hướng dẫn và hỏi người phụ trách tại từng điểm về khu vực được vào, nơi để giày dép, việc thắp hương và chụp ảnh."
        ),
        "sources": (
            "https://hanoigo.hanoi.gov.vn/place/quan-the-huong-son-chua-huong-ctv-sa2nx5",
            "https://vov.gov.vn/di-le-chua-can-luu-y-nhung-dieu-nay-dtnew-144068",
        ),
    },
    {
        "id": "community",
        "title": "Thăm bản và xin phép chụp ảnh ở Tả Phìn",
        "anchors": ("du lịch cộng đồng", "chụp ảnh người bản địa", "chụp ảnh người dân",
                    "chụp ảnh dân bản", "chụp ảnh ở bản", "thăm bản", "bản Tả Phìn"),
        "question": "Đi du lịch cộng đồng ở Tả Phìn, hướng dẫn khách chụp ảnh người dân thế nào?",
        "explain": (
            "Ở Tả Phìn, vùng Sa Pa, du khách có dịp tìm hiểu đời sống của người Dao đỏ. "
            "Hợp tác xã du lịch cộng đồng địa phương gắn việc đón khách với gìn giữ cách canh tác trên ruộng bậc thang. "
            "Một thửa ruộng đẹp trong ảnh cũng là nơi có người đang làm việc."
        ),
        "actions": (
            "Chào hỏi rồi xin phép trực tiếp người sẽ xuất hiện trong ảnh trước khi giơ máy. "
            "Nói rõ nếu định đăng ảnh công khai và hỏi riêng về việc đó. "
            "Khi họ từ chối hoặc chưa trả lời rõ, cất máy và gợi ý đoàn ngắm cảnh từ lối đi được phép."
        ),
        "script": (
            "Quý khách thử ngắm xem bờ ruộng uốn theo sườn núi thế nào nhé. "
            "Nếu muốn chụp người đang làm ruộng, mình cùng chào và xin phép trước. "
            "Chỉ khi người ấy đồng ý mình mới chụp."
        ),
        "check": (
            "Hỏi chủ nhà hoặc hướng dẫn viên địa phương về lối vào, khu vực riêng tư và lúc nào thuận tiện để ghé thăm. "
            "Dù chủ nhà đồng ý đón đoàn, từng người trong ảnh vẫn cần được hỏi ý kiến."
        ),
        "sources": (
            "https://bvhttdl.gov.vn/phat-trien-du-lich-sa-pa-gan-lien-voi-trai-nghiem-van-hoa-ban-dia-20251110230911044.htm",
            "https://vietnam.travel/things-to-do/vietnamese-etiquette-travellers/",
        ),
    },
    {
        "id": "festival",
        "title": "Đọc biểu tượng trong hội Gióng ở Phù Đổng",
        "anchors": ("du lịch lễ hội", "lễ hội truyền thống", "hội Gióng Phù Đổng",
                    "hội Gióng ở Phù Đổng", "hội Gióng tại Phù Đổng", "hội Gióng đền Phù Đổng", "ông Hiệu Cờ"),
        "question": "Khi xem hội Gióng ở Phù Đổng, nên hướng khách chú ý biểu tượng nào?",
        "explain": (
            "Trong hội Gióng ở Phù Đổng, ông Hiệu Cờ cầm cờ lệnh, tượng trưng cho Thánh Gióng khi ra trận. "
            "Ở màn hội trận tại Đống Đàm, ba chiếc chiếu gợi hình ảnh chiến trường. "
            "Trên mỗi chiếu, chiếc bát tượng trưng cho núi đồi và tờ giấy gợi mây trời."
        ),
        "actions": (
            "Giới thiệu các biểu tượng trước khi vào chỗ đông người để khách biết tìm gì khi xem. "
            "Chọn điểm hẹn ngoài đường rước, nhắc đoàn đứng trong khu vực dành cho người xem và giữ lối cho người thực hành nghi lễ."
        ),
        "script": (
            "Quý khách thử hình dung một chiến trường thu nhỏ trên ba chiếc chiếu ở Đống Đàm. "
            "Chiếc bát là núi đồi, tờ giấy là mây trời. "
            "Khi ông Hiệu Cờ phất cờ, mình hãy nhìn cách người làng kể lại truyền thuyết Thánh Gióng bằng động tác."
        ),
        "check": (
            "Hỏi ban tổ chức hội Gióng Phù Đổng về lịch hội trận, đường rước và chỗ đứng được phép trong kỳ hội đoàn đến."
        ),
        "sources": (
            "https://phudong.gov.vn/ong-hieu-co/",
            "https://phudong.gov.vn/dong-dam/",
        ),
    },
    {
        "id": "roots",
        "title": "Dẫn đoàn về nguồn ở Pác Bó",
        "anchors": ("du lịch về nguồn", "hành trình về nguồn", "đi về nguồn", "di tích lịch sử cách mạng",
                    "di tích Pác Bó", "về nguồn ở Pác Bó", "hang Cốc Bó"),
        "question": "Tổ chức hành trình về nguồn ở Pác Bó, kể chuyện theo trình tự nào?",
        "explain": (
            "Ngày 28 tháng 1 năm 1941, Nguyễn Ái Quốc trở về nước qua mốc 108 ở Cao Bằng. "
            "Tại Pác Bó, Người ở nhà ông Lý Quốc Súng trước khi chuyển vào hang Cốc Bó tháng 2. "
            "Đến tháng 5, Hội nghị Trung ương lần thứ tám tại Khuổi Nặm quyết định thành lập Mặt trận Việt Minh."
        ),
        "actions": (
            "Dùng sơ đồ để phân biệt mốc biên giới, nơi ở và nơi họp. "
            "Dù thứ tự tham quan thay đổi, hãy nhắc lại tháng diễn ra từng sự kiện rồi mời khách ghép tên địa điểm với việc đã xảy ra."
        ),
        "script": (
            "Ở Pác Bó, mời quý khách ghi nhớ ba tháng của năm 1941. "
            "Tháng Giêng gắn với ngày Bác trở về nước, tháng Hai với hang Cốc Bó, còn tháng Năm với hội nghị ở Khuổi Nặm. "
            "Đâu là nơi quyết định thành lập Mặt trận Việt Minh, quý khách còn nhớ không?"
        ),
        "check": (
            "Liên hệ Ban quản lý khu di tích Pác Bó để xác nhận điểm nào đang đón khách, lối đi phù hợp với đoàn và lịch thuyết minh tại chỗ."
        ),
        "sources": (
            "https://dsvh.gov.vn/di-tich-lich-su-pac-bo-2950",
            "https://btllang.mod.gov.vn/tin-tuc/tin-tong-hop/3237-mua-xuan-dau-tien-bac-ho-tro-ve-pac-bo.html",
        ),
    },
    {
        "id": "puppetry",
        "title": "Xem múa rối nước Đào Thục",
        "anchors": ("nghệ thuật trình diễn dân gian", "múa rối nước", "rối nước Đào Thục",
                    "phường rối nước", "xem rối nước"),
        "question": "Trước buổi múa rối nước Đào Thục, gợi ý đoàn xem và nghe gì?",
        "explain": (
            "Tại Đào Thục, Hà Nội, người trong phường rối tự làm quân rối rồi đem ra diễn trên mặt nước. "
            "Phía trong thủy đình, nghệ nhân đứng dưới nước, dùng sào tre và dây qua ròng rọc để điều khiển rối gỗ. "
            "Cử động của quân rối ăn khớp với lời hát, tiếng trống và tiếng đàn."
        ),
        "actions": (
            "Trước buổi diễn, mời khách chọn một quân rối để dõi theo và lắng nghe nhịp trống khi nó đổi hướng. "
            "Đợi hết tiết mục mới trao đổi để cả đoàn nghe trọn lời thoại và âm nhạc."
        ),
        "script": (
            "Quý khách thử theo dõi một quân rối từ lúc nó vừa xuất hiện trên mặt nước nhé. "
            "Khi nó xoay mình, quý khách nghe thấy tiếng nhạc thay đổi thế nào? "
            "Phía trong thủy đình, đôi tay người nghệ nhân đang điều khiển từng chuyển động ấy qua sào và dây."
        ),
        "check": (
            "Hỏi phường rối Đào Thục về suất diễn, các tích trò dự kiến, số chỗ còn nhận và quy định quay phim trước khi hẹn đoàn."
        ),
        "sources": (
            "https://scov.gov.vn/ban-sac-van-hoa/gioi-thieu-ban-sac-van-hoa/ve-dao-thuc-xem-roi-nuoc.html",
            "https://sovhtt.hanoi.gov.vn/roi-nuoc-dao-thuc-duoc-ghi-danh-la-di-san-van-hoa-phi-vat-the-quoc-gia/",
        ),
    },
)
