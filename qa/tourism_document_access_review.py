"""Offline access-review queue for retained public tourism document leads.

No network, provider permissions, evidence verification or publication.
An access-review task is not an authorized research request.
"""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

def require(ok, message):
    if not ok:
        raise ValueError(message)

def plan(report):
    require(report.get("policy")=="RETAINED_TOURISM_PUBLISHER_DISCOVERY_QA"
            and report.get("revision_match") is True
            and report.get("state")=="ACCESS_REVIEW_REQUIRED"
            and all(report.get(k)==0 for k in ("publisher_reads","independent_evidence_verified",
                                               "published","external_ai_calls","production_writes")),
            "invalid discovery checkpoint")
    task=report.get("task_id")
    require(isinstance(task,str) and re.fullmatch(r"r:[0-9a-f]{20}",task),"invalid task")
    rows=report.get("rows")
    require(isinstance(rows,list) and 0<len(rows)<=30 and report.get("publisher_leads")==len(rows),
            "invalid lead count")
    queue=[]
    seen=set()
    for lead in rows:
        require(isinstance(lead,dict) and lead.get("state")=="HOLD_DOCUMENT_ACCESS_AND_SCOPE_REVIEW"
                and all(lead.get(k) is False for k in ("read_authorized","independence_verified","claim_verified"))
                and all(lead.get(k)=="UNREVIEWED" for k in ("access_policy","reuse_policy","redirect_status","document_scope")),
                "unexpected lead authorization")
        url=lead.get("document_locator")
        require(isinstance(url,str) and len(url)<=1000,"invalid locator")
        parsed=urlsplit(url)
        host=parsed.hostname or ""
        require(host==lead.get("publisher_host")
                and (host.endswith(".gov.vn") or host=="unesco.org" or host.endswith(".unesco.org"))
                and parsed.scheme in {"http","https"} and parsed.netloc==host
                and not parsed.query and not parsed.fragment
                and re.fullmatch(r"/[A-Za-z0-9._~/-]+",parsed.path)
                and not any(x in {".",".."} for x in parsed.path.split("/")),
                "unsafe document locator")
        digest=hashlib.sha256(url.encode()).hexdigest()
        require(digest==lead.get("link_sha256") and digest not in seen,"invalid/duplicate document fingerprint")
        seen.add(digest)
        legacy=parsed.scheme=="http"
        require(lead.get("transport_review")==("LEGACY_HTTP_HELD" if legacy else "HTTPS_UNREVIEWED"),
                "inconsistent transport review")
        work_id=hashlib.sha256((task+":"+digest).encode()).hexdigest()
        queue.append({"work_id":work_id,"task_id":task,"publisher_host":host,
                      "document_fingerprint":digest,
                      "next_action":"REVIEW_CANONICAL_HTTPS_DOCUMENT" if legacy else "REVIEW_DOCUMENT_ACCESS_POLICY",
                      "required_checks":["CANONICAL_DOCUMENT","PUBLISHER_AND_TERMS","ACCESS_POLICY",
                                         "CLAIM_SCOPE","SOURCE_INDEPENDENCE"],
                      "state":"HELD_FOR_REVIEW","read_authorized":False,
                      "claim_verified":False,"publication_authorized":False})
    return {"policy":"TOURISM_DOCUMENT_ACCESS_REVIEW_QUEUE_QA","rows":queue,"pending_reviews":len(queue),
            "authorized_reads":0,"source_calls":0,"verified_claims":0,"published":0}

def main():
    path=Path("retained-publisher/retained-tourism-publishers.json")
    require(path.is_file() and path.stat().st_size<=1048576,"missing bounded discovery artifact")
    report=json.loads(path.read_text(encoding="utf-8"))
    out=plan(report)
    require(out==plan(json.loads(json.dumps(report))),"queue replay changed")
    for bad in ({**report,"published":1},
                {**report,"rows":[{**report["rows"][0],"read_authorized":True}], "publisher_leads":1}):
        try:
            plan(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("unsafe checkpoint accepted")
    target=Path("qa-results/tourism-document-access-review.json")
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in out.items() if k!="rows"}))
if __name__=="__main__":
    main()
