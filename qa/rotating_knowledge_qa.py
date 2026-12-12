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

def pool():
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
            "human_review":"REQUIRED","live_source_acceptance":False,"publication_authorized":False,"results":results}
    out=Path("qa-results/rotating-knowledge-qa.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("ROTATING_KNOWLEDGE_QA "+json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False))

if __name__=="__main__":
    main()
