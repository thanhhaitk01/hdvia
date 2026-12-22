"""Travel guidance on nature and seasonal farm visits. Sources checked on 2026-12-22."""

CARDS = (
    {
        'id': 'coral',
        'title': 'Lặn ngắm san hô ở Cù Lao Chàm',
        'anchors': (
            'rạn san hô',
            'ngắm san hô',
            'lặn biển',
            'lặn san hô',
            'lặn ở cù lao chàm',
            'bơi ống thở',
        ),
        'question': 'Khi dẫn khách đi ngắm san hô ở Cù Lao Chàm, cần nhắc gì?',
        'explain': (
            'Ở Cù Lao Chàm, rạn san hô có mặt tại nhiều nơi như Bãi Xếp và Hòn Lá. San hô là động vật biển, một cú quệt chân vịt cũng có thể gây tổn thương. Cát bị khuấy lên có thể phủ lên bề mặt san hô.'
        ),
        'actions': (
            'Để nhân viên chuyên môn kiểm tra thiết bị và hướng dẫn khách trước khi xuống nước. Nhắc khách không chạm, đứng lên rạn hoặc để chân vịt, máy ảnh quệt vào san hô. Nếu chưa xác nhận đủ điều kiện, giữ khách trên bờ.'
        ),
        'script': (
            'Quý khách thử nhìn kỹ những nhánh san hô bên dưới. Mỗi nhánh là một phần của rạn đang sống, mình giữ khoảng cách để cả chân vịt lẫn máy ảnh đều không chạm vào rạn nhé.'
        ),
        'check': (
            'Hỏi ban quản lý khu bảo tồn và đơn vị tổ chức lặn về vùng được phép hoạt động, tình hình biển và khả năng đón đoàn vào đúng buổi đi.'
        ),
        'sources': (
            'https://culaochammpa.com.vn/chung-tay-lam-sach-ran-san-ho-cu-lao-cham-gin-giu-mau-xanh-tu-nhung-hanh-dong-nho/',
            'https://bvhttdl.gov.vn/quang-nam-quy-dinh-thoi-gian-to-chuc-cac-hoat-dong-du-lich-the-thao-giai-tri-tren-bien-cu-lao-cham-617624.htm',
            'https://floridakeys.noaa.gov/visitor_information/things-to-do/responsible-diving.html',
        ),
    },
    {
        'id': 'birding',
        'title': 'Quan sát chim nước ở Tràm Chim',
        'anchors': (
            'ngắm chim',
            'xem chim',
            'quan sát chim',
            'chụp ảnh chim',
            'chim nước',
            'chim ở tràm chim',
            'sếu đầu đỏ',
        ),
        'question': 'Đưa khách đi ngắm chim ở vùng đất ngập nước Tràm Chim cần chuẩn bị gì?',
        'explain': (
            'Vườn quốc gia Tràm Chim ở Đồng Tháp có cả đồng cỏ ngập nước theo mùa, kênh và rừng tràm. Nơi đây từng ghi nhận sếu đầu đỏ. Việc gặp một loài cụ thể còn tùy mùa và nơi chim đang kiếm ăn.'
        ),
        'actions': (
            'Chọn điểm quan sát được phép, dùng ống nhòm hoặc ống kính dài và giữ khoảng cách với tổ chim. Nếu chim đổi tư thế, ngừng kiếm ăn hoặc tìm cách tránh đoàn, lùi xa hơn. Không hứa chắc khách sẽ gặp sếu.'
        ),
        'script': (
            'Mời quý khách nhìn lần lượt từ mép nước lên những vạt cỏ. Ta cùng chờ xem chim tự di chuyển về đâu, giữ yên lặng để đàn chim tiếp tục kiếm ăn nhé.'
        ),
        'check': (
            'Hỏi bộ phận du lịch của Vườn quốc gia Tràm Chim về mực nước, tuyến đang mở và những loài vừa được ghi nhận ở khu khách được vào.'
        ),
        'sources': (
            'https://nbca.gov.vn/4154-2/',
            'https://rsis.ramsar.org/RISapp/files/RISrep/VN2000RIS.pdf',
            'https://www.audubon.org/photography/awards/audubons-guide-ethical-bird-photography-and-videography',
        ),
    },
    {
        'id': 'turtles',
        'title': 'Xem rùa biển đẻ trứng ở Côn Đảo',
        'anchors': (
            'rùa biển',
            'rùa đẻ',
            'rùa lên bãi',
            'rùa lên bờ',
            'xem rùa',
            'bãi rùa',
            'rùa đẻ trứng',
        ),
        'question': 'Dẫn khách xem rùa đẻ trứng ở Côn Đảo cần lưu ý gì?',
        'explain': (
            'Hòn Bảy Cạnh ở Côn Đảo có trạm bảo tồn rùa biển. Rùa thường lên bờ đẻ trứng vào khoảng tháng 4 đến tháng 10, nhưng từng đêm có thể khác nhau. Tiếng động lúc rùa đang chọn chỗ làm tổ có thể khiến rùa quay về biển.'
        ),
        'actions': (
            'Phổ biến nội quy trước chuyến đi và nhận nhóm theo phân công của trạm. Chờ nhân viên trạm ra hiệu, giữ yên lặng, không dùng đèn flash hay chạm vào rùa và trứng. Tại trạm, để nhân viên phụ trách thuyết minh.'
        ),
        'script': (
            'Trước khi đến trạm, xin cả đoàn tắt đèn flash và chuyển điện thoại sang chế độ im lặng. Mình sẽ chờ hiệu lệnh của kiểm lâm rồi mới di chuyển, để rùa mẹ được yên tĩnh chọn chỗ làm tổ.'
        ),
        'check': (
            'Liên hệ Phòng Du lịch sinh thái và Giáo dục môi trường của Vườn quốc gia Côn Đảo để xác nhận chỗ, bãi được phân và điều kiện ra đảo. Không cam kết sẽ gặp rùa lên bãi.'
        ),
        'sources': (
            'https://hello.hochiminhcity.gov.vn/vi/discover/hon-bay-canh',
            'https://www.condaopark.com.vn/vn/thong-bao-ve-viec-quy-dinh-cac-hoat-dong-du-lich-trai-nghiem-xem-rua-bien-tai-vuon-quoc-gia-con-dao.html',
            'https://condaopark.com.vn/vn/di-xem-rua-de-1387774201.html',
        ),
    },
    {
        'id': 'caves',
        'title': 'Thạch nhũ trong động Thiên Đường',
        'anchors': (
            'hang đá vôi',
            'hang động đá vôi',
            'thạch nhũ',
            'nhũ đá',
            'măng đá',
            'động thiên đường',
            'hang động karst',
        ),
        'question': 'Thuyết minh về thạch nhũ ở động Thiên Đường sao cho dễ hiểu?',
        'explain': (
            'Động Thiên Đường ở Phong Nha – Kẻ Bàng có cả nhũ đá và măng đá. Trong hang đá vôi, những giọt nước có thể để lại từng lớp khoáng chất. Nhũ đá rủ xuống từ trần hang, còn măng đá cao dần từ nền nơi nước nhỏ xuống.'
        ),
        'actions': (
            'Trên tuyến tham quan bằng cầu gỗ, chọn vị trí quan sát từ lối đi. Chỉ cho khách nhìn từ trần xuống nền và nhắc cả đoàn không chạm hoặc tựa vào các khối đá, vì chất dầu trên tay có thể ảnh hưởng đến sự phát triển của tinh thể.'
        ),
        'script': (
            'Quý khách thử tìm một khối đá rủ xuống như đầu bút trên trần hang, đó là nhũ đá. Bây giờ mời cả đoàn nhìn xuống nền xem có măng đá nào nhô lên đón những giọt nước không nhé.'
        ),
        'check': (
            'Hỏi bộ phận đón khách động Thiên Đường về đoạn cầu gỗ đang mở và những khu vực tạm hạn chế vào ngày tham quan.'
        ),
        'sources': (
            'https://phongnhakebang.vn/tin-tuc/dong-thien-duong783',
            'https://www.nps.gov/subjects/caves/speleothems.htm',
            'https://www.nps.gov/wica/learn/education/rules-and-responsibilities-and-safety-information.htm',
        ),
    },
    {
        'id': 'hiking',
        'title': 'Đi bộ đường dài trong rừng Bạch Mã',
        'anchors': (
            'đi bộ đường dài',
            'đi bộ trong rừng',
            'đi bộ xuyên rừng',
            'trekking',
            'đi rừng bạch mã',
            'tuyến ngũ hồ',
            'đường mòn trong rừng',
        ),
        'question': 'Tổ chức đi bộ đường dài trong rừng Bạch Mã nên chuẩn bị gì?',
        'explain': (
            'Ở Bạch Mã, tuyến Ngũ Hồ – thác Đỗ Quyên đi qua cụm năm hồ tự nhiên. Đoạn xuống chân thác có nhiều bậc dốc. Khi tính sức cho cả đoàn, cần tính luôn lượt leo trở lại.'
        ),
        'actions': (
            'Hỏi sức đi bộ của khách, thống nhất mốc quay lại và báo lộ trình cho điều hành. Đi theo đường mòn được phép, giữ nhóm đi cùng nhau và thu gom rác. Nếu mưa lớn, đường trơn hoặc có cảnh báo, dừng kế hoạch và xin hướng dẫn của nhân viên vườn.'
        ),
        'script': (
            'Mời cả đoàn giữ nhịp vừa sức và đi theo đường mòn. Nếu thấy mệt, quý khách báo sớm để mình điều chỉnh, vì xuống chân thác rồi còn phải leo trở lên.'
        ),
        'check': (
            'Hỏi Vườn quốc gia Bạch Mã về tình trạng tuyến, dự báo thời tiết tại chỗ và điểm nghỉ được phép trước khi xuất phát. Chỉ đi khi điều kiện phù hợp.'
        ),
        'sources': (
            'https://nhandan.vn/ve-tham-bach-ma-post888294.html',
            'https://www.nps.gov/thingstodo/learn-about-hiking-safety.htm',
            'https://bvhttdl.gov.vn/khong-to-chuc-an-uong-tai-cac-diem-tham-quan-trong-vuon-quoc-gia-bach-ma-tu-1-5-2025-20250422162824032.htm',
        ),
    },
    {
        'id': 'orchards',
        'title': 'Tham quan vườn quýt hồng Lai Vung theo mùa',
        'anchors': (
            'du lịch nông nghiệp',
            'du lịch mùa vụ',
            'tham quan nhà vườn',
            'tham quan vườn trái cây',
            'hái trái cây',
            'vườn quýt',
            'quýt hồng lai vung',
        ),
        'question': 'Lên lịch du lịch nông nghiệp ở vườn quýt Lai Vung sao cho hợp mùa?',
        'explain': (
            'Quýt hồng Lai Vung ở Đồng Tháp thường chín vào dịp Tết Nguyên đán. Quả hơi dẹt ở hai đầu và có màu vỏ đặc trưng. Có vườn trồng cả quýt đường và cam xoàn nên khách có thể gặp nhiều loại quả trong cùng một chuyến.'
        ),
        'actions': (
            'Nhờ chủ vườn giới thiệu giống cây, chỉ lối đi và khu được chụp ảnh. Chỉ cho khách hái khi chủ vườn đồng ý, thống nhất trước cách tính tiền phần mang về. Nếu vụ chính đã qua, đề nghị chủ vườn giới thiệu cách chăm cây hoặc đổi điểm với điều hành.'
        ),
        'script': (
            'Quý khách thử quan sát hai đầu quả quýt và màu của lớp vỏ. Mình cùng nghe chủ vườn chỉ cách nhận ra quýt hồng, rồi chờ chủ vườn hướng dẫn trước khi hái nhé.'
        ),
        'check': (
            'Gọi trực tiếp cho chủ vườn để hỏi trái đã chín hay đã thu hoạch, sức chứa của vườn và những hoạt động còn phục vụ đúng ngày đoàn đến.'
        ),
        'sources': (
            'https://thuongmaibiengioimiennui.gov.vn/dac-san-vung-mien/2018/11/quyt-lai-vung',
            'https://baotintuc.vn/nha-vuon-quyt-hong-lai-vung-mo-cua-don-khach-tham-quan-post1054369.html',
            'https://bvhttdl.gov.vn/can-tho-tim-huong-phat-trien-du-lich-nong-nghiep-2023070415225349.htm',
        ),
    },
    {
        'id': 'wildlife',
        'title': 'Quan sát động vật có trách nhiệm ở Yok Đôn',
        'anchors': (
            'quan sát động vật hoang dã',
            'xem động vật hoang dã',
            'du lịch có trách nhiệm với động vật',
            'xem voi',
            'ngắm voi',
            'quan sát voi',
            'voi ở yok đôn',
        ),
        'question': 'Hướng dẫn khách quan sát voi ở Yok Đôn thế nào để tôn trọng động vật?',
        'explain': (
            'Ở Vườn quốc gia Yok Đôn, một số voi từng chở khách nay được đi lại, kiếm ăn trong rừng dưới sự chăm sóc của nài voi. Cần phân biệt những cá thể này với voi rừng hoang dã mà khách có thể chỉ thấy dấu chân hoặc dấu vết kiếm ăn.'
        ),
        'actions': (
            'Để hướng dẫn viên của vườn chọn điểm dừng, giữ khoảng cách và dành lối cho voi di chuyển. Không cưỡi, chạm vào voi hoặc yêu cầu voi tạo dáng chụp ảnh. Không hứa trước với khách sẽ gặp đàn voi hoang dã.'
        ),
        'script': (
            'Quý khách thử nhìn xem chiếc vòi của voi đang làm gì khi nó tìm thức ăn. Ta cùng quan sát từ vị trí hướng dẫn viên của vườn đã chọn và để voi tự quyết định hướng đi nhé.'
        ),
        'check': (
            'Hỏi bộ phận du lịch của Vườn quốc gia Yok Đôn về chương trình được tổ chức trong ngày, người dẫn đường và quy tắc tiếp cận tại điểm quan sát.'
        ),
        'sources': (
            'https://yokdonnationalpark.vn/tour/tour-tham-quan-trai-nghiem-voi-nua-ngay-6.html',
            'https://www.animalsasia.org/hoat-dong-cua-chung-toi/cac-tour-du-lich-voi-co-dao-duc-tai-viet-nam/',
        ),
    },
)
