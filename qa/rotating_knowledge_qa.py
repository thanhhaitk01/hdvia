"""Distinct rotating evaluation set; baseline remains unchanged.

Finite deterministic disjoint batches per unchanged pool. Rotate by workflow
run number, not commit hash; retries intentionally reproduce the same set.
Offline quality diagnostics, not live-provider or formal release acceptance.
"""
import hashlib,json,os
from collections import Counter,defaultdict
from pathlib import Path
from knowledge_recognition import normalize
from province_data import PROVINCES_CURRENT
from coverage_registry import RECOGNIZED_PLACES

SIZE=300
BASELINE_NAMES=("Đà Nẵng","Hội An","Huế","Hà Nội","Hạ Long","Đà Lạt","Thành phố Hồ Chí Minh","Quảng Ngãi")
TEMPLATES=(
 ("HISTORY","{name} đã trải qua những giai đoạn lịch sử nào và ý nghĩa của từng giai đoạn là gì?"),
 ("HISTORY","Những biến đổi lịch sử nào giúp giải thích diện mạo của {name}?"),
 ("HISTORY","Ở {name}, có những mốc lịch sử nào cần trình bày theo trình tự thời gian?"),
 ("GEOGRAPHY","Vị trí địa lý và đặc điểm tự nhiên của {name} có gì đáng chú ý?"),
 ("GEOGRAPHY","Địa hình và vị trí của {name} ảnh hưởng thế nào đến việc tham quan?"),
 ("CULTURE","Những phong tục nào thể hiện bản sắc văn hóa của {name}?"),
 ("CULTURE","Giải thích giá trị của các nghề truyền thống tại {name}."),
 ("CULTURE","Điều gì làm nên nét văn hóa riêng của {name}?"),
 ("FOOD","Các món ăn đặc trưng ở {name} gắn với đời sống địa phương như thế nào?"),
 ("FOOD","Khi giới thiệu ẩm thực {name}, cần phân biệt đặc sản nào và nguồn gốc ra sao?"),
 ("RELIGION","Tín ngưỡng và không gian thờ tự ở {name} có những đặc điểm gì?"),
 ("ARCHITECTURE","Những đặc trưng kiến trúc của {name} phản ánh văn hóa địa phương ra sao?"),
 ("FESTIVAL","Nguồn gốc và ý nghĩa của các lễ hội truyền thống tại {name} là gì?"),
 ("FESTIVAL","Những nghi lễ nào thường có trong các lễ hội truyền thống ở {name}?"),
 ("PEOPLE","Những nhân vật lịch sử nào có mối liên hệ được ghi nhận với {name}?"),
 ("TOURISM","Nên giới thiệu những trải nghiệm tiêu biểu nào khi tham quan {name}?"),
 ("DESTINATION","Giới thiệu chi tiết về {name}, chú trọng lịch sử, văn hóa và du lịch."),
 ("GUIDE","Soạn lời thuyết minh ngắn về {name} cho đoàn khách lần đầu đến."),
 ("NATURE","Thiên nhiên và hệ sinh thái tại {name} có những nét đặc trưng gì?"),
 ("MEDIA","Làm sao xác định hình ảnh đại diện đúng đối tượng {name}?"),
 ("SERVICE","Những dịch vụ lưu trú và nhà hàng nào tại {name} cần xác minh trước khi đặt?"),
 ("SAFETY","Khi chuẩn bị tour đến {name}, cần kiểm tra cảnh báo an toàn từ đâu?"),
 ("CURRENT","Thông tin du lịch nào tại {name} cần cập nhật ở thời điểm hỏi?"),
 ("EVENT","Các sự kiện du lịch sắp tới tại {name} đã được công bố thế nào?"),
)

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def legacy_pool():
    # Use catalog names as question subjects only; recognition is itself
    # evaluated, and catalog membership is not proof of a factual answer.
    names={normalize(p["name"]):p["name"] for p in PROVINCES_CURRENT}
    for row in RECOGNIZED_PLACES.values():
        if row.get("catalog") and isinstance(row.get("name"),str) and row["name"].strip():
            names.setdefault(normalize(row["name"]),row["name"])
    from question_brain import QuestionBrain
    baseline=set()
    for i,name in enumerate(BASELINE_NAMES):
        for q in QuestionBrain().generate({"name":name},limit=38 if i<4 else 37):
            baseline.add(normalize(q["question"]))
    groups=defaultdict(list);seen=set()
    for name in sorted(names.values(),key=normalize):
        for domain,template in TEMPLATES:
            q=template.format(name=name);key=normalize(q)
            if key in seen or key in baseline:continue
            seen.add(key)
            groups[domain].append({"question":q,"domain":domain,"subject":name,"case_id":digest(key)[:24]})
    # Interleave domains so one block is not dominated by a single subject type.
    for rows in groups.values():
        rows.sort(key=lambda x:x["case_id"])
    output=[]
    while any(groups.values()):
        for key in sorted(groups):
            if groups[key]:output.append(groups[key].pop())
    return output


