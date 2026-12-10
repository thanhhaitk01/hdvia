"""Continue a retained public tourism reference to publisher discovery.

Only Wikimedia extlinks metadata is fetched, at most once. Publisher links
are held for scoped access review; links are NOT independent claim evidence.
No transport facility tasks, external publisher requests or publication.
"""
import json
import hashlib
import os
from pathlib import Path
from collections import Counter
import re
import sys
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from public_apis import PublicProvider
from source_registry import SOURCES
from hdvia_automation_control import require

def select_reference(report):
    require(report.get("policy")=="LIVE_PUBLIC_REFERENCE_RUNTIME_SMOKE"
            and report.get("production_ready") is False
            and report.get("external_ai_calls")==report.get("verified_claims")==report.get("published_claims")==0
            and report.get("production_writes")==0
            and report.get("identity_candidates")==1,"expected held public tourism identity candidate")
    rows=(report.get("read") or {}).get("rows",[])
    require(len(rows)==1,"expected one reviewed reference")
    row=rows[0]
    evidence=row.get("reference_assessment") or {}
    ref=evidence.get("reference_id")
    require(row.get("task_id")==report.get("task_id")
            and re.fullmatch(r"r:[0-9a-f]{20}",str(row.get("task_id","")))
            and re.fullmatch(r"gap:[0-9a-f]{24}",str(row.get("candidate_id","")))
            and row.get("observed_source_ids")==["wikipedia"]
            and row.get("action")=="REVIEW_IDENTITY_CANDIDATE"
            and row.get("claim_verified") is row.get("publication_authorized") is False
            and evidence.get("review_status")=="IDENTITY_CANDIDATE"
            and evidence.get("name_match") is evidence.get("locality_mention") is True
            and type(evidence.get("revision")) is int and evidence["revision"]>0
            and re.fullmatch(r"[0-9a-f]{64}",str(evidence.get("record_sha256","")))
            and isinstance(ref,str) and re.fullmatch(r"page:[1-9][0-9]{0,15}",ref)
            and row.get("reference_ids")==[ref]
            and report.get("selected_reference")==ref,"invalid retained tourism identity candidate")
    return row["task_id"],ref,evidence["revision"]

def leads(urls, diagnostics=None):
    diagnostics=diagnostics if diagnostics is not None else Counter()
    out=[]
    seen=set()
    for raw in urls[:30]:
        if not isinstance(raw,str) or len(raw)>1000 or any(c.isspace() or ord(c)<32 for c in raw):
            continue
        try:
            parsed=urlsplit(raw)
            host=(parsed.hostname or "").lower()
            if parsed.scheme not in {"http","https"} or parsed.username or parsed.password or parsed.port not in {None,80,443}: continue
        except ValueError:
            continue
        # Host suffix boundary, not a claim about publisher authenticity.
        if host=="unesco.org" or host.endswith(".unesco.org"):
            family="unesco_candidate"
        elif host.endswith(".gov.vn"):
            family="vietnam_public_sector_candidate"
        else:
            continue
        # Preserve only a narrowly scoped public document locator for review.
        # Do not retain credentials, query parameters, fragments or arbitrary
        # executable links. A locator is not an access grant.
        # Preserve legacy HTTP document references as held metadata only.
        # Never silently upgrade or follow them; a reviewer must establish
        # the actual HTTPS document and its access policy separately.
        if parsed.port not in ({None,443} if parsed.scheme=="https" else {None,80}):
            diagnostics["PORT_REJECTED"]+=1
            continue
        if not parsed.path or parsed.path=="/":
            diagnostics["NO_DOCUMENT_PATH"]+=1
            continue
        if len(parsed.path)>500 or "\\" in parsed.path or "%" in parsed.path or not re.fullmatch(r"/[A-Za-z0-9._~/-]+",parsed.path):
            diagnostics["UNSAFE_OR_UNSUPPORTED_PATH"]+=1
            continue
        if any(part in {".",".."} for part in parsed.path.split("/")):
            diagnostics["PATH_TRAVERSAL_REJECTED"]+=1
            continue
        locator=parsed.scheme+"://"+host+parsed.path
        digest=hashlib.sha256(locator.encode()).hexdigest()
        if digest in seen: continue
        seen.add(digest)
        out.append({"publisher_host":host,"family_hint":family,
                    "document_locator":locator,"link_sha256":digest,
                    "state":"HOLD_DOCUMENT_ACCESS_AND_SCOPE_REVIEW",
                    "access_policy":"UNREVIEWED","reuse_policy":"UNREVIEWED",
                    "redirect_status":"UNREVIEWED","document_scope":"UNREVIEWED",
                    "transport_review":"HTTPS_UNREVIEWED" if parsed.scheme=="https" else "LEGACY_HTTP_HELD",
                    "query_removed":bool(parsed.query),
                    "read_authorized":False,"independence_verified":False,"claim_verified":False})
    return out

