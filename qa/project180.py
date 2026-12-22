"""National practice. Only synthetic prompts, never publish or fetch."""
import json
import os
from collections import Counter
from datetime import date
from guide_cycle import places
from conversation_engine import ConversationIntelligenceEngine
from research_brain import ResearchBrain
from selfqa_feedback_loop import offline

BUDGET = 1_000_000_000
# label, expected topic if known, exercise, minimum review requirement
TRACKS = [
("Lịch sử","09","Lịch sử {a} có bước ngoặt nào?","Mốc, nhân vật, hệ quả, sử liệu"),
("Địa lý","01","Địa lý {a} ảnh hưởng ra sao đến giao thông?","Địa hình và tuyến cụ thể"),
("Văn hóa","18","Văn hóa cộng đồng ở {a} thể hiện thế nào?","Chủ thể, bối cảnh, tránh định kiến"),
("Di tích","16","Di tích nào ở {a} đáng giới thiệu?","Tên, niên đại, cấp xếp hạng"),
("Ẩm thực","26","Ẩm thực {a} có món nào từ sản vật địa phương?","Nguyên liệu, dị bản, dị ứng"),
("Kiến trúc","27","Kiến trúc ở {a} thích ứng khí hậu thế nào?","Công trình, vật liệu, bằng chứng"),
("Danh nhân","15","Nhân vật lịch sử nào gắn với {a}?","Phân biệt quê quán và nơi hoạt động"),
("Lễ hội","19","Lễ hội tại {a} diễn ra khi nào?","Lịch âm dương, năm tổ chức"),
("Làng nghề","25","Làng nghề ở {a} còn giữ kỹ thuật gì?","Công đoạn, nghệ nhân, chứng cứ hiện tại"),
("Hành chính","","Đối chiếu địa danh cũ và xã phường mới tại {a}.","Nghị quyết, hiệu lực, không gán sai địa giới"),
("Sinh thái","","Giới thiệu hệ sinh thái và quy tắc bảo tồn ở {a}.","Vùng bảo vệ và nội quy"),
("Tín ngưỡng","","Khách cần lưu ý gì ở cơ sở tín ngưỡng tại {a}?","Xác minh nội quy riêng"),
("Nghệ thuật","","Kể một truyền thuyết hoặc giới thiệu nghệ thuật dân gian tại {a}.","Tách truyền khẩu khỏi sử liệu"),
("Kinh tế","","Sinh kế địa phương ở {a} thay đổi ra sao theo mùa?","Mốc thống kê, giới hạn suy diễn"),
("So sánh","","So sánh {a} và {b} cho đoàn cao tuổi.","Cùng tiêu chí, căn cứ từng nơi"),
("Suy luận nhiều bước","","Từ địa hình và sinh kế {a}, giải thích một tập quán.","Hai dữ kiện có nguồn và mắt xích lập luận"),
("Hành trình","","Từ {a} tới {b} trong nửa ngày có khả thi?","Hỏi điểm cụ thể, phương tiện, giờ nghỉ"),
("Thời tiết","","Ngày mai ở {a} mưa thì đổi lịch thế nào?","Dự báo có giờ, phương án B, thiếu tin phải nói rõ"),
("Dịch vụ","","Giá vé và giờ mở cửa một điểm tại {a} hôm nay?","Thông báo đơn vị quản lý còn hiệu lực"),
("Nghiệp vụ","","Đoàn ở {a} thất lạc một khách, xử lý thế nào?","An toàn, liên hệ có thẩm quyền, bảo mật"),
("Thuyết minh","","Soạn lời dẫn 60 giây trên xe ở {a} cho học sinh.","Dễ hiểu, kiểm từng sự kiện"),
("Ngôn ngữ","","Tui ghé {a} rồi, chừ mưa, đi mô cho tiện?","Hiểu phương ngữ, hỏi lại vị trí"),
("Tìm nguồn","","Tìm văn bản gốc về di sản ở {a}.","Cơ quan, URL gốc, ngày, đoạn chứng minh"),
("Kiểm chứng","","Hai trang ghi khác năm thành lập một di tích ở {a}, tin bên nào?","Phân biệt xây dựng, trùng tu, công nhận"),
("Đa phương tiện","","Ảnh nào minh họa đúng {a} và có thể dùng thương mại?","Đúng địa điểm, tác giả, giấy phép, ghi công"),
]
MODES = ("", " Vì sao? Nêu căn cứ.", " Hãy chỉ ra trường hợp ngoại lệ.",
         " Dữ kiện nào còn thiếu?", " Kiểm tra lại giả định của khách.")
WIDTH = 34 * len(TRACKS)
ROUNDS = 33 * len(MODES)


def cases(k):
    geo = list(places())
    if not 0 <= k < ROUNDS or len(set(x[1] for x in geo)) != 34:
        raise ValueError("round or geography")
    for i, (a, eid) in enumerate(geo):
        b = geo[(i + 1 + k // len(MODES)) % 34][0]
        for j, (label, code, template, rubric) in enumerate(TRACKS):
            if k >= len(MODES) and "{b}" not in template:
                continue
            q = template.format(a=a, b=b) + MODES[k % len(MODES)]
            yield j, a, eid, q, "topic:" + code if code else ""


def run(k, records=(), selected=None):
    if os.getenv("HDVIA_AUTOMATION_STOP") != "0":
        raise SystemExit("STOP")
    from knowledge_claims import claim_source_urls, has_public_evidence
    stats, gaps, detail = Counter(), {}, []
    with offline():
        engine = ConversationIntelligenceEngine()
        for j, a, eid, q, topic in cases(k):
            if selected is not None and eid not in selected:
                continue
            result = engine.answer(q, allow_inline_research=False)
            answer = result.get("answer") or ""
            ev = result.get("knowledge_evidence") or []
            matched = any(x["entity_id"] == eid and x["topic_id"] == topic
                          and x["value"] and x["value"] in answer and has_public_evidence(x)
                          and any(x["knowledge_id"] in v.get("claim_ids", [])
                                  and set(claim_source_urls(x)).intersection(v.get("source_urls", []))
                                  for v in ev) for x in records)
            status = "EMPTY" if not answer.strip() else "TRACE" if matched else "CHECK" if topic else "REVIEW"
            stats[status] += 1
            detail.append([a, TRACKS[j][0], q, TRACKS[j][3], status])
            if topic and not matched:
                gaps[eid, topic] = dict(question=q, entity_id=eid, topic_id=topic,
                                        entity=a, domain="DESTINATION", publication_authorized=False)
        plans = ResearchBrain().plan(gaps.values(), max_tasks=len(gaps)) if gaps else []
    print(json.dumps(dict(round=k, attempts=len(detail), planned=len(plans), **stats)))
    if plans:
        start = date.today().toordinal() * 17 % len(plans)
        print("PROJECT180_GAPS=" + json.dumps([[v["entity"], v["topic_id"]] for v in
              (plans[start:] + plans[:start])[:17]], ensure_ascii=False))
    return detail


if __name__ == "__main__":
    day = date.today().toordinal()
    pair = {eid for i, (_, eid) in enumerate(places()) if i % 17 == day % 17}
    run(day % len(MODES), selected=pair)
    run(len(MODES) + day % (ROUNDS - len(MODES)))
