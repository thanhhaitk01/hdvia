"""Run python -m qa.evaluate_comparison for synthetic intent regression only."""
from knowledge_recognition import recognize
from province_data import PROVINCES_CURRENT

samples=[
"Đặt {0} bên cạnh {1}, hai nơi khác nhau ở những điểm nào?",
"Văn hóa {0} có nét nào giống với {1}?",
"Điểm nào khiến {0} khác {1} về ẩm thực?",
"Chỉ ra vài điểm chung của {0} với {1} giúp anh",
"Hai điểm đến {0} và {1} có gì tương phản?",
"Nói ngắn gọn sự khác biệt giữa {0} và {1} cho khách",
"Nếu đối chiếu {0} cùng {1} thì thấy gì?",
"Điều gì làm nên nét riêng của {0} khi so với {1}?",
"Khách muốn phân biệt văn hóa {0} và {1}",
"Đâu là điểm tương đồng của {0} với {1}?",
"Đi {0} với {1} nên đặt xe riêng không?",
"Hỏi giúp mình giờ mở cửa ở {0} với {1} có gì khác?",
"Cho khách một bức tranh chung về {0} và {1}",
"{0} với {1} có chung lễ hội nào vào ngày mai?",
"Chuyến đi {0} và {1} có hướng dẫn viên riêng chứ?",
"{0} và {1} có loại cây giống nào để mua?",
"Giá phòng hôm nay giữa {0} và {1} khác thế nào?",
"Gợi ý điểm khác thay vì {0} và {1}",
"Anh muốn nghe lần lượt về {0} rồi {1}",
"Viết kịch bản nêu điểm tương đồng của {0} và {1}"]

extra=['Nét riêng của {0} và {1} khác nhau ra sao','Về văn hoá thì {0} với {1} có gì tương đồng','Phân biệt giúp tôi {0} và {1}','Giữa {0} với {1} có điểm gì giống và khác','{0} với {1} khác nhau nhiều chứ','Có thể đối chiếu {0} và {1} giúp tôi chứ','Hai nơi {0} và {1} có những gì tương tự nhau','{0} khác {1} ở khía cạnh nào','Những đặc điểm nào là điểm chung giữa {0} và {1}','Tìm điểm chung giữa {0} và {1}',
'Đi chung đoàn tham quan {0} với {1}','Đoàn của tôi ghé {0} và {1} vào ngày khác','Có chỗ nào khác để ghé ở {0} và {1}','Đoàn khách khác muốn nghe về {0} và {1}','Nên đi chung hay đi riêng khi ghé {0} với {1}','Vé tham quan {0} và {1} có dùng chung được chứ','Các giống hoa tại {0} và {1}','Cần phòng riêng cho đoàn ở {0} và {1}','Kể chuyện khác về {0} và {1} đi','Nêu thông tin chung về cả {0} và {1}']

if __name__ == "__main__":
    names = [p["aliases"][0] for p in PROVINCES_CURRENT]
    for group in (samples, extra):
        counts = [sum(recognize(frame.format(n, names[(i+7) % len(names)]))["purpose"] == "COMPARE"
                      for i, n in enumerate(names)) for frame in group]
        print("positives correctly classified:", sum(counts[:10]), "false positives:", sum(counts[10:]))
