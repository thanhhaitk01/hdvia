"""HDVIA Knowledge Depth Engine 2.5.

Builds entity-specific, non-repetitive research dimensions and identifies
missing person/entity relationships before answering or publishing knowledge.
It is a planner only: it never invents facts.
"""
from __future__ import annotations
import re
from typing import Any, Dict, List

VERSION="2.5.0"

COMMON=[
("GEOGRAPHY","Vị trí chính xác, đơn vị hành chính và các tên gọi khác của {name} là gì?"),
("HISTORY","Các mốc hình thành và biến đổi quan trọng của {name} là gì?"),
("CULTURE","Giá trị văn hóa, tín ngưỡng và tập quán gắn với {name} là gì?"),
("PEOPLE","Những nhân vật hoặc cộng đồng quan trọng nào gắn với {name}?"),
("EVENT","Những sự kiện hoặc lễ hội quan trọng nào từng hoặc đang gắn với {name}?"),
("RELATIONSHIPS","{name} liên hệ với những địa điểm, nhân vật, sự kiện và di sản nào?"),
("ARCHITECTURE","Những đặc điểm kiến trúc/cảnh quan đáng chú ý của {name} là gì?"),
("FOOD","Đặc sản, món ăn và sản vật nào gắn trực tiếp với {name}?"),
("TOURISM","Du khách nên trải nghiệm {name} như thế nào và điểm nào đáng ưu tiên?"),
("GUIDE","Những câu hỏi du khách thường hỏi về {name} và cách HDV giải thích chính xác là gì?"),
("CURRENT","Thông tin nào về {name} đã thay đổi gần đây và cần cập nhật?"),
("SAFETY","Những rủi ro, quy định hoặc lưu ý an toàn nào cần kiểm tra cho {name}?"),
("MEDIA","Ảnh/video đại diện nào xác thực đúng {name} và có nguồn rõ ràng?"),
]

PERSON=[
("BIOGRAPHY","{name} là ai, sinh ở đâu, sống vào thời kỳ nào và giữ vai trò gì?"),
("PERSON_TIMELINE","Các mốc quan trọng trong cuộc đời và sự nghiệp của {name} là gì?"),
("PERSON_RELATIONS","{name} có quan hệ với những nhân vật, địa điểm hoặc sự kiện lịch sử nào?"),
("PERSON_CONTRIBUTION","Đóng góp hoặc ảnh hưởng nổi bật của {name} đối với Việt Nam/địa phương là gì?"),
("PERSON_HOMELAND","Những địa điểm, di tích hoặc cộng đồng nào gắn trực tiếp với quê quán và cuộc đời {name}?"),
("PERSON_LEGACY","Di sản, tác phẩm, công trình hoặc dấu ấn còn lại của {name} là gì?"),
("PERSON_SOURCES","Có những nguồn chính thống hoặc nghiên cứu độc lập nào xác nhận tiểu sử {name}?"),
("PERSON_NAMES","{name} có tên khác, tên tự, hiệu hoặc cách gọi lịch sử nào cần đối chiếu không?"),
]

def _norm(s:str)->str:
    return " ".join(re.sub(r"[^\wÀ-ỹĐđ ]+"," ",str(s or "").lower()).split())

class KnowledgeDepthEngine:
    VERSION=VERSION
    def profile(self,entity:Dict[str,Any])->Dict[str,Any]:
        name=str(entity.get("name") or entity.get("entity") or "").strip()
        typ=str(entity.get("entity_type") or "").upper()
        desc=_norm(entity.get("description"))
        is_person=typ=="HISTORICAL_PERSON" or any(x in desc for x in ("nhân vật lịch sử","danh nhân","nhà thơ","nhà vua"))
        return {"entity":name,"entity_type":typ or "UNKNOWN","is_person":is_person,
                "dimensions":[d for d,_ in (PERSON if is_person else COMMON)],
                "depth_target":"PERSON_PROFILE" if is_person else "DESTINATION_PROFILE"}

    def questions(self,entity:Dict[str,Any],existing:List[str]|None=None,limit:int=80)->List[Dict[str,Any]]:
        p=self.profile(entity); name=p["entity"]; templates=PERSON if p["is_person"] else COMMON
        seen={_norm(x) for x in (existing or [])}; out=[]
        for domain,tpl in templates:
            q=tpl.format(name=name)
            key=_norm(q)
            if key in seen: continue
            seen.add(key)
            out.append({"entity":name,"entity_id":entity.get("entity_id"),"domain":domain,
                        "question":q,"status":"OPEN","depth_level":2,
                        "next_action":"RESEARCH","reason":"KNOWLEDGE_DEPTH"})
        return out[:max(1,int(limit))]

    def related_entity_questions(self,entity:Dict[str,Any])->List[Dict[str,Any]]:
        name=str(entity.get("name") or "").strip()
        if not name:return []
        return [
            {"entity":name,"entity_id":entity.get("entity_id"),"domain":"ENTITY_DISCOVERY","question":f"Những nhân vật, địa điểm và sự kiện nào xuất hiện trong các nguồn đáng tin cậy về {name}?","status":"OPEN","depth_level":3,"next_action":"DISCOVER_ENTITIES"},
            {"entity":name,"entity_id":entity.get("entity_id"),"domain":"ENTITY_DISCOVERY","question":f"Có entity liên quan nào đang thiếu hồ sơ trong HDVIA khi nghiên cứu {name}?","status":"OPEN","depth_level":3,"next_action":"DISCOVER_ENTITIES"},
        ]
