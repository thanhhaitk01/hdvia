"""Evidence-neutral structure policy for Vietnamese tourism narration.

These rules arrange already selected facts; they neither discover facts nor
certify a route, an observation, a causal relationship or literary quality.
"""
import re
import unicodedata

VERSION = "1.0-structure"

COACH_ORDER = ("overview", "topic:01", "topic:02", "topic:03", "topic:04",
               "topic:05", "topic:06", "topic:08", "topic:10", "topic:09",
               "topic:15", "topic:17", "topic:18", "topic:19", "topic:20",
               "topic:24", "topic:25", "topic:26", "topic:28", "topic:29",
               "topic:30", "topic:16", "topic:27", "topic:36", "topic:40")
SITE_ORDER = ("overview", "topic:10", "topic:09", "topic:11", "topic:12",
              "topic:16", "topic:27", "topic:21", "topic:22", "topic:15",
              "topic:18", "topic:20", "topic:24", "topic:25", "topic:19",
              "topic:26", "topic:01", "topic:02", "topic:08", "topic:36",
              "topic:40")

COACH_TRANSITIONS = {
    "topic:01": "Trước hết, chúng ta cùng hình dung về không gian địa lý của vùng đất được giới thiệu.",
    "topic:09": "Câu chuyện lịch sử là một phương diện đáng tìm hiểu của vùng đất này.",
    "topic:17": "Một góc nhìn khác là đời sống của con người nơi đây.",
    "topic:18": "Bây giờ, chúng ta cùng tìm hiểu bản sắc văn hóa.",
    "topic:25": "Câu chuyện về nghề truyền thống cũng là một hướng tìm hiểu.",
    "topic:26": "Ẩm thực mở ra một góc nhìn khác về vùng đất được giới thiệu.",
    "topic:28": "Hãy dành ít phút tìm hiểu phương diện kinh tế.",
    "topic:36": "Chúng ta cùng tìm hiểu những điểm tham quan được ghi nhận.",
    "topic:40": "Tiếp theo là những trải nghiệm du lịch được ghi nhận trong tư liệu.",
}
SITE_TRANSITIONS = {
    "topic:09": "Để hiểu chủ đề sâu hơn, chúng ta cùng nhìn lại bối cảnh lịch sử.",
    "topic:16": "Hãy chuyển sự chú ý sang những giá trị di sản đã được ghi nhận.",
    "topic:27": "Một hướng tìm hiểu là chú ý đến các đặc điểm kiến trúc được mô tả.",
    "topic:20": "Tiếp theo, chúng ta cùng tìm hiểu ý nghĩa tín ngưỡng.",
    "topic:22": "Hãy cùng xem xét phương diện nghệ thuật.",
    "topic:36": "Sau đây là những nội dung có thể tìm hiểu thêm khi tham quan.",
}
LEGEND_TRANSITION = "Phần sau thuộc phạm vi truyền thuyết hoặc giai thoại, cần phân biệt với sự kiện lịch sử đã được xác minh."

def guide_output_format(query):
    """Only explicit article-form requests override ordinary spoken scripts."""
    q = unicodedata.normalize("NFC", str(query or "")).casefold()
    q = " ".join(q.split())
    return "ARTICLE" if re.search(
        r"\b(?:bài viết thuyết minh|bài thuyết minh dạng bài viết|thuyết minh theo văn phong viết)\b", q
    ) else "SPOKEN"

def guide_topic_order(mode, default_order):
    if mode == "ON_COACH":
        return COACH_ORDER
    if mode == "ON_SITE":
        return SITE_ORDER
    return tuple(default_order)

def guide_default_facets(mode):
    """Only for explicitly broad geographic narration; never replace named facets."""
    if mode == "ON_COACH":
        return ("overview", "topic:01", "topic:09", "topic:17", "topic:18",
                "topic:25", "topic:26", "topic:28", "topic:36")
    if mode == "ON_SITE":
        return ("overview", "topic:10", "topic:09", "topic:16", "topic:27",
                "topic:18", "topic:20", "topic:36")
    return ("overview", "topic:09", "topic:18")

def guide_topic_rank(facet, order):
    # Keep deep facets with their own parent; never use this for retrieval.
    if facet in order:
        return order.index(facet)
    base = facet.split("/", 1)[0]
    return order.index(base) if base in order else len(order)

def guide_transition(facet, label, mode, output_format, default_transitions):
    if output_format == "ARTICLE":
        return label + ":"
    base = facet.split("/", 1)[0]
    if base == "topic:24":
        return LEGEND_TRANSITION
    table = COACH_TRANSITIONS if mode == "ON_COACH" else SITE_TRANSITIONS if mode == "ON_SITE" else {}
    return table.get(base, default_transitions.get(base, "Tiếp theo, chúng ta tìm hiểu về " + label.lower() + "."))

def guide_structure_instructions(mode, output_format):
    common = ("Chỉ sáng tạo cách kể, không sáng tạo dữ kiện; không tự thêm giai thoại, lời trích, "
              "quan hệ nguyên nhân, thứ tự tuyến, hiện vật đang trưng bày hoặc vị trí hiện tại. "
              "Đặt câu đúng ngữ pháp, mỗi đoạn có một ý chính, chuyển ý theo nội dung, tránh lặp, "
              "không thổi phồng và không kéo dài khi thiếu tư liệu. ")
    if output_format == "ARTICLE":
        medium = "Viết theo văn phong bài viết: tiêu đề, mở bài, các đoạn theo chủ đề, kết luận; không dùng lời chào của HDV. "
    else:
        medium = "Viết theo văn phong nói, có mở đầu, chuyển ý, điểm nhấn và lời kết; câu dài ngắn linh hoạt, dễ đọc thành tiếng. "
    if mode == "ON_COACH":
        scope = "Giới thiệu khái quát: địa lý, lịch sử, con người, văn hóa, làng nghề, ẩm thực, kinh tế, du lịch; chỉ dẫn tới điểm tiếp theo nếu tuyến đã được xác minh. "
    elif mode == "ON_SITE":
        scope = "Thuyết minh tại điểm: bối cảnh, diễn biến, kiến trúc, di sản, nghệ thuật, biểu tượng và giá trị; chỉ hướng khách quan sát chi tiết đã có dữ kiện xác nhận. "
    else:
        scope = "Chọn bố cục theo chủ đề thực tế được yêu cầu. "
    return common + medium + scope
