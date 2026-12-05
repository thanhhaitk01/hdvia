"""HDVIA BETA 2.1 Question Brain.

Generates bounded, domain-aware research questions for each tourism entity.
Questions are deterministic, deduplicated and tagged with freshness/priority
signals so the system can continuously discover knowledge gaps without
inventing answers.
"""
from __future__ import annotations
import hashlib, re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
from knowledge_depth_engine import KnowledgeDepthEngine

VERSION = "2.4.2.3"
DOMAINS = {
    "GEOGRAPHY": ["{place} nằm chính xác ở đâu và thuộc đơn vị hành chính nào?", "Các địa danh/POI quan trọng lân cận {place} là gì?"],
    "HISTORY": ["Lịch sử hình thành và các mốc quan trọng của {place} là gì?", "Những nhân vật hoặc sự kiện lịch sử nào gắn với {place}?"],
    "CULTURE": ["Giá trị văn hóa, phong tục hoặc tín ngưỡng đặc trưng tại {place} là gì?", "Điều gì trong văn hóa địa phương tại {place} mà HDV nên giải thích cho du khách?"],
    "ARCHITECTURE": ["Đặc điểm kiến trúc hoặc cảnh quan nổi bật của {place} là gì?", "Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm tại {place}?"],
    "FOOD": ["Đặc sản hoặc món ăn tiêu biểu gắn với {place} là gì?", "Nguồn gốc và cách thưởng thức các món đặc trưng tại {place} như thế nào?"],
    "FESTIVAL": ["Lễ hội hoặc sự kiện văn hóa nào gắn với {place}?", "Tại {place}, thời gian, địa điểm và hoạt động của các sự kiện sắp tới là gì?"],
    "TOURISM": ["Du khách nên tham quan {place} vào thời điểm nào?", "Trải nghiệm nổi bật và cách tham quan hiệu quả tại {place} là gì?"],
    "ROUTE": ["Từ các điểm du lịch phổ biến đến {place} mất bao xa và bao lâu?", "Tại {place}, có tuyến thay thế hoặc phương án di chuyển nào phù hợp khi thời tiết xấu?"],
    "WEATHER": ["Thời tiết hiện tại và dự báo sắp tới ảnh hưởng thế nào đến {place}?", "Rủi ro mưa, bão, gió, nắng nóng hoặc điều kiện bất lợi nào cần lưu ý tại {place}?"],
    "SAFETY": ["Những cảnh báo an toàn nào du khách và HDV cần biết khi đến {place}?", "Tại {place}, có hạn chế, quy định hoặc thay đổi vận hành nào cần kiểm tra trước chuyến đi?"],
    "SERVICE": ["Những dịch vụ thiết yếu quanh {place} là gì và còn hoạt động không?", "Gần {place}, có nhà hàng, lưu trú, mua sắm hoặc dịch vụ hỗ trợ đáng tin cậy nào?"],
    "MEDIA": ["Ảnh đại diện chính xác và cập nhật nhất của {place} là những ảnh nào?", "Trong kho ảnh về {place}, có ảnh nào bị gắn sai địa điểm hoặc thiếu bằng chứng nguồn cần loại bỏ không?"],
    "GUIDE": ["Du khách thường hỏi gì khi đến {place}?", "HDV cần lưu ý những kinh nghiệm thực tế nào khi thuyết minh tại {place}?"],
    "CURRENT": ["Thông tin nào về {place} đã thay đổi gần đây và cần xác minh lại?", "Tại {place}, có điểm mới, dịch vụ mới, quy định mới hoặc thay đổi vận hành nào cần cập nhật?"],
}

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
def qid(entity_id: str, domain: str, question: str) -> str:
    return "q:" + hashlib.sha256(f"{entity_id}|{domain}|{question}".encode("utf-8")).hexdigest()[:20]

def _norm(s: str) -> str: return re.sub(r"\s+", " ", str(s or "").strip().lower())

class QuestionBrain:
    VERSION = VERSION
    def generate(self, entity: Dict[str, Any], *, existing_questions: Iterable[str] = (), domains: Iterable[str] | None = None, limit: int = 80) -> List[Dict[str, Any]]:
        name = str(entity.get("name") or "").strip()
        if not name: return []
        entity_id = str(entity.get("entity_id") or hashlib.sha256(_norm(name).encode()).hexdigest()[:20])
        chosen = list(domains) if domains else list(DOMAINS)
        existing = {_norm(x) for x in existing_questions}
        out=[]
        depth=KnowledgeDepthEngine()
        depth_rows=depth.questions(entity, existing=list(existing), limit=max(1,int(limit)))
        depth_seen=set()
        for row in depth_rows:
            depth_question = str(row.get("question") or "").strip()
            if name and _norm(name) not in _norm(depth_question):
                depth_question = f"{name}: {depth_question}"
            key=_norm(depth_question)
            if not depth_question or key in existing or key in depth_seen: continue
            depth_seen.add(key)
            out.append({**row, "question": depth_question, "question_id": qid(entity_id, row.get("domain","GENERAL"), depth_question), "freshness_need": 0.8 if row.get("domain") in {"CURRENT","EVENT"} else .45, "generated_at": now()})
        for domain in chosen:
            for template in DOMAINS.get(str(domain).upper(), []):
                question = template.replace("{place}", name).replace("Địa điểm này", name).replace("địa điểm này", name)
                if name and _norm(name) not in _norm(question):
                    question = f"{name}: {question}"
                if _norm(question) in existing: continue
                freshness = 1.0 if domain in {"WEATHER","CURRENT","FESTIVAL","SERVICE","ROUTE","SAFETY"} else .35
                out.append({"question_id":qid(entity_id,domain,question),"entity_id":entity_id,"entity":name,"domain":str(domain).upper(),"question":question,"status":"OPEN","freshness_need":freshness,"generated_at":now(),"next_action":"RESEARCH"})
        return out[:max(1,int(limit))]
