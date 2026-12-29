"""Evidence-grounded guide narration generation."""
from __future__ import annotations
from typing import Any, Dict
import re
from guide_structure import guide_structure_instructions

VERSION = "1.0.0"

def build_narration_prompt(dossier: Dict[str, Any], *, minutes: int = 30,
                           audience: str = "khách du lịch", tone: str = "tự nhiên, chuyên nghiệp",
                           mode: str = "GENERAL", output_format: str = "SPOKEN") -> str:
    d = dossier if isinstance(dossier, dict) else {}
    name = str(d.get("name") or "địa điểm").strip()[:200]
    minutes = max(1, min(60, int(minutes or 30)))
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
        "Phân biệt sự kiện lịch sử với truyền thuyết/giai thoại. "
        "Không nhắc quy trình nội bộ. "
        + guide_structure_instructions(mode, output_format) + "\n\n"
        + f"Phạm vi bao phủ: {d.get('coverage', {})}\nTư liệu và trạng thái nguồn: {evidence[:28]}")[:11000]

def generate_guide_narration(gateway: Any, dossier: Dict[str, Any], *, minutes: int = 30,
                             audience: str = "khách du lịch", tone: str = "tự nhiên, chuyên nghiệp",
                             mode: str = "GENERAL", output_format: str = "SPOKEN") -> Dict[str, Any]:
    if not isinstance(dossier, dict) or not dossier.get("name"):
        return {"ok": False, "status": "MISSING_DOSSIER", "text": ""}
    prompt = build_narration_prompt(dossier, minutes=minutes, audience=audience, tone=tone,
                                    mode=mode, output_format=output_format)
    if gateway is None or not callable(getattr(gateway, "ask", None)):
        return {"ok": False, "status": "NOT_CONFIGURED", "text": ""}
    # The historical provider adapter is not the free-only advisory gateway.
    # Block external generation until a budget-safe, reviewed adapter is implemented.
    return {"ok": False, "status": "PROVIDER_REVIEW_REQUIRED", "text": ""}


# Offline handoff to a future reviewed generator. The public advisory
# gateway's fixed-prompt authorization must not be reused for narration.
PACKET_POLICY = "OFFLINE_NARRATION_REVIEW_ONLY_V1"


def prepare_narration_packet(rows, *, entity_id, mode="GENERAL", output_format="SPOKEN"):
    """Build a bounded packet from a trusted current claim snapshot.

    Caller must supply the latest reviewed records, not provider output or
    untrusted request data. No live model call, inferred claim or publication.
    """
    from knowledge_claims import has_public_evidence, claim_source_urls
    import hashlib
    import json
    if (not isinstance(rows,(list,tuple)) or not 1<=len(rows)<=28
            or not isinstance(entity_id,str) or not entity_id.strip()
            or mode not in {"GENERAL","ON_COACH","ON_SITE"}
            or output_format not in {"SPOKEN","ARTICLE"}):
        raise ValueError("Invalid narration packet scope")
    claims=[]
    seen=set()
    for row in rows:
        if (not isinstance(row,dict) or row.get("entity_id")!=entity_id
                or not has_public_evidence(row)
                or row.get("publication_status")!="APPROVED_FOR_PUBLICATION"
                or row.get("related_entity_id")
                or type(row.get("revision")) is not int or row["revision"]<1
                or not isinstance(row.get("value"),str) or not row["value"].strip()
                or len(row["value"])>2500):
            raise ValueError("Unreviewed or incompatible narration claim")
        cid=row["knowledge_id"]
        if cid in seen:
            raise ValueError("Duplicate narration claim")
        seen.add(cid)
        # Preserve all exact text and scope; never truncate an evidence statement.
        scope={key:row[key] for key in ("event_year","as_of","scope","valid_from","unit","claim_slot")
               if row.get(key) is not None}
        claims.append({"id":cid,"entity_id":entity_id,"topic_id":row["topic_id"],
                       "revision":row["revision"],"text":row["value"],
                       "scope":scope,"source_urls":claim_source_urls(row)})
    claims.sort(key=lambda item:item["id"])
    body={"policy":PACKET_POLICY,"entity_id":entity_id,"mode":mode,
          "output_format":output_format,"claims":claims,
          "publication_authorized":False,"external_calls":0}
    encoded=json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
    if len(encoded)>48000:
        raise ValueError("Narration packet exceeds byte budget")
    return {**body,"packet_sha256":hashlib.sha256(encoded).hexdigest()}


def review_narration_candidate(packet, candidate, *, current_rows):
    """Rebuild the trusted packet before invoking existing fidelity checks.

    Every change of record, source, scope or revision invalidates the prior
    packet. A supplied candidate cannot authorize a model call or publication.
    """
    from language_core import review_generated
    hold={"state":"HOLD_PACKET_SCOPE_OR_REVISION",
          "semantic_verified":False,"publication_authorized":False,
          "external_calls":0}
    if not isinstance(packet,dict):
        return hold
    try:
        current=prepare_narration_packet(current_rows,entity_id=packet.get("entity_id"),
                    mode=packet.get("mode"),output_format=packet.get("output_format"))
    except (ValueError,TypeError,KeyError):
        return hold
    if packet!=current:
        return hold
    reviewed={row["id"]:row["text"] for row in current["claims"]}
    if (not isinstance(candidate,list) or len(candidate)>len(reviewed)
            or any(not isinstance(r,dict) or not isinstance(r.get("text"),str)
                   or len(r["text"])>5000 for r in candidate)):
        return {**hold,"state":"REJECT_INVALID"}
    return {**review_generated(candidate,reviewed),
            "packet_sha256":current["packet_sha256"],
            "semantic_verified":False,"external_calls":0,
            "publication_authorized":False}