def main():
    require(os.getenv("GITHUB_ACTIONS")=="true" and os.getenv("HDVIA_QA_INDEPENDENT_LEADS")=="1",
            "isolated CI only")
    # Offline rejection of misleading hostnames and duplicates.
    sample=leads(["https://example.gov.vn/a","https://example.gov.vn/a",
                  "https://unesco.org.evil.invalid/a","https://example.gov.vn@evil.invalid/a",
                  "https://www.unesco.org/a",
                  "https://example.gov.vn/a?tracking=secret#section",
                  "http://example.gov.vn/b","https://example.gov.vn/../admin",
                  "https://example.gov.vn/%2e%2e/admin"])
    require(len(sample)==3 and not any(x["read_authorized"] for x in sample),"publisher filter failed")
    require(sample[-1]["transport_review"]=="LEGACY_HTTP_HELD" and sample[-1]["document_locator"]=="http://example.gov.vn/b","legacy link must remain held")
    require(sample[0]["document_locator"]=="https://example.gov.vn/a"
            and all(x["access_policy"]==x["reuse_policy"]=="UNREVIEWED" for x in sample),"locator review boundary")
    path=Path("retained-runtime/live-runtime-research.json")
    require(path.is_file() and path.stat().st_size<=1048576,"missing retained tourism checkpoint")
    raw=path.read_bytes()
    task_id,ref,revision=select_reference(json.loads(raw))
    source=SOURCES["wikipedia"]
    require(source["policy"]=="ALLOWED_AUTO" and source["base_url"]=="https://vi.wikipedia.org/w/api.php"
            and not source.get("requires_key"),"source policy")
    provider=PublicProvider("wikipedia","https://vi.wikipedia.org",source["attribution"])
    page_id=ref.split(":")[1]
    result=provider.get("/w/api.php",{"action":"query","pageids":page_id,
                       "prop":"info|extlinks","ellimit":30,"format":"json"},
                       timeout=8,max_attempts=1,follow_redirects=False)
    data=result.get("data")
    query=data.get("query") if isinstance(data,dict) else None
    pages=query.get("pages") if isinstance(query,dict) else None
    page=pages.get(page_id) if isinstance(pages,dict) else None
    valid=(result.get("ok") is True and isinstance(page,dict)
           and page.get("pageid")==int(page_id) and page.get("lastrevid")==revision)
    diagnostics=Counter()
    rows=leads([x.get("*") for x in page.get("extlinks",[])[:30] if isinstance(x,dict)],diagnostics) if valid else []
    report={"policy":"RETAINED_TOURISM_PUBLISHER_DISCOVERY_QA",
            "task_id":task_id,"retained_reference":ref,"checkpoint_sha256":hashlib.sha256(raw).hexdigest(),
            "revision_match":valid,"source_calls":1,"http_attempts":result.get("attempts"),
            "publisher_leads":len(rows),"publisher_hosts":len({x["publisher_host"] for x in rows}),
            "legacy_http_held":sum(x["transport_review"]=="LEGACY_HTTP_HELD" for x in rows),
            "filter_diagnostics":dict(diagnostics),
            "publisher_reads":0,"independent_evidence_verified":0,"published":0,"external_ai_calls":0,
            "production_writes":0,"rows":rows,
            "state":"ACCESS_REVIEW_REQUIRED" if rows else "NO_SCOPED_LEADS" if valid else "REFERENCE_CHANGED_OR_UNAVAILABLE"}
    out=Path("qa-results/retained-tourism-publishers.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!="rows"}))
if __name__=="__main__":
    main()
