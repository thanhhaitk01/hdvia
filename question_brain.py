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
    "GEOGRAPHY": ["Địa điểm này nằm chính xác ở đâu và thuộc đơn vị hành chính nào?", "Các địa danh/POI quan trọng lân cận là gì?"],
    "HISTORY": ["Lịch sử hình thành và các mốc quan trọng của địa điểm này là gì?", "Những nhân vật hoặc sự kiện lịch sử nào gắn với địa điểm này?"],
    "CULTURE": ["Giá trị văn hóa, phong tục hoặc tín ngưỡng đặc trưng ở đây là gì?", "Điều gì trong văn hóa địa phương mà HDV nên giải thích cho du khách?"],
    "ARCHITECTURE": ["Đặc điểm kiến trúc hoặc cảnh quan nổi bật của địa điểm này là gì?", "Những chi tiết nào dễ bị hiểu sai hoặc cần giải thích thêm?"],
    "FOOD": ["Đặc sản hoặc món ăn tiêu biểu gắn với địa điểm này là gì?", "Nguồn gốc và cách thưởng thức các món đặc trưng này như thế nào?"],
    "FESTIVAL": ["Lễ hội hoặc sự kiện văn hóa nào gắn với địa điểm này?", "Thời gian, địa điểm và hoạt động của các sự kiện sắp tới là gì?"],
    "TOURISM": ["Du khách nên tham quan địa điểm này vào thời điểm nào?", "Trải nghiệm nổi bật và cách tham quan hiệu quả nhất là gì?"],
    "ROUTE": ["Từ các điểm du lịch phổ biến đến đây mất bao xa và bao lâu?", "Có tuyến thay thế hoặc phương án di chuyển nào phù hợp khi thời tiết xấu?"],
    "WEATHER": ["Thời tiết hiện tại và dự báo sắp tới ảnh hưởng thế nào đến điểm này?", "Rủi ro mưa, bão, gió, nắng nóng hoặc điều kiện bất lợi nào cần lưu ý?"],
    "SAFETY": ["Những cảnh báo an toàn nào du khách và HDV cần biết?", "Có hạn chế, quy định hoặc thay đổi vận hành nào cần kiểm tra trước chuyến đi?"],
    "SERVICE": ["Những dịch vụ thiết yếu quanh địa điểm này là gì và còn hoạt động không?", "Có nhà hàng, lưu trú, mua sắm hoặc dịch vụ hỗ trợ đáng tin cậy nào gần đây?"],
    "MEDIA": ["Ảnh đại diện chính xác và cập nhật nhất của địa điểm này là những ảnh nào?", "Có ảnh nào bị gắn sai địa điểm hoặc thiếu bằng chứng nguồn cần loại bỏ không?"],
    "GUIDE": ["Du khách thường hỏi gì khi đến địa điểm này?", "HDV cần lưu ý những kinh nghiệm thực tế nào khi thuyết minh tại đây?"],
    "CURRENT": ["Thông tin nào về địa điểm này đã thay đổi gần đây và cần xác minh lại?", "Có điểm mới, dịch vụ mới, quy định mới hoặc thay đổi vận hành nào cần cập nhật?"],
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
        entity_context = {key: entity[key] for key in ("lat", "lon", "latitude", "longitude", "province", "entity_type", "description") if entity.get(key) is not None}
        depth=KnowledgeDepthEngine()
        depth_rows=depth.questions(entity, existing=list(existing), limit=max(1,int(limit)))
        depth_seen=set()
        for row in depth_rows:
            key=_norm(row.get("question"))
            if key in existing or key in depth_seen: continue
            depth_seen.add(key)
            out.append({**entity_context, **row, "entity_id": row.get("entity_id") or entity_id, "entity": row.get("entity") or name, "question_id": qid(entity_id, row.get("domain","GENERAL"), row.get("question","")), "freshness_need": 0.8 if row.get("domain") in {"CURRENT","EVENT"} else .45, "generated_at": now()})
        for domain in chosen:
            for template in DOMAINS.get(str(domain).upper(), []):
                question = template.replace("địa điểm này", name)
                if _norm(question) in existing: continue
                freshness = 1.0 if domain in {"WEATHER","CURRENT","FESTIVAL","SERVICE","ROUTE","SAFETY"} else .35
                out.append({"question_id":qid(entity_id,domain,question),"entity_id":entity_id,"entity":name,"domain":str(domain).upper(),"question":question,"status":"OPEN",**entity_context,"freshness_need":freshness,"generated_at":now(),"next_action":"RESEARCH"})
        return out[:max(1,int(limit))]
