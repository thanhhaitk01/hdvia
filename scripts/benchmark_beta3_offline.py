"""Offline performance baseline, not a live HTTP/provider load test."""
import argparse
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
for key in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
    os.environ[key]="0"

from conversation_engine import ConversationIntelligenceEngine

CASES=(
    ("knowledge","Lịch sử Huế"),
    ("knowledge","Giới thiệu cuộc đời và sự nghiệp Nguyễn Du"),
    ("knowledge","Địa điểm Hội An nằm chính xác ở đâu và thuộc đơn vị hành chính nào?"),
    ("synthesis","Giới thiệu lịch sử và văn hóa Huế cho hướng dẫn viên du lịch."),
    ("synthesis","So sánh lịch sử Huế và Hội An"),
    ("guide","Hãy viết bài thuyết minh 5 phút về phố cổ Hội An."),
    ("guide","Viết bài thuyết minh lịch sử Huế trên xe"),
)
TARGET_MS={"knowledge":1000,"synthesis":3000,"guide":15000}

def metrics(samples):
    ordered=sorted(samples)
    return {"samples":len(ordered),"p50_ms":round(statistics.median(ordered),3),
            "p95_ms":round(ordered[math.ceil(.95*len(ordered))-1],3),
            "max_ms":round(ordered[-1],3)}

def run(repeats=20):
    if not 1<=repeats<=100:
        raise ValueError("repeats must be between 1 and 100")
    start=time.perf_counter()
    engine=ConversationIntelligenceEngine()
    startup_ms=(time.perf_counter()-start)*1000
    cold=[]; warm=[]; groups={}
    for category,question in CASES:
        start=time.perf_counter()
        result=engine.answer(question)
        duration=(time.perf_counter()-start)*1000
        if not result.get("answer"):
            raise AssertionError("empty benchmark answer: "+question)
        cold.append({"category":category,"question":question,"first_pass_ms":round(duration,3),"status":result.get("data_status")})
    for _ in range(repeats):
        for category,question in CASES:
            start=time.perf_counter()
            result=engine.answer(question)
            duration=(time.perf_counter()-start)*1000
            if not result.get("answer"):
                raise AssertionError("empty benchmark answer: "+question)
            warm.append(duration);groups.setdefault(category,[]).append(duration)
    measured={category:{**metrics(values),"target_p95_ms":TARGET_MS[category],
                         "within_target":metrics(values)["p95_ms"]<=TARGET_MS[category]} for category,values in groups.items()}
    return {"scope":"OFFLINE_CONVERSATION_ENGINE_ONLY","startup_ms":round(startup_ms,3),
            "first_pass":cold,"warm":metrics(warm),"categories":measured,
            "production_ready":False,"limitations":["No HTTP, live providers, concurrency, mobile rendering or cold serverless process measurements",
            "First pass uses one engine; later questions may benefit from earlier initialization",
            "Latency alone does not certify knowledge coverage or narration quality"]}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--repeats",type=int,default=20)
    args=parser.parse_args()
    print(json.dumps(run(args.repeats),ensure_ascii=False,indent=2))
