"""Deterministic conversion of already scoped/reviewed designation receipts.

Only the dated publisher table entries in the explicit review packet can be
compiled into the draft release seed. Unreviewed, changed, or conflicting
receipts remain held. This module never writes production data or approves
arbitrary newly discovered sources.
"""
import json
from pathlib import Path
from historical_province_references import GROUPS
from national_heritage_designations import _load
from province_data import PROVINCES_CURRENT

ROOT=Path(__file__).resolve().parent
REVIEW=ROOT/"data/warehouse/official_heritage_scoped_review_20261214.json"
SOURCE="https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789"
FIELDS=("record_id","subject","decision_number","decision_date","source_row_label",
        "historical_scope_ids","successor_entity_ids","source_url")
def compile_reviewed_claims(packet=None,receipts=None):
    if packet is None:
        packet=json.loads(REVIEW.read_text(encoding="utf-8"))
    if receipts is None:
        receipts=_load()["records"]
    if (packet.get("schema")!="historical-designation-scoped-review-v1"
            or packet.get("source_url")!=SOURCE or packet.get("reviewed_on")!="2026-12-14"
            or packet.get("publication_authorized") is not False):
        raise ValueError("Invalid reviewed packet")
    inventory={r["record_id"]:r for r in receipts}
    if len(inventory)!=len(receipts):
        raise ValueError("Duplicate receipt")
    reviewed=packet["records"]
    if len(reviewed)!=40 or len({r["record_id"] for r in reviewed})!=40:
        raise ValueError("Review inventory mismatch")
    mapping={"province-pre-2025-06-12:"+name:"adm:"+code for code,_,names in GROUPS for name in names}
    for row in reviewed:
        original=inventory.get(row["record_id"],{})
        if (set(row)!=set(FIELDS) or row!={k:original.get(k) for k in FIELDS}
                or row["source_url"]!=SOURCE or row["decision_date"]>="2025-06-12"
                or original.get("designation_type")!="national_intangible_heritage"
                or original.get("source_read") is not True
                or original.get("publication_authorized") is not False
                or set(row["successor_entity_ids"])!={mapping[s] for s in row["historical_scope_ids"]}):
            raise ValueError("Changed or unreviewed designation")
    out=[]
    for province in PROVINCES_CURRENT:
        eid="adm:"+str(province["code"])
        rows=sorted((r for r in reviewed if eid in r["successor_entity_ids"]),
                    key=lambda r:(len(r["historical_scope_ids"]),r["record_id"]))[:3]
        if not rows:
            raise ValueError("Missing province")
        examples=[]
        for r in rows:
            area=", ".join(s.split(":",1)[1] for s in r["historical_scope_ids"] if mapping[s]==eid)
            date="/".join(reversed(r["decision_date"].split("-")))
            examples.append(f"{r['subject']} ({area}, theo tên địa phương trong hồ sơ lịch sử; Quyết định {r['decision_number']} ngày {date})")
        value=("Một số ví dụ di sản phi vật thể quốc gia gắn với các vùng thuộc phạm vi địa phương hiện nay: "
               +"; ".join(examples)+". Đây là các mốc ghi danh, không phải niên đại ra đời, lịch tổ chức hay danh mục đầy đủ.")
        out.append({"knowledge_id":"typed-v3:"+eid+":topic:18:heritage-register-20261214",
                    "entity_id":eid,"entity":province["name"],"topic_id":"topic:18","value":value,
                    "status":"VERIFIED","verification_method":"MANUAL_AUTHORITATIVE_SOURCE_REVIEW",
                    "evidence_grade":"AUTHORITATIVE_SOURCE_SCOPED","sources":[SOURCE],
                    "provenance":[{"source":"Cục Di sản văn hóa","url":SOURCE,
                        "locator":"Danh mục Di sản văn hóa phi vật thể quốc gia; các mục "+", ".join(r["source_row_label"] for r in rows),
                        "reviewed_on":"2026-12-14",
                        "review_scope":"Dated designation metadata and old-area association only; not current operating status, geographic boundary certification, independent publisher verification or complete culture coverage."}],
                    "updated_at":"2026-12-14","revision":1,"publication_status":"APPROVED_FOR_PUBLICATION"})
    if len(out)!=34 or len({r["entity_id"] for r in out})!=34:
        raise ValueError("Invalid national scope")
    return out


def compile_reviewed_depth_claims():
    """Re-use explicitly scoped, source-reviewed facts, never auto-promote leads.
    Validate the exact current provincial IDs and distinct requested facets.
    The register classification is not a blanket claim of all local customs.
    """
    packet=json.loads((ROOT/"data/warehouse/reviewed_heritage_depth_20261214.json").read_text(encoding="utf8"))
    if (packet.get("schema")!="reviewed-heritage-depth-v1"
            or packet.get("publication_authorized") is not False):
        raise ValueError("Unreviewed depth packet")
    from knowledge_claims import has_public_evidence
    provinces={"adm:"+str(p["code"]):p["name"] for p in PROVINCES_CURRENT}
    rows=packet["records"]
    # The new bounded primary-register review covers only these exact craft
    # examples. Preserve the earlier reviewed packet and its scope.
    supplement={"adm:24":"32","adm:48":"58, 63","adm:82":"40",
                "adm:01":"309, 478","adm:46":"190","adm:51":"283",
                "adm:15":"428","adm:25":"355",
                "adm:68":"33","adm:92":"480","adm:91":"482"}
    if (packet.get("supplement_reviewed_on")!="2026-12-15"
            or packet.get("supplement_register_rows")!=["32","40","58","63","190","283","309","355","428","478","33","480","482"]
            or len(rows)!=24):
        raise ValueError("Invalid depth supplement inventory")
    compile_reviewed_claims()
    keys=set()
    for row in rows:
        key=(row["entity_id"],row["topic_id"])
        if (key in keys or row["entity"]!=provinces.get(key[0])
                or key[1] not in {"topic:18/customs","topic:20","topic:25"}
                or row["knowledge_id"]!="typed-v3:"+key[0]+":"+key[1]+":heritage-depth-"+(
                    "20261215" if key[0] in supplement and key[1]=="topic:25" else "20261214")
                or not has_public_evidence(row)):
            raise ValueError("Invalid reviewed depth claim")
        if key[0] in supplement and key[1]=="topic:25":
            provenance=row.get("provenance") or []
            expected_locator="Danh mục Di sản văn hóa phi vật thể quốc gia, mục "+supplement[key[0]]+"; cột tên, quyết định, loại hình và địa bàn"
            if (row.get("sources")!=[SOURCE] or row.get("updated_at")!="2026-12-15"
                    or len(provenance)!=1 or provenance[0].get("url")!=SOURCE
                    or provenance[0].get("locator")!=expected_locator
                    or provenance[0].get("reviewed_on")!="2026-12-15"):
                raise ValueError("Changed supplement provenance")
        keys.add(key)
    if not {(eid,"topic:25") for eid in supplement}<=keys:
        raise ValueError("Missing craft supplement")
    from reviewed_official_register_metadata import compile_claims
    expected={r["knowledge_id"]:r for r in compile_claims()}
    if {r["knowledge_id"]:r for r in rows if r["knowledge_id"] in expected}!=expected:
        raise ValueError("Changed compiled official metadata claim")
    return rows
