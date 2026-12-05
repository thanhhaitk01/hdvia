"""Evidence-grounded guide narration generation."""
from __future__ import annotations
from typing import Any, Dict
import re

VERSION = "1.0.0"

def build_narration_prompt(dossier: Dict[str, Any], *, minutes: int = 5,
                           audience: str = "khách du lịch", tone: str = "tự nhiên, chuyên nghiệp") -> str:
    d = dossier if isinstance(dossier, dict) else {}
    name = str(d.get("name") or "địa điểm").strip()[:200]
    minutes = max(1, min(45, int(minutes or 5)))
    evidence = []
    for key, rows in (d.get("sections") or {}).items():
        for row in (rows or [])[:5]:
            if isinstance(row, dict) and row.get("text"):
                evidence.append({"topic": key, "title": str(row.get("title") or "")[:180],
                    "text": str(row.get("text") or "")[:900], "source": str(row.get("source") or "")[:300],
                    "status": str(row.get("status") or "UNKNOWN")})
    return (f"Soạn bài thuyết minh tiếng Việt về {name}, thời lượng khoảng {minutes} phút, "
        f"đối tượng nghe: {audience[:160]}, phong cách: {tone[:120]}. "
        "Chỉ sử dụng dữ kiện được cung cấp. Không tự tạo ngày tháng, số liệu, nhân vật, địa chỉ, "
        "thành tựu hoặc sự kiện. Nếu thiếu dữ liệu, bỏ qua hoặc nói rõ cần xác minh. "
        "Phân biệt sự kiện lịch sử với truyền thuyết/giai thoại. Bài nói có mở đầu, diễn giải liên kết, "
        "chuyển ý tự nhiên, điểm nhấn dành cho khách và kết thúc. Dùng câu nói tự nhiên để HDV đọc được. "
        "Không nhắc quy trình nội bộ.\n\n"
        f"Phạm vi bao phủ: {d.get('coverage', {})}\nTư liệu và trạng thái nguồn: {evidence[:28]}")[:11000]

def generate_guide_narration(gateway: Any, dossier: Dict[str, Any], *, minutes: int = 5,
                             audience: str = "khách du lịch", tone: str = "tự nhiên, chuyên nghiệp") -> Dict[str, Any]:
    if not isinstance(dossier, dict) or not dossier.get("name"):
        return {"ok": False, "status": "MISSING_DOSSIER", "text": ""}
    prompt = build_narration_prompt(dossier, minutes=minutes, audience=audience, tone=tone)
    if gateway is None or not callable(getattr(gateway, "ask", None)):
        return {"ok": False, "status": "NOT_CONFIGURED", "text": ""}
    result = gateway.ask(prompt, system=("Bạn là biên tập viên thuyết minh du lịch chuyên nghiệp. "
        "Tuyệt đối không bịa dữ kiện; chỉ viết dựa trên tư liệu và trạng thái nguồn được cung cấp."))
    if not result.get("ok"):
        attempts = result.get("attempts") or []
        status = "NOT_CONFIGURED" if any(x.get("status") == "NOT_CONFIGURED" for x in attempts if isinstance(x, dict)) else "GENERATION_FAILED"
        return {"ok": False, "status": status, "text": "", "evidence_count": len(dossier.get("sources") or [])}
    text = re.sub(r"\s+", " ", str((result.get("result") or {}).get("text") or "")).strip()
    if len(text) < 80:
        return {"ok": False, "status": "INVALID_GENERATION", "text": ""}
    meta = result.get("result") or {}
    return {"ok": True, "status": "GENERATED", "text": text, "provider": meta.get("provider"),
        "model": meta.get("model"), "evidence_count": len(dossier.get("sources") or []),
        "minutes_target": max(1, min(45, int(minutes or 5)))}