# Reviewed editorial priorities for the QA design, not facts or permission
# to collect a publisher's content. Keep source dates and scope visible.
PRIORITY_REVIEW={
    "reviewed_on":"2026-12-12",
    "reference_urls":[
        "https://vietnamtourism.gov.vn/post/68600",
        "https://vietnamtourism.gov.vn/post/67425",
        "https://vietnamtourism.gov.vn/post/68858",
        "https://vietnamtourism.gov.vn/post/68602",
        "https://vietnamtourism.gov.vn/statistic/international",
        "https://vietnamtourism.gov.vn/post/65966"
    ],
    "purpose":"QA topic selection only; no claim of live ingestion or confirmed policy details."
}
LOCAL_SCENARIOS=(
 ("HISTORY","history","{name} đã trải qua những giai đoạn lịch sử nào cần giải thích cho du khách?"),
 ("GEOGRAPHY","geography","Đặc điểm địa lý và sự phân bố các điểm tham quan tại {name} ảnh hưởng thế nào đến cách bố trí tour?"),
 ("CULTURE","heritage","Giải thích giá trị di sản và phong tục của {name}, phân biệt dữ kiện lịch sử với truyền thuyết."),
 ("FOOD","local_products","Ẩm thực {name} phản ánh điều kiện tự nhiên và đời sống cư dân như thế nào?"),
 ("FESTIVAL","festival_tradition","Các lễ hội truyền thống ở {name} có ngày lệ và nghi thức thường kỳ nào?"),
 ("EVENT","event_update","Tại {name}, các sự kiện du lịch sắp tới nào đã được công bố, thời điểm cập nhật là khi nào?"),
 ("SAFETY","disaster_alert","Trước chuyến đi đến {name}, cần kiểm tra những cảnh báo thiên tai chính thức nào còn hiệu lực?"),
 ("SERVICE","service_update","Các dịch vụ lưu trú và nhà hàng tại {name} cần kiểm tra tình trạng hoạt động, giá và thời hạn áp dụng như thế nào?"),
 ("PEOPLE","history_people","Những danh nhân nào thực sự có liên hệ với {name}, liên hệ đó là quê quán, nơi hoạt động hay nơi tưởng niệm?"),
 ("RELIGION","belief","Tín ngưỡng và nghi lễ ở {name} cần được giải thích thế nào để du khách tôn trọng cộng đồng địa phương?"),
 ("ARCHITECTURE","architecture","Các công trình kiến trúc tại {name} phản ánh từng giai đoạn lịch sử như thế nào?"),
 ("NATURE","conservation","Giá trị thiên nhiên tại {name} gắn với việc bảo tồn và tham quan có trách nhiệm ra sao?"),
 ("TOURISM","accessible_tourism","Khi xây tour nhẹ nhàng cho khách cao tuổi ở {name}, nên xác minh những điểm tham quan và dịch vụ tiếp cận nào?"),
 ("GUIDE","interpretation","Soạn lời thuyết minh ngắn về {name} cho khách lần đầu đến, tách sự kiện có căn cứ khỏi giai thoại."),
 ("MEDIA","image_identity","Cần xác minh địa danh, vị trí, nội dung thực tế và quyền sử dụng của ảnh đại diện {name} như thế nào?"),
 ("CURRENT","admin_changes","Địa danh và thông tin hành chính nào của {name} cần đối chiếu theo thời điểm hiện hành để tránh nhầm phạm vi?"),
 ("HISTORY","causal_reasoning","Những biến đổi lịch sử nào giải thích sự phát triển văn hóa và du lịch tại {name}?"),
 ("CULTURE","community_tourism","Làng nghề và tri thức bản địa nào ở {name} có thể giới thiệu trong du lịch cộng đồng mà vẫn tôn trọng người dân?"),
 ("FOOD","food_origin","Phân biệt nguồn gốc món ăn truyền thống tại {name} với những món chỉ đang được bán phổ biến."),
 ("TOURISM","green_tourism","Những trải nghiệm du lịch xanh nào tại {name} phù hợp với việc giảm rác và bảo vệ di sản?"),
 ("SAFETY","route_disruption","Nếu có thông báo chính thức về gián đoạn tuyến tham quan tại {name}, cần xác minh phạm vi và chọn phương án thay thế ra sao?"),
 ("SERVICE","accessibility","Khi đặt dịch vụ tại {name} cho khách hạn chế vận động, cần kiểm tra lối tiếp cận, nhà vệ sinh và hỗ trợ tại chỗ như thế nào?"),
 ("CURRENT","operator_notices","Giá vé và giờ mở cửa các điểm tham quan ở {name} cần kiểm tra nguồn công bố, mùa và ngày hiệu lực ra sao?"),
 ("GUIDE","cross_cultural","HDV cần điều chỉnh cách thuyết minh về {name} như thế nào cho khách quốc tế lần đầu tới Việt Nam?"),
 ("GEOGRAPHY","transport_scope","Cần phân biệt trung tâm hành chính, đô thị và điểm tham quan thuộc {name} như thế nào khi lập hành trình?"),
 ("HISTORY","chronology","Trình bày theo trình tự các mốc hình thành của {name}, chỉ rõ những giai đoạn còn thiếu căn cứ."),
 ("FESTIVAL","festival_outcome","Khi một lễ hội tại {name} đã kết thúc, cần đối chiếu chương trình công bố với kết quả thực tế như thế nào?"),
 ("TOURISM","rural_tourism","Đề xuất hướng trải nghiệm văn hóa nông thôn và sản phẩm địa phương ở {name}, phân biệt nơi đã hoạt động với nơi mới dự kiến."),
 ("SERVICE","service_disruption","Nếu cơ sở dịch vụ đã đặt tại {name} ngừng hoạt động, HDV cần kiểm tra và chuẩn bị lựa chọn thay thế theo tiêu chí nào?"),
 ("DESTINATION","integrated_knowledge","Giới thiệu chi tiết {name} theo địa lý, lịch sử, con người, văn hóa và trải nghiệm du lịch, nêu rõ dữ kiện còn thiếu."),
 ("MEDIA","similar_names","Nếu có ảnh gắn tên {name} nhưng chưa rõ đối tượng cụ thể, cần xử lý thế nào để không gắn nhầm địa điểm?"),
 ("SAFETY","historical_risk","Khi thời tiết bất lợi tại {name}, HDV nên phân biệt sự cố lịch sử, dự báo hiện hành và cảnh báo chính thức thế nào?")
)
NATIONAL_TOPICS=(
 ("CURRENT","tourism_statistics","thống kê khách du lịch quốc tế và nội địa đến Việt Nam","mốc thời gian, đơn vị thống kê và phạm vi"),
 ("CURRENT","entry_policy","thông tin thị thực và điều kiện nhập cảnh Việt Nam","quốc tịch, thời hạn và nguồn chính thức đang có hiệu lực"),
 ("TOURISM","green_tourism","sản phẩm du lịch xanh và bảo tồn thiên nhiên ở Việt Nam","điều kiện thực tế và tiêu chí bền vững"),
 ("CULTURE","community_tourism","du lịch cộng đồng, làng nghề và sản phẩm OCOP ở Việt Nam","vai trò của cộng đồng, nguồn gốc và lợi ích địa phương"),
 ("EVENT","event_discovery","sự kiện văn hóa và du lịch mới được công bố ở Việt Nam","đúng năm, ban tổ chức, lịch dự kiến và thay đổi"),
 ("SERVICE","digital_services","thông tin dịch vụ và nền tảng số phục vụ du khách ở Việt Nam","tình trạng vận hành, khả năng tiếp cận và quyền riêng tư"),
 ("SAFETY","travel_safety","cảnh báo thiên tai và an toàn du lịch ở Việt Nam","nguồn chính thức, phạm vi ảnh hưởng và thời hạn hiệu lực")
)
AUDIENCES=(
 "đoàn khách nội địa đi nhiều tỉnh",
 "đoàn khách quốc tế lần đầu đến Việt Nam",
 "đoàn khách gia đình nhiều thế hệ",
 "đoàn khách cao tuổi cần lịch trình nhẹ nhàng"
)
ANGLES=(
 "Cần tìm những thông tin nào về {topic} khi chuẩn bị phục vụ {audience}, chú trọng {criteria}?",
 "Làm thế nào phân biệt thông tin đã kiểm chứng và thông tin cần cập nhật về {topic} để tư vấn cho {audience}, nhất là {criteria}?",
 "Khi hai nguồn đưa thông tin khác nhau về {topic}, HDV phục vụ {audience} nên đối chiếu {criteria} như thế nào?",
 "HDV nên trình bày và vận dụng thông tin về {topic} cho {audience} ra sao, đồng thời chỉ rõ giới hạn của dữ liệu về {criteria}?"
)

