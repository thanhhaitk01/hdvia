"""Reuse an explicitly reviewed primary-register record without network access.
Only the fixed scoped packet participates. Never authorize collection, infer
current validity, or turn a combined custom/belief category into a claim.
"""
import json
import re
from datetime import date
from pathlib import Path
from knowledge_integrity import content_digest, record_bytes

ROOT=Path(__file__).resolve().parent
PACKET=ROOT/"data/warehouse/official_register_metadata_review_20261215.json"
SOURCE="https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789"
CATEGORY="Nghề thủ công truyền thống"

def load_review():
    from historical_province_references import GROUPS
    mapping={name:"adm:"+code for code,_,names in GROUPS for name in names}
    packet=json.loads(PACKET.read_text(encoding="utf8"))
    if (packet.get("schema")!="official-register-scoped-metadata-review-v1"
            or packet.get("source_url")!=SOURCE
            or packet.get("reviewed_on")!="2026-12-15"
            or packet.get("access_mode")!="MANUAL_PUBLIC_PAGE_REVIEW"
            or packet.get("scope")!="HISTORICAL_DESIGNATION_EXAMPLE_ONLY"
            or packet.get("automatic_collection") is not False
            or packet.get("publication_authorized") is not False):
        raise ValueError("Invalid scoped official metadata review")
    rows=packet["records"]
    expected={"33":"adm:68","480":"adm:92","482":"adm:91"}
    if len(rows)!=len(expected) or len({r["row_label"] for r in rows})!=len(expected):
        raise ValueError("Unexpected reviewed row inventory")
    for r in rows:
        if (set(r)!={"row_label","subject","decision_number","decision_date","publisher_category","historical_province","entity_id"}
                or expected.get(r["row_label"])!=r["entity_id"]
                or mapping.get(r["historical_province"])!=r["entity_id"]
                or r["publisher_category"]!=CATEGORY
                or not isinstance(r["subject"],str) or not 0<len(r["subject"])<=160
                or not re.fullmatch(r"[0-9]{1,6}/QĐ-BVHTTDL",r["decision_number"])
                or not date(1990,1,1)<=date.fromisoformat(r["decision_date"])<date(2025,6,12)):
            raise ValueError("Invalid metadata scope or publisher fields")
    return rows

def compile_claims():
    from province_data import PROVINCES_CURRENT
    names={"adm:"+str(r["code"]):r["name"] for r in PROVINCES_CURRENT}
    out=[]
    for r in load_review():
        eid=r["entity_id"]
        issued="/".join(reversed(r["decision_date"].split("-")))
        value=(f"{r['subject']} là một ví dụ nghề thủ công truyền thống trong vùng thuộc địa phương hiện nay, "
               f"được ghi danh di sản phi vật thể quốc gia theo Quyết định {r['decision_number']} ngày {issued}. "
               f"Danh mục ghi địa bàn {r['historical_province']} theo tên tại thời điểm hồ sơ. "
               "Đây là mốc ghi danh, không xác nhận thời điểm ra đời, danh mục đầy đủ hay tình trạng hoạt động hiện nay.")
        out.append({"knowledge_id":f"typed-v3:{eid}:topic:25:heritage-depth-20261215",
            "entity_id":eid,"entity":names[eid],"topic_id":"topic:25","value":value,
            "status":"VERIFIED","verification_method":"MANUAL_AUTHORITATIVE_SOURCE_REVIEW",
            "evidence_grade":"AUTHORITATIVE_SOURCE_SCOPED","sources":[SOURCE],
            "provenance":[{"source":"Cục Di sản văn hóa","url":SOURCE,
                "locator":f"Danh mục Di sản văn hóa phi vật thể quốc gia, mục {r['row_label']}; cột tên, quyết định, loại hình và địa bàn",
                "reviewed_on":"2026-12-15","review_scope":"Dated publisher designation fields and historical locality association only; no live operating status, completeness or automated access."}],
            "updated_at":"2026-12-15","revision":1,"publication_status":"APPROVED_FOR_PUBLICATION"})
    return out

def retained_metadata(task):
    if task.get("topic_id")!="topic:25" or task.get("domain") not in {"CULTURE","ECONOMY"}:
        return []
    return [{"metadata":r,"metadata_sha256":content_digest(record_bytes(r)),
             "source_url":SOURCE,"reviewed_on":"2026-12-15",
             "status":"REVIEWED_HISTORICAL_DESIGNATION_METADATA",
             "source_read_authorized":False,"current_status_verified":False,
             "automatic_collection":False,"publication_authorized":False}
            for r in load_review() if r["entity_id"]==task.get("entity_id")]


# Separate bounded publisher metadata candidates from the existing approved
# warehouse seed. These four exact rows were manually read on 2026-12-15.
# No present-day operational facts, automatic collection or publication.
CANDIDATE_PACKET=ROOT/"data/warehouse/official_craft_candidate_metadata_20261215.json"

def retained_candidate_metadata(task):
    if task.get("topic_id")!="topic:25" or task.get("domain") not in {"CULTURE","ECONOMY"}:
        return []
    from historical_province_references import GROUPS
    mapping={name:"adm:"+code for code,_,names in GROUPS for name in names}
    try:
        packet=json.loads(CANDIDATE_PACKET.read_text(encoding="utf8"))
    except FileNotFoundError:
        # A clean foundation has no retained candidate inventory.
        # Missing evidence is not an invalid candidate or a failure to collect.
        return []
    if (packet.get("schema")!="official-craft-candidate-metadata-v1"
            or packet.get("source_url")!=SOURCE or packet.get("checked_on")!="2026-12-15"
            or packet.get("publication_authorized") is not False
            or packet.get("automatic_collection") is not False):
        raise ValueError("Invalid candidate publisher packet")
    rows=packet["records"]
    if len(rows)!=4 or {r["row_label"] for r in rows}!={"289","316","433","434"}:
        raise ValueError("Invalid candidate row inventory")
    out=[]
    for row in rows:
        eid=mapping.get(row["historical_province"])
        if (not eid or row["publisher_category"]!=CATEGORY
                or not re.fullmatch(r"[0-9]{1,6}/QĐ-BVHTTDL",row["decision_number"])
                or not date(1990,1,1)<=date.fromisoformat(row["decision_date"])<date(2025,6,12)):
            raise ValueError("Invalid candidate publisher fields")
        if eid!=task.get("entity_id"):
            continue
        out.append({"metadata":row,"metadata_sha256":content_digest(record_bytes(row)),
                    "source_url":SOURCE,"checked_on":packet["checked_on"],
                    "entity_id":eid,"topic_id":"topic:25",
                    "status":"HISTORICAL_PUBLISHER_METADATA_EXACT_CLAIM_REVIEW_REQUIRED",
                    "source_read_authorized":False,"current_geography_independently_verified":False,
                    "claim_verified":False,"publication_authorized":False})
    return out
