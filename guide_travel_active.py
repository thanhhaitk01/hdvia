"""Travel activities, events and overnight cruises. Checked on 2026-12-22."""

CARDS = (
    {
        'id': 'marathon',
        'title': 'Đồng hành cùng đoàn chạy marathon ở Đà Nẵng',
        'anchors': (
            'giải chạy',
            'tour chạy bộ',
            'marathon',
            'du lịch chạy bộ',
            'đoàn chạy bộ',
            'nhận bib',
        ),
        'question': 'Đưa đoàn dự giải chạy ở Đà Nẵng nên chuẩn bị gì?',
        'explain': (
            'Ở giải Marathon Quốc tế Đà Nẵng, các cự ly có thể xuất phát vào những giờ khác nhau. '
            'Nhận số báo danh, còn gọi là BIB, là một việc riêng cần bố trí trước giờ chạy.'
        ),
        'actions': (
            'Chia danh sách theo cự ly, đối chiếu giờ nhận bộ vật phẩm và giờ tập trung của từng nhóm. '
            'Nhắc mỗi người dùng đúng BIB của mình và ghi thông tin liên hệ khẩn cấp theo hướng dẫn của ban tổ chức. '
            'Hẹn một điểm gặp lại sau khi về đích.'
        ),
        'script': (
            'Mời quý khách kiểm tra cự ly và số báo danh của mình. '
            'Sau khi về đích, mình gặp lại ở điểm hẹn của đoàn và báo cho hướng dẫn viên biết nhé.'
        ),
        'check': (
            'Kiểm tra thông báo đúng kỳ giải với ban tổ chức về địa điểm, lịch nhận BIB, điều kiện tham gia và các điểm hỗ trợ. '
            'Cùng điều hành xác nhận lối đón trả khách khi phân luồng giao thông.'
        ),
        'sources': (
            'https://rundanang.com/thong-tin-chung/',
            'https://rundanang.com/wp-content/uploads/2026/03/DNIM26-RACE-GUIDE-final.pdf',
        ),
    },
    {
        'id': 'cycling',
        'title': 'Đạp xe quanh làng rau Trà Quế',
        'anchors': (
            'đạp xe',
            'tour xe đạp',
            'du lịch bằng xe đạp',
            'đi xe đạp',
            'xe đạp ở hội an',
        ),
        'question': 'Dẫn đoàn đạp xe quanh làng rau Trà Quế nên lưu ý gì?',
        'explain': (
            'Làng rau Trà Quế ở Hội An nằm giữa sông Cổ Cò và đầm Trà Quế. '
            'Một chuyến đạp xe quanh làng có thể kết hợp tìm hiểu cách người dân dùng rong để chăm những luống rau thơm.'
        ),
        'actions': (
            'Nhờ đơn vị xe kiểm tra phanh, chọn xe vừa người và chuẩn bị mũ bảo hiểm vừa vặn cho từng khách. '
            'Thống nhất với người dẫn đường một lộ trình ít xe và điểm dừng ngoài luồng giao thông. '
            'Bố trí phương án khác cho người không quen đạp xe.'
        ),
        'script': (
            'Quý khách nhớ cài quai mũ và chỉ dừng ở điểm đã hẹn. '
            'Khi tới vườn, mình cùng hỏi người trồng rau xem rong được dùng vào công đoạn nào nhé.'
        ),
        'check': (
            'Hỏi đơn vị tổ chức đạp xe và người đón tại làng về tình trạng đường, thời tiết, xe phù hợp với từng khách và lối vào vườn được phép sử dụng.'
        ),
        'sources': (
            'https://mtqg.gov.vn/du-lich/38-lang-rau-tra-que',
            'https://www.nhtsa.gov/road-safety/bicycle-safety',
        ),
    },
    {
        'id': 'kayak',
        'title': 'Chèo kayak tại khu vực hang Luồn',
        'anchors': (
            'chèo kayak',
            'chèo thuyền kayak',
            'đi kayak',
            'kayak hạ long',
            'kayak ở hạ long',
            'kayak ở hang luồn',
        ),
        'question': 'Trước khi cho khách chèo kayak ở hang Luồn cần kiểm tra gì?',
        'explain': (
            'Tại hang Luồn trên vịnh Hạ Long, một vòm đá thấp thông với hồ nước mặn nằm giữa các vách đá. '
            'Khi triều lên, khoảng trống giữa mặt nước và vòm đá thu hẹp lại.'
        ),
        'actions': (
            'Để nhân viên chuyên môn đánh giá điều kiện, phổ biến giới hạn hoạt động và kiểm tra áo phao đã mặc đúng cách cho từng khách. '
            'Kiểm đếm đoàn trước và sau hoạt động. '
            'Nếu chưa được phép hoặc điều kiện bất lợi, không cho khách xuống thuyền.'
        ),
        'script': (
            'Mời quý khách quan sát khoảng trống dưới vòm đá, khoảng này thay đổi theo con nước. '
            'Cả đoàn chờ hướng dẫn của nhân viên phụ trách và giữ áo phao trong suốt hoạt động nhé.'
        ),
        'check': (
            'Hỏi đơn vị vận hành tại điểm và ban quản lý vịnh về khu vực được phép, con nước, gió sóng, người hướng dẫn và phương án cứu hộ cho buổi đi.'
        ),
        'sources': (
            'https://halongbay.com.vn/index.php/vi/p/779-dip-le-304-15-cheo-kayak-lach-qua-hang-da-kham-pha-vinh-ha-long',
            'https://www.nps.gov/thingstodo/kayaking-and-kayak-safety.htm',
        ),
    },
    {
        'id': 'thermal',
        'title': 'Nghỉ dưỡng ở suối khoáng Thanh Tân',
        'anchors': (
            'suối khoáng',
            'suối nước nóng',
            'tắm khoáng',
            'ngâm khoáng',
            'nghỉ dưỡng thanh tân',
            'du lịch nghỉ dưỡng',
        ),
        'question': 'Tổ chức nghỉ dưỡng ở suối khoáng Thanh Tân cho đoàn có nhiều nhu cầu thế nào?',
        'explain': (
            'Khu nghỉ dưỡng Thanh Tân ở Huế nằm dưới chân dãy Trường Sơn, có nguồn nước khoáng nóng tự nhiên. '
            'Ngoài khu tắm khoáng, nơi đây còn có trang trại và khu trải nghiệm nghề thủ công.'
        ),
        'actions': (
            'Hỏi khách muốn ngâm khoáng, đi dạo hay nghỉ tại chỗ rồi chốt điểm gặp chung. '
            'Nhờ nhân viên cơ sở hướng dẫn từng khu vực, tôn trọng lựa chọn không ngâm của khách. '
            'Không hứa hiệu quả chữa bệnh hay tự tư vấn thời gian ngâm cho từng người.'
        ),
        'script': (
            'Quý khách có thể chọn nghỉ ngơi hoặc tìm hiểu nghề thủ công nếu khu trải nghiệm mở cửa. '
            'Ai muốn dùng khu khoáng, xin nghe nhân viên cơ sở hướng dẫn trước nhé.'
        ),
        'check': (
            'Liên hệ khu nghỉ dưỡng để xác nhận khu nào đang phục vụ, điều kiện sử dụng, lối đi, phòng thay đồ và dịch vụ đã gồm trong gói của đoàn.'
        ),
        'sources': (
            'https://fusionhotelgroup.com/vi/alba-wellness-valley-by-fusion-vinh-du-nhan-giai-thuong-travel-leisure-luxury-awards-asia-pacific-2025/',
            'https://bvhttdl.gov.vn/thua-thien-hue-khai-thac-san-pham-du-lich-cham-soc-suc-khoe-20240306085010169.htm',
        ),
    },
    {
        'id': 'landscape',
        'title': 'Chụp ảnh ruộng bậc thang Mù Cang Chải',
        'anchors': (
            'du lịch nhiếp ảnh',
            'chụp ảnh phong cảnh',
            'chụp phong cảnh',
            'chụp ruộng bậc thang',
            'chụp ảnh mùa lúa',
            'chụp ảnh ruộng bậc thang',
            'săn ảnh mùa nước đổ',
        ),
        'question': 'Làm sao chọn mùa chụp ảnh ruộng bậc thang ở Mù Cang Chải?',
        'explain': (
            'Ở Mù Cang Chải, mùa nước đổ thường vào cuối tháng 5 đến đầu tháng 6. '
            'Khi người dân dẫn nước vào ruộng để cấy, mặt nước trên từng bậc phản chiếu cả mây trời. '
            'Nếu muốn chụp màu lúa chín, có thể tham khảo khoảng tháng 9 đến tháng 10.'
        ),
        'actions': (
            'Hỏi nhóm thích ảnh phản chiếu hay sắc vàng rồi chọn điểm đứng được phép, không giẫm lên lúa hay cản đường làm đồng. '
            'Xin phép trước khi chụp người dân và tôn trọng nếu họ từ chối. '
            'Chuẩn bị góc chụp khác nếu mây che hoặc ruộng đã gặt.'
        ),
        'script': (
            'Mời quý khách nhìn đường cong của từng bờ ruộng. '
            'Thử đưa cả những bậc ruộng ở gần và sườn đồi phía xa vào khung hình xem bức ảnh có thêm chiều sâu không nhé.'
        ),
        'check': (
            'Hỏi hướng dẫn viên địa phương hoặc chủ ruộng về tình trạng nước, độ chín của lúa và lối tiếp cận. '
            'Kiểm tra thời tiết trước chuyến đi, không cam kết màu ruộng hay ánh sáng.'
        ),
        'sources': (
            'https://vietnam.travel/things-to-do/mu-cang-chai-spectacle-water-pouring-season/',
            'https://vietnam.travel/things-to-do/vietnamese-etiquette-travellers/',
        ),
    },
    {
        'id': 'overnight',
        'title': 'Nghỉ đêm trên du thuyền vịnh Hạ Long',
        'anchors': (
            'du thuyền ngủ đêm',
            'ngủ đêm trên vịnh',
            'nghỉ đêm trên tàu',
            'tàu ngủ đêm',
            'tàu lưu trú',
            'ngủ đêm trên du thuyền',
            'du thuyền nghỉ đêm',
        ),
        'question': 'Đưa khách ngủ đêm trên vịnh Hạ Long cần xác nhận gì trước khi lên tàu?',
        'explain': (
            'Tàu lưu trú trên vịnh Hạ Long có vị trí neo đậu được cấp phép. '
            'Vì vậy, điểm tàu dừng để khách tham quan trong ngày và vị trí nghỉ đêm cần được đối chiếu riêng với đơn vị vận hành.'
        ),
        'actions': (
            'Đối chiếu danh sách khách, phân buồng và điểm tập trung với thuyền viên. '
            'Tập hợp cả đoàn nghe hướng dẫn an toàn, nhận biết vị trí áo phao và lối thoát. '
            'Nếu chưa xác nhận được phép xuất bến, giữ đoàn trên bờ và báo điều hành chuẩn bị chỗ nghỉ thay thế.'
        ),
        'script': (
            'Trước khi về phòng, mời quý khách cùng nghe thuyền viên hướng dẫn. '
            'Xin ghi nhớ vị trí áo phao, lối thoát từ phòng mình và nơi tập trung theo chỉ dẫn của thủy thủ đoàn.'
        ),
        'check': (
            'Hỏi cảng vụ và đơn vị vận hành về thông báo thời tiết, việc cấp phép xuất bến, khu neo đậu qua đêm và phương án đổi lịch nếu chuyến bị dừng.'
        ),
        'sources': (
            'https://halongbay.com.vn/vi/p/728-siet-chat-kiem-tra-tau-luu-tru-nghi-dem-tren-vinh-ha-long-xu-ly-vi-pham-neo-dau-sai-quy-dinh',
            'https://dulichso.quangninh.gov.vn/article/co-su-co-tren-tau-hoac-du-thuyen-ha-long-5-phut-dau-tien-nen-lam-gi-54c',
        ),
    },
)