def national_pool():
    # 4 disjoint batches: 8 unique practical questions per province plus 28
    # national questions. Geographic coverage is guaranteed per batch.
    provinces=sorted(PROVINCES_CURRENT,key=lambda p:str(p["code"]))
    if len(provinces)!=34 or len({str(p["code"]) for p in provinces})!=34:
        raise ValueError("Review administrative inventory before national QA")
    if len(LOCAL_SCENARIOS)!=32:
        raise ValueError("Expected 32 distinct local scenarios")
    previous={normalize(r["question"]) for r in legacy_pool()}
    seen=set(previous)
    out=[]
    for block,audience in enumerate(AUDIENCES):
        batch=[]
        def add(q,domain,subject,theme,province_code=None):
            key=normalize(q)
            if key in seen:raise ValueError("Duplicate question across evaluation sets")
            seen.add(key)
            batch.append({"question":q,"domain":domain,"subject":subject,
                          "case_id":digest(key)[:24],"theme":theme,
                          "scope":"PROVINCE" if province_code else "NATIONAL",
                          "province_code":province_code})
        for offset,p in enumerate(provinces):
            for i in range(8):
                domain,theme,template=LOCAL_SCENARIOS[(offset+8*block+i)%32]
                add(template.format(name=p["name"]),domain,p["name"],theme,str(p["code"]))
        for domain,theme,topic,criteria in NATIONAL_TOPICS:
            for angle in ANGLES:
                add(angle.format(topic=topic,criteria=criteria,audience=audience),
                    domain,"Việt Nam",theme)
        if len(batch)!=SIZE:
            raise ValueError("Incomplete national evaluation batch")
        # Stable ordering, no change to disjoint membership.
        out.extend(sorted(batch,key=lambda r:r["case_id"]))
    return out

