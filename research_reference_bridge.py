"""Scoped research-to-answer reference handoff, not factual publication.

The collector may return article metadata. Reconstruct a small receipt for the
same public question/entity and carry it separately from verified knowledge.
No article body, arbitrary URL, automatic publisher read or approval.
"""
import re

def review_receipt(task,review):
    from qa.persona_live_research import THEMES,reference_rank
    from qa.persona_reference_handoff import build_reference_tasks
    if not isinstance(task,dict) or not isinstance(review,dict):
        return None
    case=task.get("integrated_review_case")
    read=review.get("reference")
    if not isinstance(case,dict) or not isinstance(read,dict):
        return None
    if (review.get("status") not in {"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","HOLD_TOPIC_SECTION_MISSING"}
            or review.get("reference_only") is not True or review.get("claim_verified") is not False
            or case.get("scope")!="PROVINCE" or case.get("domain") not in THEMES
            or task.get("domain")!=case["domain"] or task.get("question")!=case.get("question")
            or task.get("entity")!=case.get("subject")
            or task.get("entity_id")!="adm:"+str(case.get("province_code"))
            or not re.fullmatch(r"r:[0-9a-f]{20}",str(task.get("task_id","")))):
        return None
    title=read.get("title");rev=read.get("revision");page=read.get("page_id")
    if (not isinstance(title,str) or not 0<len(title)<=250
            or any(ord(c)<32 for c in title)
            or reference_rank(title,case["subject"],case["domain"]) is None
            or read.get("disambiguation") is not False
            or type(rev) is not int or not 0<rev<10**16
            or type(page) is not int or not 0<page<10**16
            or not re.fullmatch(r"[0-9a-f]{64}",str(read.get("excerpt_sha256","")))):
        return None
    qid=read.get("wikidata_id")
    structured=review.get("structured_reference") or {}
    # Rebuild the independent-source review pointers from validated hosts,
    # rather than retaining incoming approval/status flags or arbitrary links.
    if (not isinstance(structured,dict) or structured.get("qid")!=qid
            or structured.get("sitelink_matches") is not True):
        structured={}
    safe_read={"revision":rev,"disambiguation":False,
               "authority_reference_urls":read.get("authority_reference_urls")}
    review_row={"status":review["status"],"task_id":task["task_id"],
                "case_id":case.get("case_id"),"entity_id":task["entity_id"],
                "domain":task["domain"],"question":task["question"],
                "read":safe_read,"structured_reference":structured}
    return {"task_id":task["task_id"],"entity_id":task["entity_id"],
            "question":task["question"],"domain":task["domain"],"subject":task["entity"],
            "title":title,"revision":rev,"page_id":page,
            "source_url":"https://vi.wikipedia.org/w/index.php?oldid="+str(rev),
            "reference_tasks":build_reference_tasks(review_row),
            "reference_only":True,"identity_verified":False,"claim_verified":False,
            "publication_authorized":False}

def attach_reference(query,result,receipt):
    # Do not modify verified/live answers or introduce claims. An incomplete
    # answer remains UNKNOWN/CANDIDATE and therefore cannot pass QA on links.
    if (not isinstance(result,dict) or result.get("data_status") not in {"UNKNOWN","CANDIDATE"}
            or not isinstance(receipt,dict) or receipt.get("question")!=query.strip()
            or receipt.get("reference_only") is not True
            or receipt.get("claim_verified") is not False
            or receipt.get("publication_authorized") is not False):
        return result
    from knowledge_recognition import normalize
    from qa.persona_live_research import reference_rank,THEMES
    if receipt.get("domain") not in THEMES:
        return result
    rows=result.get("subjects") or result.get("places") or []
    if not any(isinstance(row,dict) and
               (row.get("entity_id")==receipt.get("entity_id") or
                (not row.get("entity_id") and normalize(row.get("name"))==normalize(receipt.get("subject"))))
               for row in rows):
        return result
    title=receipt.get("title");rev=receipt.get("revision")
    if (not isinstance(title,str) or not 0<len(title)<=250 or any(ord(c)<32 for c in title)
            or reference_rank(title,receipt.get("subject"),receipt["domain"]) is None
            or type(rev) is not int or not 0<rev<10**16):
        return result
    url="https://vi.wikipedia.org/w/index.php?oldid="+str(rev)
    return {**result,"answer":str(result.get("answer") or "")+
            "\nTài liệu tham khảo đã tìm thấy: "+title+" (Wikipedia). Chưa đủ căn cứ xác nhận nội dung bạn hỏi.",
            "research_references":[{"title":title,"source_url":url,"status":"REVIEW_REQUIRED",
                                    "verified":False,"publication_authorized":False}]}
