"""HDVIA 1.30.1+ experience memory: reusable field lessons, not invented facts."""
from __future__ import annotations
from typing import Any, Dict, List

SCENARIO_RULES = [
    {"id":"HEAT_ELDERLY","when":lambda w,g,o: (w.get("max_temperature_c") or 0)>=35 and (g.get("elderly") or g.get("mobility_limit")),
     "lesson":"Đoàn có nhu cầu hỗ trợ + nắng nóng: giảm thời gian đứng ngoài trời, tăng điểm nghỉ và nước.",
     "actions":["Bố trí điểm nghỉ trước đoạn di chuyển dài.","Rút ngắn phần đứng thuyết minh ngoài trời.","Kiểm tra khả năng tiếp cận và nước uống."]},
    {"id":"RAIN_OUTDOOR","when":lambda w,g,o: (w.get("max_rain_probability") or 0)>=70,
     "lesson":"Mưa xác suất cao: không chờ mưa mới đổi phương án; chuẩn bị Plan B trước khi đoàn đến.",
     "actions":["Xác định điểm trú mưa.","Đảo thứ tự điểm nếu phù hợp.","Bảo vệ thiết bị và giấy tờ của HDV."]},
    {"id":"CROWD_TIME","when":lambda w,g,o: o.get("crowd_level") in {"HIGH","VERY_HIGH"} and o.get("time_remaining_minutes") is not None and o.get("time_remaining_minutes") < 120,
     "lesson":"Đông khách + ít thời gian: ưu tiên trải nghiệm cốt lõi thay vì cố hoàn thành toàn bộ điểm.",
     "actions":["Chốt điểm tập kết rõ ràng.","Rút gọn tuyến đi bộ.","Giữ dư thời gian cho việc quay lại xe/nhà hàng."]},
]

def build_experience_memory(object_type: str, weather: Dict[str, Any]|None=None, guest_profile: Dict[str,Any]|None=None, operational: Dict[str,Any]|None=None, prior_lessons: List[Dict[str,Any]]|None=None) -> Dict[str,Any]:
    w=weather or {}; g=guest_profile or {}; o=operational or {}
    matched=[]
    for rule in SCENARIO_RULES:
        try:
            if rule["when"](w,g,{**o,"crowd_level":o.get("crowd_level")}): matched.append(rule)
        except Exception: pass
    lessons=[{"id":r["id"],"object_type":object_type,"lesson":r["lesson"],"actions":r["actions"],"evidence_state":"RULE_BASED"} for r in matched]
    for row in prior_lessons or []:
        if isinstance(row,dict) and row.get("lesson"):
            lessons.append({"id":row.get("id","EXTERNAL_LESSON"),"object_type":row.get("object_type",object_type),"lesson":row["lesson"],"actions":list(row.get("actions") or []),"evidence_state":row.get("evidence_state","FIELD_MEMORY")})
    return {"mode":"HDV_EXPERIENCE_MEMORY","object_type":object_type,"matched_scenarios":len(matched),"lessons":lessons,"policy":"Chỉ coi bài học là kinh nghiệm áp dụng khi điều kiện tương tự; không biến kinh nghiệm thành sự thật lịch sử."}


import json, hashlib, os
from datetime import datetime, timezone

MEMORY_FILE = os.path.join(os.path.dirname(__file__), "data", "warehouse", "experience_memory.jsonl")

def _signature(object_type, weather=None, guest_profile=None, operational=None):
    # Memory identity is based only on condition fields used for retrieval.
    # Volatile operational fields must not create duplicate memories.
    w = weather or {}; g = guest_profile or {}; o = operational or {}
    payload = {
        "object_type": object_type,
        "weather": {k: w.get(k) for k in ("max_temperature_c","max_rain_probability","wind_kmh") if k in w},
        "guest_profile": {k: g.get(k) for k in ("elderly","children","mobility_limit") if k in g},
        "operational": {"crowd_level": o.get("crowd_level")} if o.get("crowd_level") is not None else {},
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return "exp:" + hashlib.sha256(raw).hexdigest()[:24]

def record_experience_outcome(*, object_type, weather=None, guest_profile=None, operational=None,
                              outcome="", lesson="", actions=None, confidence=0.7, source="HDV_FIELD"):
    if not str(outcome).strip() and not str(lesson).strip():
        raise ValueError("experience outcome or lesson is required")
    row = {
        "memory_id": _signature(object_type, weather, guest_profile, operational),
        "object_type": object_type,
        "conditions": {"weather": weather or {}, "guest_profile": guest_profile or {}, "operational": operational or {}},
        "outcome": str(outcome).strip(), "lesson": str(lesson).strip(),
        "actions": list(actions or []), "confidence": max(0.0, min(1.0, float(confidence))),
        "source": source, "evidence_state": "FIELD_OBSERVED",
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    os.makedirs(os.path.dirname(MEMORY_FILE), exist_ok=True)
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip(): continue
                old=json.loads(line)
                if old.get("memory_id")==row["memory_id"] and old.get("outcome")==row["outcome"] and old.get("lesson")==row["lesson"]:
                    return old
    except FileNotFoundError:
        pass
    with open(MEMORY_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row

def retrieve_experience_lessons(*, object_type, weather=None, guest_profile=None, operational=None, limit=5):
    target={"weather":weather or {}, "guest_profile":guest_profile or {}, "operational":operational or {}}
    rows=[]
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            for line in f:
                try: row=json.loads(line)
                except json.JSONDecodeError: continue
                if row.get("object_type") != object_type or not row.get("lesson"): continue
                cond=row.get("conditions") or {}; score=0.0
                tw,rw=target["weather"],cond.get("weather") or {}
                tg,rg=target["guest_profile"],cond.get("guest_profile") or {}
                to,ro=target["operational"],cond.get("operational") or {}
                for key in ("max_temperature_c","max_rain_probability","wind_kmh"):
                    if key in tw and key in rw:
                        score += max(0.0, 1.0-abs(float(tw[key])-float(rw[key]))/20.0)
                for key in ("elderly","children","mobility_limit"):
                    if tg.get(key) and rg.get(key): score += 1.0
                if to.get("crowd_level") and to.get("crowd_level")==ro.get("crowd_level"): score += 1.0
                score += float(row.get("confidence") or 0.0)*0.5
                if score > 0: rows.append((score,row))
    except FileNotFoundError:
        return []
    rows.sort(key=lambda x:(-x[0],x[1].get("created_at","")))
    requested = int(limit)
    if requested <= 0:
        return []
    return [dict(row,retrieval_score=round(score,3)) for score,row in rows[:requested]]
