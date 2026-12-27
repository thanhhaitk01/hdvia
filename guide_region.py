"""One local story per region, plus a prompt for a group. Sources consulted 2026-12-22.
No event schedules, navigation, current prices, automatic publication or user input.
"""
from typing import NamedTuple
import re
import unicodedata

from guide_reference import fold
from province_data import PROVINCES_CURRENT


class Story(NamedTuple):
    anchor: str
    story: str
    prompt: str
    source: str


STORIES = {
    "Hà Nội": Story(
        "Đào Thục",
        "Ở Đào Thục, mặt nước là sân khấu của những quân rối bằng gỗ nhẹ. Người diễn gắn rối vào đầu sào tre và dùng ròng rọc để điều khiển.",
        "Khi quân rối quay mình, quý khách có đoán được người diễn vừa làm gì ở đầu sào bên kia không?",
        "https://scov.gov.vn/ban-sac-van-hoa/gioi-thieu-ban-sac-van-hoa/ve-dao-thuc-xem-roi-nuoc.html"),
    "Cao Bằng": Story(
        "Phúc Sen",
        "Nghe tiếng búa trên đe, ta có thể hình dung nhịp làm việc trong một lò rèn ở Phúc Sen. Từ những thanh thép nhíp, người thợ Nùng An rèn nên cả những nông cụ dùng trên nương.",
        "Nếu chỉ nghe mà chưa nhìn, quý khách nhận ra xưởng rèn qua âm thanh nào?",
        "https://caobang.nssc.gov.vn/lang-ren-phuc-sen/"),
    "Tuyên Quang": Story(
        "Thành Tuyên",
        "Những mô hình đèn khổng lồ của đêm hội Thành Tuyên bắt đầu từ những nhóm nhỏ trong các tổ dân phố. Từ một cuộc vui Trung thu ở khu phố, người dân đã cùng nhau làm nên một lễ hội của cả vùng.",
        "Nếu cùng làm một chiếc đèn kể chuyện quê mình, quý khách sẽ chọn hình gì?",
        "https://bvhttdl.gov.vn/Pages/chi-tiet.aspx?url=%2Fle-hoi-thanh-tuyen-noi-den-long-ke-chuyen-20250916143527506.htm"),
    "Điện Biên": Story(
        "xòe vòng",
        "Trong điệu xòe vòng của người Thái, người múa nắm tay nhau, thường quây quanh đống lửa. Khi thêm một bàn tay nối vào, vòng người có thể mở rộng thêm.",
        "Quý khách thử nghĩ xem, muốn đón một người mới vào vòng xòe, hai người đang nắm tay nhau sẽ làm gì?",
        "https://bvhttdl.gov.vn/den-dien-bien-kham-pha-ban-sac-van-hoa-doc-dao-cua-nguoi-thai-20190208083744753.htm"),
    "Lai Châu": Story(
        "Bản Hon",
        "Ở Bản Hon, nhiều phụ nữ Lự học nghề dệt từ bà và mẹ. Trước khi một tấm vải hiện ra trên khung, đã có bao công đoạn từ trồng bông, bật bông đến se sợi.",
        "Khi nhìn một tấm thổ cẩm, quý khách thử lần ngược từ hoa văn về đến sợi bông đầu tiên nhé.",
        "https://scov.gov.vn/ban-sac-van-hoa/gioi-thieu-ban-sac-van-hoa/nghe-det-cua-nguoi-lu-o-ban-hon.html"),
    "Sơn La": Story(
        "Hết Chá",
        "Trong lễ Hết Chá của người Thái trắng ở bản Áng, Mộc Châu, giữa sân lễ có cây nêu hoa gọi là Xặng Chá. Đó là nơi cộng đồng cùng bày tỏ lòng biết ơn và ước mong mùa màng thuận lợi.",
        "Quý khách thử tìm xem những món trang trí nào trên cây nêu được làm bằng tay?",
        "https://sonla.nssc.gov.vn/le-hoi-het-cha-moc-chau/"),
    "Lào Cai": Story(
        "Bắc Hà",
        "Ở chợ phiên Bắc Hà, có người xuống chợ để mua bán, có người còn mong gặp lại bạn bè. Giữa những gian hàng, một cuộc chuyện trò cũng là một phần của phiên chợ.",
        "Quý khách thử lắng nghe xem giữa những lời mua bán còn có những âm thanh gì?",
        "https://bvhttdl.gov.vn/cho-phien-bac-ha-net-dep-nguyen-so-o-vung-cao-tay-bac-20220711183910908.htm"),
    "Thái Nguyên": Story(
        "Tân Cương",
        "Ở Tân Cương, điều được ghi danh là di sản văn hóa phi vật thể quốc gia chính là tri thức trồng và chế biến chè. Câu chuyện của một chén trà vì thế bắt đầu từ cách người làm chè chăm cây và chọn búp.",
        "Nếu gặp một người làm chè, quý khách muốn hỏi họ cách chọn búp hay cách giữ hương trà?",
        "https://chethainguyen.gov.vn/home/vung-che/tan-cuong"),
    "Lạng Sơn": Story(
        "Kỳ Cùng",
        "Ở xứ Lạng, đoàn rước kiệu trong lễ hội Kỳ Cùng – Tả Phủ nối hai ngôi đền cùng tên với lễ hội. Hãy hình dung đường phố trở thành một phần của không gian hành lễ.",
        "Theo quý khách, nếu chỉ đứng trong sân một ngôi đền, ta sẽ bỏ lỡ phần nào của hội?",
        "https://canhsatpccc.gov.vn/vi/news/trang-dia-phuong/lang-son-bao-dam-an-toan-pccc-va-cnch-le-hoi-ky-cung-ta-phu-nam-2026-5547"),
    "Quảng Ninh": Story(
        "Cửa Vạn",
        "Nhắc tới vịnh Hạ Long, ta thường nghĩ tới những đảo đá. Làng chài Cửa Vạn còn gợi một câu chuyện khác, về những nếp nhà nổi và đời sống của ngư dân giữa lòng vịnh.",
        "Nếu mặt nước là khoảng sân trước nhà, quý khách hình dung người làng sang thăm nhau bằng cách nào?",
        "https://travel.quangninh.gov.vn/article/lang-chai-cua-van-binh-yen-giua-vinh-thien-duong-9e4"),
    "Bắc Ninh": Story(
        "Đông Hồ",
        "Để làm tranh Đông Hồ, người thợ khắc hình lên ván gỗ rồi in ra giấy. Những cảnh lao động và sinh hoạt của làng quê đi từ mặt ván vào từng tờ tranh.",
        "Nếu đặt bản khắc cạnh bức tranh, quý khách thử đoán hình bên trái bản khắc sẽ nằm ở đâu trên giấy?",
        "https://dsvh.gov.vn/tranh-dan-gian-dong-ho-3151"),
    "Phú Thọ": Story(
        "hát Xoan",
        "Ở Phú Thọ, hát Xoan còn có tên là hát cửa đình. Cái tên gợi đúng không gian diễn xướng, nơi tiếng hát gắn với hội làng và tục thờ các Vua Hùng vào đầu xuân.",
        "Nếu nghe một bài Xoan ở sân đình, quý khách sẽ chú ý điều gì bên ngoài tiếng hát?",
        "https://dulichphutho.gov.vn/diemden/hat-xoan-phu-tho"),
    "Hải Phòng": Story(
        "Nhân Mục",
        "Tại làng Nhân Mục, vùng Vĩnh Bảo, những người nông dân cũng là nghệ sĩ múa rối nước. Mặt nước quen thuộc ở làng trở thành sân khấu khi những quân rối xuất hiện.",
        "Quý khách thử hình dung một quân rối bước từ sân khấu cạn xuống nước, chuyển động nào sẽ khác đi?",
        "https://thanhdoanhaiphong.gov.vn/di-san-van-hoa-phi-vat-the-quoc-gia-mua-roi-nuoc-nhan-hoa-xa-nhan-hoa-huyen-vinh-bao-nd27454.html"),
    "Hưng Yên": Story(
        "Thủ Sỹ",
        "Ở Thủ Sỹ, cùng một nghề đan mà người thợ làm ra cả đó, rọ và lờ. Nội Lăng và Tất Viên là hai thôn nổi tiếng với nghề này.",
        "Nếu đặt ba vật dụng cạnh nhau, quý khách có thể phân biệt chúng qua dáng và miệng đan không?",
        "https://dulich.hungyen.gov.vn/vi/langnghetruyenthongdandro"),
    "Ninh Bình": Story(
        "Văn Lâm",
        "Ở Tam Cốc – Bích Động, ngoài cảnh núi sông còn có làng thêu ren Văn Lâm. Thử nhìn gần một sản phẩm thêu tay, ta sẽ thấy cả hình lớn được tạo nên từ từng mũi chỉ nhỏ.",
        "Quý khách thử tìm chỗ người thợ đổi hướng mũi thêu để tạo thành một đường cong nhé.",
        "https://nongthon.vietnamtourism.gov.vn/ninh-binh-theu-ren-van-lam-noi-hoi-tu-tinh-hoa-nghe-theu-ren-truyen-thong/"),
    "Thanh Hóa": Story(
        "Trà Đông",
        "Làng Chè còn có tên là Trà Đông. Ở đây người thợ đúc đồng làm ra cả trống, chiêng và tượng. Riêng chiếc trống đồng cho ta một cách tìm hiểu nghề đúc qua cả hình dáng lẫn âm thanh.",
        "Nhắc đến một chiếc trống đồng, quý khách hình dung ra hoa văn hay nhớ đến tiếng trống trước?",
        "https://csdl.vietnamtourism.gov.vn/dest/?item=1205"),
    "Nghệ An": Story(
        "Ví, Giặm",
        "Tiếng Ví, Giặm của người Nghệ An và Hà Tĩnh từng vang lên bên khung dệt, trên thuyền và cả khi ru con. Người hát có thể cất lời mà không cần nhạc cụ đệm.",
        "Nếu lời hát theo nhịp mái chèo rồi chuyển thành lời ru, quý khách nghĩ nhịp điệu sẽ thay đổi ra sao?",
        "https://dsvh.gov.vn/dan-ca-vi-giam-xu-nghe-3160"),
    "Hà Tĩnh": Story(
        "Cổ Đạm",
        "Làng Cổ Đạm ở Nghi Xuân từng có một giáo phường ca trù nổi tiếng. Khi nghe nhắc tới cây đàn đáy, ta có thể nhớ tới một làng quê đã góp phần gìn giữ lối hát này.",
        "Nếu nghe một đoạn ca trù, quý khách thử tách tiếng đàn ra khỏi giọng hát xem hai bên đáp nhau thế nào nhé.",
        "https://skhcn.hatinh.gov.vn/chi-tiet-tap-san/ca-tru-di-san-van-hoa-phi-vat-the-can-duoc-bao-ton-va-phat-huy"),
    "Quảng Trị": Story(
        "Thạch Hãn",
        "Bên bờ nam sông Thạch Hãn có một bến thả hoa. Những bông hoa được gửi theo dòng nước để tưởng nhớ các liệt sĩ đã hy sinh.",
        "Mời quý khách dành một phút lặng yên bên dòng sông.",
        "https://dulich.quangtri.gov.vn/vi/benthahoabonamthachhan"),
    "Huế": Story(
        "nón bài thơ",
        "Với nón bài thơ xứ Huế, người thợ đặt câu thơ hoặc hình ảnh giữa hai lớp lá. Dưới ánh sáng, phần hình và chữ ẩn trong vành nón mới hiện ra.",
        "Nếu có một chiếc nón bài thơ, quý khách thử nghiêng nhẹ về phía sáng xem mình đọc được gì nhé.",
        "https://huetourism.gov.vn/ky-cong-lam-non-bai-tho/?pid=MjMyMzR8Y3NkbGRs0"),
    "Đà Nẵng": Story(
        "Non Nước",
        "Làng nghề điêu khắc đá Non Nước có một mối liên hệ với kiến trúc triều Nguyễn. Khi nhiều cung điện và lăng tẩm được xây dựng, nghề đá ở đây có thêm cơ hội phát triển, thợ giỏi được mời đi nhiều nơi.",
        "Trên một khối đá chạm khắc, quý khách thử tìm nơi đường nét chuyển từ thô sang thật mảnh nhé.",
        "https://dsvh.gov.vn/nghe-dieu-khac-da-my-nghe-non-nuoc-1039"),
    "Quảng Ngãi": Story(
        "Lý Sơn",
        "Tại đình làng An Vĩnh trên đảo Lý Sơn, các tộc họ cùng làm lễ Khao lề thế lính Hoàng Sa. Nghi lễ tưởng nhớ những người đã vượt biển thực thi và bảo vệ chủ quyền Việt Nam trên hai quần đảo Hoàng Sa và Trường Sa.",
        "Khi nghe tên một đội thuyền, quý khách hãy nhớ cả những gia đình ở lại trên đảo, những người giữ ký ức ấy qua nhiều đời.",
        "https://quangngai.gov.vn/tin-tuc/tin-tu-cac-so-nganh-dia-phuong/trang-nghiem-le-khao-le-the-linh-hoang-sa.html"),
    "Gia Lai": Story(
        "nhà mồ",
        "Trong một mẫu nhà mồ của người Gia-rai ở vùng Chư Pah, những pho tượng tạc bằng tay tạo thành cả hàng rào. Nhà mồ và các hình tượng gắn với lễ bỏ mả của cộng đồng.",
        "Khi xem tư liệu về công trình này, quý khách thử nhìn vị trí của từng pho tượng trong toàn bộ hàng rào nhé.",
        "https://vme.vass.gov.vn/nha-mo-gia-rai/nha-mo-gia-rai-557589"),
    "Khánh Hòa": Story(
        "Pônagar",
        "Trong tín ngưỡng của người Chăm, nữ thần Pônagar là Mẹ xứ sở. Khi nghe người Việt ở Khánh Hòa gọi Bà là Thiên Y A Na, ta bắt gặp dấu ấn giao lưu văn hóa ngay trong tên gọi.",
        "Quý khách đã nghe cách gọi nào trong hai tên ấy khi đến Tháp Bà?",
        "https://dsvh.gov.vn/le-hoi-thap-ba-ponagar-3155"),
    "Đắk Lắk": Story(
        "nhà dài",
        "Với người Ê Đê, một ngôi nhà dài có thể kể chuyện nhiều thế hệ. Theo tập quán truyền thống, khi con gái lập gia đình, nhà có thể được nối thêm một gian cho đôi vợ chồng.",
        "Nhìn dọc theo mái nhà, quý khách thử hình dung mỗi gian nối thêm đánh dấu một thay đổi nào trong gia đình?",
        "https://vhnt.daklak.gov.vn/kpan-ede-ke-chuyen-91.html"),
    "Lâm Đồng": Story(
        "Đà Lạt",
        "Ở Đà Lạt, một phần câu chuyện của nghề trồng hoa nằm sau những mái nhà kính. Từ hoa hồng, hoa ly đến hoa cúc, nhiều loài hoa quen thuộc được người trồng chăm sóc trong không gian ấy.",
        "Nếu lần theo một cành hoa từ bình hoa về vườn, quý khách muốn biết nhất công đoạn nào?",
        "https://khuyennongvn.gov.vn/hoat-dong-khuyen-nong/thong-tin-huan-luyen/tphcm-hoc-tap-mo-hinh-san-xuat-tieu-thu-hoa-hasfarm-tai-da-lat-19653.html"),
    "Đồng Nai": Story(
        "Biên Hòa",
        "Trên một món gốm Biên Hòa, có thể thấy cả đường chạm, nét khắc lẫn màu men. Hãy thử nhìn nghiêng món gốm để thấy ánh sáng thay đổi khi đi qua những đường nét nổi chìm.",
        "Quý khách nhận ra hoa văn trước nhờ màu men hay nhờ bóng đổ của nét khắc?",
        "https://hvhnt.dongnai.gov.vn/Pages/newsdetail.aspx?CatId=102&NewsId=4328"),
    "TP. Hồ Chí Minh": Story(
        "Chợ Lớn",
        "Giữa khu phố người Hoa ở Chợ Lớn có những đoàn lân sư rồng lâu đời. Trong dịp đầu năm, hình ảnh lân, sư, rồng gửi gắm mong ước may mắn và thịnh vượng.",
        "Nếu phải gửi một lời chúc bằng động tác của con lân, quý khách sẽ chọn động tác nào?",
        "https://vov.gov.vn/mua-lan-net-van-hoa-doc-dao-ngay-xuan-dtnew-235309"),
    "Tây Ninh": Story(
        "Trảng Bàng",
        "Tên bánh tráng phơi sương Trảng Bàng đã hé lộ một công đoạn của nghề làm bánh. Còn một bước dễ bị bỏ qua khi nghe tên bánh, đó là nướng bánh trước khi đem phơi sương.",
        "Quý khách thử nhớ lại xem trong tên món bánh, công đoạn nào được nhắc đến và công đoạn nào còn ẩn đi?",
        "https://thuongmaibiengioimiennui.gov.vn/san-xuat-tieu-thu/2025/12/tay-ninh-nang-tam-thuong-hieu-banh-trang-trang-bang"),
    "Đồng Tháp": Story(
        "Sa Đéc",
        "Ở làng hoa Sa Đéc, có những giàn hoa kiểng được nâng cao trên mặt nước. Thử nhìn xuống dưới những chậu hoa, ta sẽ thấy cách người trồng bố trí cả khu vườn trên vùng sông nước.",
        "Nếu đứng ngang tầm giàn, quý khách thấy thêm điều gì mà nhìn từ trên xuống dễ bỏ qua?",
        "https://dongthap.gov.vn/web/cong-thong-tin-dtp/tin-tuc/chi-tiet?id=5907451"),
    "Vĩnh Long": Story(
        "Mang Thít",
        "Ở Mang Thít, dấu ấn nghề gạch gốm còn nằm trong dáng những lò nung tròn. Ngay cả khi chưa nhìn thấy một viên gạch, ta cũng có thể nhận ra làng nghề qua hình dáng lò.",
        "Quý khách thử hình dung đường nét của xóm lò nếu chỉ vẽ phần mái và thân lò nhé.",
        "https://bvhttdl.gov.vn/vinh-long-giu-gin-di-san-duong-dai-mang-thit-de-trao-truyen-di-san-gach-gom-den-mai-sau-20230220083316176.htm"),
    "An Giang": Story(
        "núi Sam",
        "Dưới chân núi Sam ở Châu Đốc có miếu Bà Chúa Xứ. Trong lễ Vía Bà, lễ tắm Bà là một nghi thức riêng, bên cạnh lễ thỉnh sắc Thoại Ngọc Hầu.",
        "Quý khách thử phân biệt tên gọi của cả lễ hội với tên từng nghi lễ bên trong nhé.",
        "https://csdl.vietnamtourism.gov.vn/dest/?item=3"),
    "Cần Thơ": Story(
        "Cái Răng",
        "Ở chợ nổi Cái Răng, người bán treo một mẫu nông sản lên cây sào ở mũi ghe. Cây sào ấy gọi là cây bẹo, giúp người mua nhìn từ xa cũng biết ghe bán gì.",
        "Nếu nhìn thấy một quả bí treo cao giữa chợ nổi, quý khách đoán dưới khoang ghe có gì?",
        "https://csdl.vietnamtourism.gov.vn/dest/?item=545"),
    "Cà Mau": Story(
        "U Minh Hạ",
        "Trong rừng tràm U Minh Hạ, người dân để ý ong mật hay làm tổ trên thân cây nghiêng. Từ dáng nghiêng giống chiếc kèo nhà ấy, họ nghĩ ra nghề gác kèo ong.",
        "Khi nghe tên nghề, quý khách có hình dung được mối liên hệ giữa mái nhà và một tổ ong giữa rừng không?",
        "https://dsvh.gov.vn/nghe-gac-keo-ong-3206"),
}


