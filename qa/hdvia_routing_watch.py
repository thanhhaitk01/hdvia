"""Independent routing regression on main. No ledger, customer input or outbound calls."""
import os
import json
from collections import Counter
from qa.project180 import TRACKS
from guide_cycle import places
from guide_language import canonical
from knowledge_recognition import recognize, taxonomy, deep_facets
from selfqa_feedback_loop import offline
geo=list(places())
variants="""{a} có dấu mốc lịch sử nào đáng nhớ?|Kể chuyện xưa ở {a}.|Lịch sử hình thành {a} ra sao?|Biến cố nào làm thay đổi {a}?
Địa hình {a} thế nào?|Vị trí địa lý của {a} có gì hay?|{a} có những dạng địa hình nào?|Giải thích địa lý tự nhiên của {a}.
Văn hóa {a} có gì đặc sắc?|Ở {a} có phong tục nào?|Kể một tập quán tại {a}.|Nếp sống ở {a} có gì hay?
Giới thiệu di tích ở {a}.|{a} có di sản nào?|Di tích lịch sử nào tiêu biểu ở {a}?|Đến {a} nên thăm di tích nào?
{a} có gì ngon?|Đặc sản {a}|Tới {a} ăn chi rứa?|Món nào nên thử khi đến {a}?
Kiến trúc {a} có gì lạ?|Kể về một công trình ở {a}.|Kiểu nhà nào tiêu biểu ở {a}?|Vật liệu kiến trúc tại {a} có gì đặc biệt?
Danh nhân nào quê {a}?|Kể về anh hùng ở {a}.|{a} có nhân vật lịch sử nào?|Ai có công với {a}?
Lễ hội {a} mùa nào?|{a} có hội gì?|Lễ hội truyền thống tại {a} có gì đặc biệt?|Kể về một lễ hội của {a}.
Ở {a} có làng nghề nào?|Nghề truyền thống tại {a} là gì?|Kể chuyện làng nghề ở {a}.|{a} có nghề thủ công gì?
{a} có bao nhiêu xã phường?|Địa giới {a} đã thay đổi thế nào?|Tên cũ của các phường ở {a}?|Tra nghị quyết sắp xếp hành chính tại {a}.
Ở {a} có khu bảo tồn nào?|Hệ động thực vật tại {a} có gì đặc biệt?|Du lịch sinh thái ở {a} cần lưu ý gì?|Nêu một loài bản địa ở {a}.
Tham quan chùa tại {a} cần chú ý gì?|Tín ngưỡng ở {a} có gì đặc biệt?|Kể về một cơ sở tôn giáo ở {a}.|Ở {a} có tục thờ nào?
Dân ca {a} có gì hay?|Kể chuyện dân gian {a}.|Truyền thuyết nào gắn với {a}?|Nghệ thuật biểu diễn tại {a} có gì lạ?
Ngành kinh tế chính của {a}?|Người dân {a} làm nghề gì?|Du lịch ảnh hưởng đến kinh tế {a} thế nào?|Sản vật địa phương của {a} là gì?
So sánh {a} và {b}.|Đối sánh {a} và {b} về văn hóa.|{a} khác {b} thế nào?|Nên chọn {a} hay {b} cho gia đình?
Vì sao địa lý ảnh hưởng ẩm thực {a}?|Khí hậu tác động kiến trúc {a} ra sao?|Liên hệ lịch sử với lễ hội ở {a}.|Vì sao nghề thủ công phát triển ở {a}?
Từ {a} đến {b} đi đường nào?|Lên lịch trình {a} đi {b} trong hai ngày.|{a} cách {b} bao xa?|Đi xe từ {a} sang {b} mất bao lâu?
Mai {a} có mưa không?|Dự báo thời tiết {a} tuần này.|{a} hôm nay có bão không?|Ở {a} trời mưa nên đi đâu?
Giá vé tham quan ở {a} hôm nay?|Ở {a} có điểm nào còn mở cửa?|Tìm nhà hàng cho đoàn ở {a}.|Khách sạn tại {a} còn phòng không?
Khách mất giấy tờ ở {a} thì làm sao?|Đoàn ở {a} bị trễ chuyến, xử lý sao?|Lạc hành lý tại {a} cần liên hệ ai?|Xe đoàn ở {a} bị hỏng thì làm gì?
Thuyết minh trên xe về {a}.|Viết lời chào đoàn đến {a}.|Soạn bài giới thiệu {a} trong một phút.|Thuyết minh tại điểm ở {a} cho trẻ em.
{a} có chi hay rứa?|Đi {a} chơi đâu ta?|Ghé {a} ăn gì cho ngon?|Tui muốn nghe chuyện xưa ở {a}.
Nguồn gốc thông tin lịch sử {a} ở đâu?|Tra cứu cổng thông tin chính thức của {a}.|Cho nguồn về làng nghề {a}.|Dẫn nguồn cho một danh thắng ở {a}.
Cách kiểm tra niên đại công trình ở {a}?|Làm sao kiểm chứng truyền thuyết ở {a}?|Hai nguồn khác nhau về lễ hội ở {a}, xử lý sao?|Kiểm tra thông tin sai về lịch sử {a} thế nào?
Cho ảnh có nguồn về {a}.|Tìm ảnh miễn phí về {a}.|Ảnh nào đúng địa danh {a}?|Có video giới thiệu {a} được phép sử dụng không?""".splitlines()
prefix=['','Cho hỏi, ','Bạn giúp mình nhé. ','Khách hỏi: ','Giải thích giúp tôi. ','Mình dẫn đoàn. ','Tư vấn giúp em. ','HDV ơi, ']
themes=list(taxonomy())+list(deep_facets())
assert len(themes)==306 and len(TRACKS)==25
width=331*34
target=100_000_000
styles=['Giới thiệu {t} ở {a}.','{a} có gì đáng chú ý về {t}?','Nêu một ví dụ về {t} tại {a}.','Khách đến {a} muốn tìm hiểu {t}.','Kể về {t} của {a}.']
ends=['',' Nêu rõ căn cứ.',' Phân biệt dữ kiện với giả thuyết.',' Nói rõ nếu chưa đủ thông tin.',' Liên hệ với trải nghiệm thực tế.',' Giải thích bằng ví dụ.',' Chỉ ra điểm dễ nhầm.',' Phân biệt xưa và nay.',' Cho biết thông tin nào có thể đã thay đổi.',' Có điều gì cần kiểm chứng lại?']
aud=['',' Cho khách lần đầu đến.',' Cho đoàn học sinh.',' Cho hướng dẫn viên mới.',' Cho khách quốc tế.',' Cho gia đình nhiều thế hệ.',' Cho đoàn cựu học sinh.',' Cho khách yêu lịch sử.',' Cho đoàn tham quan ngắn ngày.',' Cho khách thích tìm hiểu địa phương.']
form=['',' Trình bày trong hai câu.',' Soạn lời dẫn trên xe.',' Soạn lời kể tại điểm.',' Nêu ý chính trước.',' Dùng từ dễ hiểu.',' Viết dưới dạng hỏi đáp.',' Tóm tắt trong một phút.',' Chia thành ba ý.',' Tránh thuật ngữ.']
def prompt(k,j,i):
 a,e=geo[i];b,f=geo[(i+1+k%33)%34]
 z,h=divmod(k,5);z,u=divmod(z,8);z,v=divmod(z,10);x,y=divmod(z,10)
 if j<306:
  row=themes[j];label=row['label'].lower()
  if j>=40 and label in ('sự kiện lịch sử','lịch sử cách mạng'):label+=' tiêu biểu'
  q=styles[h].format(t=label,a=a)
  t=row.get('parent_topic_id',row['id'])
 else:
  m=j-306;q=([TRACKS[m][2]]+variants[m].split('|'))[h].format(a=a,b=b)
  t='topic:'+TRACKS[m][1] if TRACKS[m][1] else ''
 return prefix[u]+q+ends[v]+aud[y]+form[x],e,f,t

def audit(k):
    if os.getenv("HDVIA_AUTOMATION_STOP") != "0":
        raise SystemExit("STOP")
    if not 0 <= k < 4000:
        raise ValueError("invalid scenario")
    counts = Counter()
    examples = {}
    with offline():
        for j in range(331):
            for i in range(34):
                q, subject, other, topic = prompt(k, j, i)
                rec = recognize(canonical(q))
                found = {row["entity_id"] for row in rec["entities"]}
                counts["checked"] += 1
                for reason, failed in (
                    ("place", subject not in found or (j in (320, 322) and other not in found)),
                    ("topic", bool(topic) and topic not in rec["topics"]),
                ):
                    if failed:
                        counts[reason] += 1
                        examples.setdefault((reason, j), [reason, j, q, topic])
    return dict(scenario=k, counts=dict(counts), review=list(examples.values()))


if __name__ == "__main__":
    # A rotating, independent sample. Never add retries to the 100M total.
    k = (int(os.environ["GITHUB_RUN_NUMBER"]) - 1) * 137 % 4000
    result = audit(k)
    print(json.dumps(result["counts"]))
    with open("routing-review.json", "w", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False)
