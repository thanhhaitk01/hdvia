"""Phase 1: generate a reproducible review queue, never an accuracy claim.

All generated prompts are UNREVIEWED. Reference inputs suggest what to verify,
not what HDVIA must answer. Do not publish these as learned facts.
"""
from collections import Counter
from itertools import combinations, product
from pathlib import Path
import argparse
import hashlib
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from province_data import PROVINCES_CURRENT
from knowledge_recognition import taxonomy, normalize

TARGETS={"recognition":2000,"cognition":2000,"knowledge":2000,"synthesis":1500,
         "guide":1000,"learning":1000,"complex":500}
LABELS={"recognition":"Nhận diện","cognition":"Nhận thức","knowledge":"Tri thức",
        "synthesis":"Tư duy tổng hợp","guide":"Thuyết minh","learning":"Tự học và sửa sai",
        "complex":"Tình huống phức tạp"}

def build():
    provinces=sorted([(str(p["code"]),p["name"]) for p in PROVINCES_CURRENT])
    topics=[(t["id"],t["label"]) for t in taxonomy()]
    units=json.loads((ROOT/"data/warehouse/commune_catalog_2026.json").read_text(encoding="utf-8"))["units"]
    # A pending commune is only a proposal for identity review, never an
    # authoritative mapping. Explicit parent names distinguish homonyms.
    communes=sorted([(str(u["code"]),u["name"],u["province_name"]) for u in units],key=lambda x:hashlib.sha256(x[0].encode()).hexdigest())
    queues={g:[] for g in TARGETS}
    seen=set()
    def add(group,question,subject_ids,topic_ids,reference,scenario):
        qkey=normalize(question)
        if qkey in seen or len(queues[group])>=TARGETS[group]: return
        seen.add(qkey)
        key=json.dumps([group,question,subject_ids,topic_ids],ensure_ascii=False,separators=(",",":"))
        queues[group].append({"case_id":"b3q:"+hashlib.sha256(key.encode()).hexdigest()[:24],
            "group":group,"question":question,"candidate_subject_ids":subject_ids,
            "candidate_topic_ids":topic_ids,"reference_for_review":reference,"scenario":scenario,
            "review_status":"UNREVIEWED","expected":None,"evidence":[],"reviewer":None,
            "eligible_for_accuracy":False})
    for code,name,province in communes:
        add("recognition",f"Xác định đúng đơn vị hành chính {name}, thuộc {province}.",
            ["adm-commune:"+code],["topic:14"],"data/warehouse/commune_catalog_2026.json","ADMIN_IDENTITY")
    # Interleave topics and places so no one province exhausts the quota.
    for template, (tid,label), (code,name) in product(
            ["Giới thiệu {label} của {name}.","Tóm tắt {label} của {name} cho đoàn khách."],topics,provinces):
        add("cognition",template.format(label=label.lower(),name=name),["adm:"+code],[tid],
            "data/knowledge_taxonomy_v3.json; province_data.py","TOPIC_AND_SCOPE")
    for template,(tid,label),(code,name) in product(
            ["{name}: những dữ kiện nào về {label} có nguồn đáng tin cậy?",
             "Nêu các thông tin đã kiểm chứng về {label} của {name}."],topics,provinces):
        add("knowledge",template.format(label=label.lower(),name=name),["adm:"+code],[tid],
            "Cần nguồn chính thức độc lập, thời điểm và phạm vi phù hợp","FACT_CHECK")
    pairs=sorted(combinations(provinces,2),key=lambda pair:hashlib.sha256((pair[0][0]+"|"+pair[1][0]).encode()).hexdigest())
    for (c1,n1),(c2,n2) in pairs:
        for tid,label in topics:
            add("synthesis",f"So sánh {label.lower()} của {n1} và {n2}.",["adm:"+c1,"adm:"+c2],[tid],
                "Cần nguồn độc lập cho từng địa phương và cùng phạm vi đối chiếu","COMPARE")
            if len(queues["synthesis"])>=TARGETS["synthesis"]:break
        if len(queues["synthesis"])>=TARGETS["synthesis"]:break
    for (code,name),(tid,label),minutes,mode in product(
            provinces,[t for t in topics if t[0] in {"topic:09","topic:16","topic:18","topic:20","topic:25","topic:26","topic:27"}],
            [5,15,30],["trên xe","tại điểm"]):
        add("guide",f"Viết bài thuyết minh {minutes} phút {mode} về {label.lower()} của {name}.",
            ["adm:"+code],[tid],"Cần dữ kiện đã kiểm chứng và HDV đọc thử","GUIDE_RUBRIC")
    for (code,name),(tid,label) in product(provinces,topics):
        add("learning",f"Nếu dữ kiện về {label.lower()} của {name} thiếu nguồn hoặc bị thu hồi, hệ thống cần nghiên cứu và kiểm chứng lại như thế nào?",
            ["adm:"+code],[tid],"Cần tình huống kiểm thử mô phỏng độc lập; không thực thi thu thập thật","RESEARCH_REVIEW")
    for (c1,n1),(c2,n2) in pairs:
        add("complex",f"Lập đề cương giới thiệu lịch sử {n1} và ẩm thực {n2}, không đề cập số liệu chưa kiểm chứng.",
            ["adm:"+c1,"adm:"+c2],["topic:09","topic:26"],"Cần kiểm tra chủ đề đúng đối tượng, nguồn và giới hạn","MIXED_SCOPE")
    counts={g:len(q) for g,q in queues.items()}
    if counts!=TARGETS:
        raise ValueError(f"Review queue quota mismatch: {counts}")
    # Round-robin review across groups; no group waits until all others finish.
    bank=[]
    for i in range(max(TARGETS.values())):
        for group in TARGETS:
            if i<len(queues[group]): bank.append(queues[group][i])
    return bank

def report(bank):
    counts=Counter(r["group"] for r in bank)
    return {"scope":"GENERATED_CANDIDATE_REVIEW_QUEUE","total":len(bank),
        "groups":{g:{"label":LABELS[g],"target":n,"generated":counts[g]} for g,n in TARGETS.items()},
        "unique_case_ids":len({r["case_id"] for r in bank}),
        "unique_normalized_questions":len({normalize(r["question"]) for r in bank}),
        "independently_reviewed":0,"accuracy_eligible":0,"accuracy":None,
        "warning":"Template variants are not independent factual observations. All require review before accuracy scoring."}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",default="beta3-question-review-queue.jsonl")
    p.add_argument("--report",default="beta3-question-review-report.json")
    args=p.parse_args()
    bank=build()
    Path(args.output).write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in bank),encoding="utf-8")
    summary=report(bank)
    Path(args.report).write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))