def _tokens(text):
    return " ".join(re.findall("[a-z0-9]+", fold(text)))


TITLES = {
    "Hà Nội": "múa rối nước Đào Thục",
    "Cao Bằng": "làng rèn Phúc Sen",
    "Tuyên Quang": "lễ hội Thành Tuyên",
    "Điện Biên": "xòe vòng ở Điện Biên",
    "Lai Châu": "nghề dệt ở Bản Hon",
    "Sơn La": "lễ Hết Chá",
    "Lào Cai": "chợ phiên Bắc Hà",
    "Thái Nguyên": "chè Tân Cương",
    "Lạng Sơn": "lễ hội Kỳ Cùng – Tả Phủ",
    "Quảng Ninh": "làng chài Cửa Vạn",
    "Bắc Ninh": "tranh Đông Hồ",
    "Phú Thọ": "hát Xoan Phú Thọ",
    "Hải Phòng": "rối nước Nhân Mục",
    "Hưng Yên": "nghề đan đó Thủ Sỹ",
    "Ninh Bình": "thêu ren Văn Lâm",
    "Thanh Hóa": "đúc đồng Trà Đông",
    "Nghệ An": "dân ca Ví Giặm ở Nghệ An",
    "Hà Tĩnh": "ca trù Cổ Đạm",
    "Quảng Trị": "bến thả hoa sông Thạch Hãn",
    "Huế": "nón bài thơ Huế",
    "Đà Nẵng": "làng đá Non Nước",
    "Quảng Ngãi": "lễ Khao lề thế lính Hoàng Sa",
    "Gia Lai": "nhà mồ Gia-rai",
    "Khánh Hòa": "lễ hội Tháp Bà Pônagar",
    "Đắk Lắk": "nhà dài Ê Đê",
    "Lâm Đồng": "nghề trồng hoa Đà Lạt",
    "Đồng Nai": "gốm Biên Hòa",
    "TP. Hồ Chí Minh": "múa lân ở Chợ Lớn",
    "Tây Ninh": "bánh tráng phơi sương Trảng Bàng",
    "Đồng Tháp": "làng hoa Sa Đéc",
    "Vĩnh Long": "gạch gốm Mang Thít",
    "An Giang": "lễ Vía Bà Chúa Xứ núi Sam",
    "Cần Thơ": "cây bẹo ở chợ nổi Cái Răng",
    "Cà Mau": "nghề gác kèo ong",
}

