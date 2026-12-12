"""Compile retained evidence into scoped research drafts, never published facts."""
import json
import os
from pathlib import Path
from datetime import date, datetime
from zoneinfo import ZoneInfo
from collections import Counter
from urllib.parse import urlsplit
from selfqa_research_queue import digest, require, json_bytes
from selfqa_feedback_loop import offline

RECEIPT_SHA = "d8f962b70cf77839b4764748df4707c99046918bb93f07121880dbf762d9d385"
TARGET = "b51d98d0fd82ad895ca3648f2a7c4b3209b1a521"
FIXTURE = Path("qa/fixtures/selfqa_indexed_event_plans_20261212.json")
ALLOWED_HOSTS = {"tienphuoc.danang.gov.vn","danangfantasticity.com","aluoi4.hue.gov.vn",
                 "hanoigo.hanoi.gov.vn","hhtip.hanoi.gov.vn","quangninh.gov.vn",
                 "www.quangninh.gov.vn","congan.lamdong.gov.vn","visithcmc.vn",
                 "mangden.quangngai.gov.vn"}


def load_receipt(raw):
    require(digest(raw) == RECEIPT_SHA, "Retained evidence digest mismatch")
    doc = json.loads(raw)
    require(doc["target_sha"] == TARGET and doc["assigned"] == doc["processed"] == len(doc["cases"]) == 62
            and doc["verified"] == doc["published"] == doc["score_delta"] == 0, "Unexpected receipt")
    require(len({r["case_id"] for r in doc["cases"]}) == 62, "Duplicate case")
    return doc


def plans_by_subject(fixture, today):
    require(fixture["policy"] == "INDEXED_OFFICIAL_PLAN_CANDIDATE_ONLY_V1"
            and fixture["verified"] is False and fixture["publication_authorized"] is False,
            "Unexpected plan authority")
    observed=date.fromisoformat(fixture["reviewed_on"])
    global_due=date.fromisoformat(fixture["review_due"])
    out={}
    for row in fixture["records"]:
        start,end=map(date.fromisoformat,(row["start"],row["end"]))
        due=min(global_due,date.fromisoformat(row.get("review_due",fixture["review_due"])))
        require(start <= end and observed <= due, "Invalid time scope")
        require(row["subject"] not in out, "Duplicate subject")
        require(all(urlsplit(u).scheme=="https" and urlsplit(u).hostname in ALLOWED_HOSTS
                    and not urlsplit(u).username and not urlsplit(u).password for u in row["sources"])
                and bool(row["sources"]), "Invalid publisher")
        if observed <= today <= min(end,due):
            out[row["subject"]]=row
    return out


def format_date(s):
    return date.fromisoformat(s).strftime("%d/%m/%Y")


def synthesize(row, plans):
    require(row["verified"] is False and row["published"] is False, "Not a candidate")
    domain=row["domain"]
    item=plans.get(row["subject"])
    out={"case_id":row["case_id"],"domain":domain,"subject":row["subject"],
         "state":"HOLD_REQUIRED_EVIDENCE","verified":False,"published":False,
         "counts_toward_acceptance":False,
         "missing_evidence":row.get("required_evidence","Exact question-level evidence"),
         "draft":row.get("candidate_answer",""),"sources":[]}
    if domain!="FESTIVAL" or not item:
        return out
    matches=[lead for lead in row.get("event_reference_leads",[])
             if lead.get("entity_id")==item["entity_id"] and lead.get("subject")==row["subject"]
             and lead.get("start")==item["start"] and lead.get("end")==item["end"]
             and lead.get("verified") is False and lead.get("publication_authorized") is False]
    if len(matches)!=1:
        out["state"]="HOLD_EVENT_SCOPE"
        return out
    # Indexed publisher excerpts substantiate an announced plan, not its actual
    # operation. Never upgrade to live-confirmed or formal QA acceptance.
    out.update(state="DRAFT_ANNOUNCED_PLAN_AWAIT_FULL_TEXT",
               draft=(f"Theo thông báo kế hoạch được lập chỉ mục: {item['title']}, "
                      f"{format_date(item['start'])}–{format_date(item['end'])}. "
                      f"Địa điểm: {item['venue']}. {item['activities']} "
                      "Cần đối chiếu văn bản gốc và lịch mới nhất trước khi đưa vào tour."),
               sources=list(item["sources"]),
               evidence_level="INDEXED_OFFICIAL_EXCERPT_ONLY",
               missing_fields=item.get("missing_fields",[]),
               live_confirmed=False)
    if item.get("conflict_note"):
        out["conflict_note"]=item["conflict_note"]
        out["state"]="HOLD_CONFLICTING_PLAN"
    if item.get("missing_fields"):
        out["state"]="HOLD_INCOMPLETE_PLAN_SCOPE"
    return out