def pool():
    from qa.persona_question_bank import build
    previous={normalize(r["question"]) for r in legacy_pool()+national_pool()}
    return build(PROVINCES_CURRENT,previous,normalize,digest)


def select(rows,run_number):
    if type(run_number)!=int or run_number<1:
        raise ValueError("Invalid run number")
    blocks=len(rows)//SIZE
    if blocks<2:raise ValueError("Need at least 600 distinct questions")
    if len({normalize(r["question"]) for r in rows})!=len(rows):
        raise ValueError("Duplicate question pool")
    idx=(run_number-1)%blocks
    return rows[idx*SIZE:(idx+1)*SIZE],{"pool_sha256":digest(rows),"pool_size":len(rows),
        "full_batches":blocks,"batch_index":idx,"rotation_epoch":(run_number-1)//blocks,
        "run_number":run_number,"unused_tail":len(rows)%SIZE}

def main():
    from conversation_engine import ConversationIntelligenceEngine
    from self_qa_loop import evaluate_case
    from selfqa_feedback_loop import offline
    rows,rotation=select(pool(),int(os.environ["GITHUB_RUN_NUMBER"]))
    results=[]
    with offline():
        engine=ConversationIntelligenceEngine()
        for case in rows:
            try:
                result=engine.answer(case["question"],allow_inline_research=False)
                evaluation=evaluate_case(case["question"],case["domain"],result)
                results.append({**case,"answer":result.get("answer"),"status":result.get("data_status"),
                   "intent":result.get("intent"),"ok":evaluation["ok"],"failures":evaluation["failures"],
                   "evidence_count":len(result.get("knowledge_evidence") or []),
                   "lifecycle":(result.get("query_contract") or {}).get("knowledge_lifecycle")})
            except Exception as exc:
                results.append({**case,"ok":False,"status":"ERROR","failures":[type(exc).__name__]})
    report={"target_sha":os.environ["SELFQA_TARGET_SHA"],"policy":"ROTATING_OFFLINE_DIAGNOSTIC_ONLY",
            **rotation,"evaluated":len(results),"passed_contract":sum(r["ok"] for r in results),
            "domain_counts":dict(Counter(r["domain"] for r in results)),
            "status_counts":dict(Counter(str(r["status"]) for r in results)),
            "subject_count":len({r["subject"] for r in results}),
            "province_count":len({r["province_code"] for r in results if r.get("province_code")}),
            "national_cases":sum(r.get("scope")=="NATIONAL" for r in results),
            "theme_counts":dict(Counter(r.get("theme","unspecified") for r in results)),
            "priority_review":PRIORITY_REVIEW,
            "role_results":{role:{"evaluated":sum(r["role"]==role for r in results),
                      "passed_contract":sum(r["role"]==role and r["ok"] for r in results),
                      "status_counts":dict(Counter(str(r["status"]) for r in results if r["role"]==role))}
                      for role in ("GUIDE","TRAVELER")},
            "human_review":"REQUIRED","live_source_acceptance":False,"publication_authorized":False,"results":results}
    from qa.persona_question_bank import context_trials
    with offline():
        report["context_trials"]=context_trials(engine,rotation["batch_index"])
    out=Path("qa-results/rotating-knowledge-qa.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("ROTATING_KNOWLEDGE_QA "+json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False))

if __name__=="__main__":
    main()
