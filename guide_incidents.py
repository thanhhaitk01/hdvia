"""General guidance for live tour disruptions without destination facts."""
import re
from knowledge_recognition import normalize

RULES = (
    (r"thất lạc (?:một |một vị |1 )?(?:du )?khách|khách (?:bị )?lạc đoàn|khách (?:bị )?đi lạc|không liên lạc được với khách|lạc mất (?:một )?khách|không tìm thấy (?:một )?khách",
     "Kiểm đếm lại đoàn và nhờ một người phụ trách ở lại điểm hẹn cùng đoàn. Gọi riêng cho khách, hỏi mốc dễ nhận biết và thống nhất nơi gặp an toàn. Báo điều hành và bảo vệ tại điểm. Nếu người mất liên lạc là trẻ em, người dễ gặp nguy hiểm hoặc có dấu hiệu bất thường, báo ngay cơ quan chức năng tại chỗ. Khách được nhìn thấy lần cuối ở đâu và lúc nào?"),
    (r"(?:mất|thất lạc|đánh mất|làm rơi) (?:giấy tờ|hộ chiếu|căn cước)",
     "Hỏi khách lần cuối dùng giấy tờ ở đâu, liên hệ bộ phận đồ thất lạc và báo điều hành. Không đăng ảnh giấy tờ lên nhóm công khai. Hỏi cơ quan có thẩm quyền và đơn vị vận chuyển về thủ tục phù hợp trước khi đi tiếp. Khách mất loại giấy tờ nào và sắp đi bằng phương tiện gì?"),
    (r"(?:trễ|lỡ|nhỡ|chậm|hoãn|hủy) chuyến|chuyến (?:bay|tàu|xe) bị (?:trễ|hoãn|hủy)",
     "Kiểm tra lại giờ khởi hành và tình trạng vé với đơn vị vận chuyển. Xác nhận phương án thay thế và chi phí với điều hành trước khi đổi vé. Báo giờ tập trung mới cho đoàn và cập nhật các dịch vụ nối tiếp. Đoàn đã lỡ chuyến hay hãng thông báo đổi giờ?"),
    (r"(?:mất|lạc|thất lạc|bỏ quên) (?:hành lý|va li|vali|ba lô|balo)|hành lý (?:chưa|không) (?:ra|đến|về)(?: băng chuyền)?",
     "Liên hệ quầy hành lý hoặc đơn vị vận chuyển tại nơi phát hiện thất lạc. Giữ thẻ hành lý nếu có, mô tả kiện đồ và xin mã tiếp nhận để theo dõi. Báo điều hành, tránh đăng thông tin cá nhân của khách. Hành lý thất lạc ở sân bay, trên xe hay tại nơi lưu trú?"),
    (r"xe (?:chở )?(?:của )?đoàn(?: (?:ở|tại) (?:\w+ ){1,5}| )(?:bị )?(?:hỏng|chết máy|gặp sự cố)|xe (?:bị )?(?:hỏng|chết máy) (?:giữa|dọc) đường|xe (?:đoàn )?(?:không nổ máy|không khởi động được)",
     "Phối hợp với tài xế bảo đảm an toàn cho đoàn, tránh để khách đứng trên phần đường xe chạy. Xác nhận vị trí và số người, báo điều hành bố trí xe thay thế. Cập nhật lịch với các điểm đón tiếp khi có giờ dự kiến. Đoàn đã ở vị trí an toàn chưa?"),
)


def incident_guidance(query):
    if len(query) > 400:
        return None
    q = normalize(query)
    if not re.search(r"\b(?:xử lý|làm sao|làm gì|phải sao|liên hệ|gọi ai|báo ai|tính sao|xử trí|giúp|thế nào|ra sao)\b", q):
        return None
    if re.search(r"\b(?:không bị|không hề|không mất|không đi lạc|không trễ|không lạc|không hỏng|đã tìm thấy|đã lấy lại|đã gặp lại|không còn|giả sử mất|tránh|đề phòng|phòng ngừa|tai nạn|cấp cứu|bất tỉnh|bị thương|cháy|nguy hiểm|dịch sang|viết truyện)\b", q):
        return None
    hits = [text for pattern,text in RULES if re.search(r"\b(?:"+pattern+r")\b", q)]
    return hits[0] if len(hits) == 1 else None