NEXT_ACTION = {
    "MEDIA": "CHECK_EXACT_ENTITY_IMAGE_RIGHTS_AND_VISUAL_EVIDENCE",
    "SERVICE": "FIND_CURRENT_OFFICIAL_SERVICE_RECORD_AND_CONFIRM_OPERATION",
    "SAFETY": "FIND_CURRENT_AUTHORITY_NOTICE_AND_VALIDITY",
    "CURRENT": "FIND_DATED_OFFICIAL_CHANGE_AND_EFFECTIVE_PERIOD",
    "FESTIVAL": "READ_ORGANIZER_FULL_TEXT_AND_CONFIRM_LATEST_SCHEDULE",
    "WEATHER": "REUSE_FRESH_APPROVED_FORECAST_OR_HOLD",
}


def consolidated_queue(rows):
    tasks=[]
    for row in rows:
        state=row["state"]
        action=NEXT_ACTION.get(row["domain"],"FIND_EXACT_CLAIM_EVIDENCE")
        if state=="HOLD_CONFLICTING_PLAN":
            action="RECONCILE_CONFLICT_WITH_LATEST_ORGANIZER_NOTICE"
        elif state in {"HOLD_INCOMPLETE_PLAN_SCOPE","HOLD_EVENT_SCOPE"}:
            action="RESOLVE_EXACT_EVENT_LOCATION_AND_MISSING_FIELDS"
        tasks.append({"case_id":row["case_id"],"subject":row["subject"],
                      "domain":row["domain"],"state":state,"next_action":action,
                      "existing_sources":row["sources"],"missing_fields":row.get("missing_fields",[]),
                      "conflict_note":row.get("conflict_note"),
                      "verified":False,"publication_authorized":False,
                      "additional_external_calls_authorized":False})
    require(len({t["case_id"] for t in tasks})==len(tasks),"Duplicate queued case")
    return tasks


def compile_all(receipt,fixture,today):
    with offline():
        plans=plans_by_subject(fixture,today)
        rows=[synthesize(row,plans) for row in receipt["cases"]]
    return {"policy":"CONSOLIDATED_RESEARCH_DRAFT_ONLY_V1",
            "assigned":receipt["assigned"],"processed":len(rows),
            "states":dict(Counter(r["state"] for r in rows)),
            "event_drafts":sum(r["state"]=="DRAFT_ANNOUNCED_PLAN_AWAIT_FULL_TEXT" for r in rows),
            "event_drafts_incomplete_or_conflicting":sum(r["state"] in {"HOLD_INCOMPLETE_PLAN_SCOPE","HOLD_CONFLICTING_PLAN"} for r in rows),
            "next_assignment":{"mode":"FULL_INVENTORY","tasks":consolidated_queue(rows),
                               "new_external_calls_authorized":False,"publication_authorized":False},
            "verified":0,"published":0,"score_delta":0,"external_calls":0,
            "formal_acceptance":"LOCKED","cases":rows}


def main():
    require(os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Paused")
    root=Path("qa-results")
    raw=(root/"retained-evidence-answer"/"selfqa-evidence-answer.json").read_bytes()
    fixture=FIXTURE.read_bytes()
    report=compile_all(load_receipt(raw),json.loads(fixture),
                       datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date())
    report.update(target_sha=os.environ["SELFQA_TARGET_SHA"],receipt_sha256=digest(raw),
                  plan_fixture_sha256=digest(fixture))
    (root/"selfqa-candidate-synthesis.json").write_bytes(json_bytes(report))
    print("SELFQA_CANDIDATE_SYNTHESIS "+json.dumps({k:v for k,v in report.items() if k not in {"cases","next_assignment"}},ensure_ascii=False))


if __name__=="__main__":
    main()
