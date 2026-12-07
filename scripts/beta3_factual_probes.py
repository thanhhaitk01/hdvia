"""Supplemental source-derived factual answer probes, outside the 10k queue.
The expected concepts were authored from primary UNESCO descriptions and frozen
before executing these prompts. Sources may overlap training/reference inputs.
Keyword checks are diagnostic, not independent human acceptance or semantic proof.
"""
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import normalize

REFERENCES={
 "hoi-an":"https://whc.unesco.org/en/list/948/",
 "my-son":"https://whc.unesco.org/en/list/949/",
 "hue":"https://whc.unesco.org/en/list/678/",
 "trang-an":"https://whc.unesco.org/en/list/1438/",
}
# Each group requires at least one alternative, all groups must be present.
# Source-based facts, not a copy of the engine's output.
CASES=[
 {"id":"heritage:01","source":"hoi-an","question":"Hãy trình bày lịch sử phố cổ Hội An.","expected":"Thương cảng phát triển từ thế kỷ 15 đến 19.","required":[["thương cảng","cảng thương mại"],["xv","15"],["xix","19"]]},
 {"id":"heritage:02","source":"hoi-an","question":"Giới thiệu kiến trúc phố cổ Hội An.","expected":"Kiến trúc có kết cấu gỗ và mái ngói.","required":[["gỗ"],["ngói"]]},
 {"id":"heritage:03","source":"hoi-an","question":"Nêu các ảnh hưởng văn hóa tạo nên bản sắc phố cổ Hội An.","expected":"Ảnh hưởng bản địa, Trung Hoa và Nhật Bản.","required":[["bản địa","địa phương"],["hoa","trung quốc"],["nhật"]]},
 {"id":"heritage:04","source":"my-son","question":"Trình bày lịch sử Thánh địa Mỹ Sơn.","expected":"Gắn với vương quốc Chăm Pa và các đền tháp.","required":[["chăm pa","champa"],["đền tháp","tháp đền"]]},
 {"id":"heritage:05","source":"my-son","question":"Giới thiệu tín ngưỡng ở Thánh địa Mỹ Sơn.","expected":"Ấn Độ giáo, thờ Shiva.","required":[["hindu","ấn độ giáo"],["shiva","si va"]]},
 {"id":"heritage:06","source":"hue","question":"Giới thiệu lịch sử Huế.","expected":"Kinh đô năm 1802; triều Nguyễn đến 1945.","required":[["kinh đô"],["1802"],["1945"]]},
 {"id":"heritage:07","source":"hue","question":"Giới thiệu lịch sử nhà Nguyễn.","expected":"Triều đại quân chủ cuối cùng, 1802–1945.","required":[["cuối cùng"],["1802"],["1945"]]},
 {"id":"heritage:08","source":"trang-an","question":"Trình bày địa hình và địa chất Tràng An.","expected":"Địa hình karst đá vôi với hang và thung lũng hoặc vùng trũng.","required":[["đá vôi"],["karst"],["hang"],["thung lũng","vùng trũng"]]},
 {"id":"heritage:09","source":"trang-an","question":"Trình bày lịch sử Tràng An.","expected":"Dấu tích con người trên 30.000 năm.","required":[["30 000","30000","30 nghìn","ba vạn"],["con người","cư dân"]]},
 {"id":"heritage:10","source":"hue","question":"Huế trở thành kinh đô vào năm nào?","expected":"1802.","required":[["1802"]]},
]

def marker_check(answer,required):
    q=" "+normalize(answer)+" "
    return [alts for alts in required if not any(" "+normalize(t)+" " in q for t in alts)]

def run(engine=None):
    disabled={k:"0" for k in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH")}
    def no_network(*a,**k): raise OSError("offline QA")
    rows=[]
    with patch.dict(os.environ,disabled),patch("socket.socket.connect",no_network),patch("socket.socket.connect_ex",no_network),patch("socket.getaddrinfo",no_network):
        engine=engine or ConversationIntelligenceEngine()
        for c in CASES:
            row={**c,"source_url":REFERENCES[c["source"]],"reference_review":"SOURCE_CHECKED_HUMAN_ACCEPTANCE_PENDING"}
            try:
                r=engine.answer(c["question"])
                answer=str(r.get("answer") or "").strip()
                missing=marker_check(answer,c["required"])
                status=str(r.get("data_status") or "UNSPECIFIED")
                diagnostic="EMPTY_OR_FAILED" if not r.get("ok") or not answer else "MARKERS_MISSING" if missing else "MARKERS_PRESENT"
                row.update(answer=answer,data_status=status,missing_markers=missing,diagnostic=diagnostic)
            except Exception as exc:
                row.update(diagnostic="ERROR",error_type=type(exc).__name__)
            rows.append(row)
    return {"scope":"SOURCE_DERIVED_FACTUAL_MARKER_PROBES","total":len(rows),
            "counts":dict(Counter(r["diagnostic"] for r in rows)),"results":rows,
            "failure_examples":[{k:r.get(k) for k in ("id","question","expected","answer","data_status","missing_markers","diagnostic")} for r in rows if r["diagnostic"]!="MARKERS_PRESENT"],
            "official_accuracy":None,"independent_human_reviewed":0,
            "limitations":["Source-derived expected concepts; source overlap with HDVIA seed is possible.",
                           "Marker presence cannot exclude contradictory or additional false statements.",
                           "Only supplemental probes; no changes to the 10000-case corpus or score."]}

if __name__=="__main__":
    result=run()
    Path("beta3-factual-probes.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False,indent=2))