_KEYS = {_tokens(title): name for name, title in TITLES.items()}
_SUBJECT = re.compile(r"\b(?:" + "|".join(sorted(_KEYS, key=len, reverse=True)) + r")\b")
_ORAL = re.compile(r"\b(?:ke|noi|gioi thieu|thuyet minh|tim hieu|loi dan|cau chuyen|mo loi|tom tat|dac sac|thu vi|co gi)\b")


def _locations():
    aliases = {_tokens(place): place for place in STORIES}
    aliases.update({"tp hcm": "TP. Hồ Chí Minh", "tphcm": "TP. Hồ Chí Minh", "sai gon": "TP. Hồ Chí Minh"})
    for area in PROVINCES_CURRENT:
        name = re.sub(r"^(?:Tỉnh|Thành phố) ", "", area["name"])
        aliases[_tokens(area["name"])] = "TP. Hồ Chí Minh" if name == "Hồ Chí Minh" else name
    return aliases


_ALIASES = _locations()
_REGION = re.compile(r"\b(?:" + "|".join(sorted(_ALIASES, key=len, reverse=True)) + r")\b")
_CULTURE = re.compile(r"\b(?:van hoa|net sinh hoat|doi song dia phuong)\b")
# Require a fully understood wrapper. Do not echo an arbitrary user's subject
# as a fact or answer a specific cultural question with an unrelated story.
_WORDS = re.compile(
    r"\b(?:xin|minh|toi|hay|em|ban|nho|giup|cho|them|mot|net|vui long|cau chuyen|chuyen|"
    r"dac sac|dac trung|tieu bieu|doc dao|thu vi|noi bat|dac biet|de nho|de hieu|gan gui|"
    r"van hoa|net sinh hoat|doi song dia phuong|dia phuong|ban dia|truyen thong|chi tiet|"
    r"ke lai|ke gi|ke sao|noi sao|gioi thieu|goi y|ke|noi|mo loi|thuyet minh|loi dan|tim hieu|tom tat|viet|soan|"
    r"sap qua|vua qua|di ngang|qua|chay qua|xe|lan dau|ghe|vung dat|dia phuong nay|noi nay|"
    r"net dep|diem|dieu|mot chut|doi chut|nao do|nho|hinh dung|diem nhan|thu hut|gan gui|de ke|"
    r"di qua|sap den|sap toi|vua den|dan doan|dua doan|khi|den|toi|roi|tren xe|tai diem|"
    r"ca doan|doan khach|doan|du khach|khach|hoc sinh|tre em|cac em|cac be|nghe|"
    r"cau hoi|hoi|tai|o|ve|cua|co|gi|nao|the nao|nhu the nao|de|voi|muon|can|nen|"
    r"that|vai|doi|ngan gon|ngan|duoc|khong|nhe|nhi|nha|a)\b"
)


# Timing in an introduction frames the telling, never an event or departure.
_SITUATION = re.compile(
    r"\b(?:con (?:it|vai|mot vai) phut|truoc khi|khi (?:sap |vua )?(?:den|toi)|don doan|"
    r"(?:vua|sap) (?:vao|qua|toi|den)|o day|o do|mo dau|buoi tham quan|bat dau|"
    r"(?:chuyen|buoi) di|bang (?:mot|vai|doi) cau|de ke|ngan thoi|gon thoi|gon gon|"
    r"doan ngan|goi y|goi|chon|thu(?! vi)|nghe voi|lan dau tien)\b"
)


def regional_reference(message):
    """Select a single local story, never a timetable or a demographic generalization."""
    if not isinstance(message, str) or not 4 <= len(message) <= 240:
        return
    normalized = unicodedata.normalize("NFC", message).casefold()
    if re.search(r"\b(?:vé|xe đi|giờ|đường|đón(?! đoàn)|trả|xe qua được|không nên|đừng|khỏi|không cần|không muốn|đặt|giá)\b", normalized):
        return
    text = _tokens(normalized)
    # A bare catalogue title is a request for an introduction. Keep the
    # normal subject and wrapper checks for any additional words.
    title = text.removesuffix(" la gi")
    if title in {"hat xoan", "hat xoan o phu tho"}:
        title = _tokens(TITLES["Phú Thọ"])
    if title in _KEYS:
        text = "gioi thieu " + title
    topics = _SUBJECT.findall(text)
    rest = _SUBJECT.sub(" ", text)
    places = _REGION.findall(rest)
    if topics:
        if len(topics) != 1 or not _ORAL.search(text):
            return
        name = _KEYS[topics[0]]
        if any(_ALIASES[p] != name for p in places):
            return
    elif len(set(map(_ALIASES.get, places))) == 1 and _CULTURE.search(text):
        name = _ALIASES[places[0]]
    else:
        return
    if name in {"Sơn La", "Điện Biên", "Lai Châu", "Lào Cai"}:
        rest = re.sub(r"\b(?:len|den|toi) tay bac\b", " ", rest)
    rest = _REGION.sub(" ", rest)
    rest = _SITUATION.sub(" ", rest)
    if _WORDS.sub(" ", rest).strip():
        return
    note = STORIES[name]
    children = re.search(r"\b(?:hoc sinh|tre em|cac em|cac be)\b", text)
    spoken = bool(children or re.search(r"\b(?:khach|doan|tren xe|tai diem|thuyet minh|loi dan|mo loi)\b", text))
    question = text.startswith("cau hoi cho khach ve ")
    if question:
        answer = name + ". " + note.prompt
    else:
        intro = f"Một nét văn hóa ở {name}\n"
        if children:
            intro = "Các em ơi, mình cùng tìm hiểu " + name + " nhé. "
        elif spoken:
            intro = "Thưa quý khách, mời cả đoàn cùng tìm hiểu " + name + ". "
        body = note.story
        if not re.search(r"\b(?:tom tat|ngan|gon thoi)\b", text):
            body += " " + note.prompt
        elif text.startswith("tom tat"):
            intro = name + ". "
            body = body.split(". ", 1)[0].rstrip(".") + "."
        answer = intro + (body.replace("quý khách", "các em").replace("Quý khách", "Các em") if children else body)
    return {"intent": "GUIDE_SCRIPT" if spoken else "CULTURE", "field_task": "SITE_REFERENCE",
            "subjects": [{"entity_type": "PLACE", "name": name}], "answer": answer,
            "reference_scope": {"name": name, "vietnam_topic": "STORY"},
            "guide_sources": [note.source], "guide_choices": []}
