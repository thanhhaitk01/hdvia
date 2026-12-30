"""Bounded, offline intake quality review. Neither scores nor candidates publish.

Each batch preserves every intake ID. Exact fingerprints preserve accents and
numeric qualifiers; MinHash/LSH only proposes review pairs. Reviewed source
edges are revision-bound, and a URL on raw intake is never proof.
"""
from collections import Counter, defaultdict
from datetime import datetime, date
from urllib.parse import urlsplit
from hashlib import sha256, blake2b
import argparse
import json
import re
import unicodedata
from pathlib import Path

from knowledge_claims import (claim_citations, explicit_topic_id, has_public_evidence,
                              latest_claims, public_source_url, validate_ledger_record, claim_revision)

VERSION="hdvia-intake-quality-2"
MAX_ROWS=2000
MAX_TEXT=4096
MAX_PORTION=64
MAX_PROOF=5000
PRIME=(1<<61)-1
PERMUTATIONS=tuple((int.from_bytes(sha256(f"a{i}".encode()).digest()[:8],"big")%(PRIME-1)+1,
                    int.from_bytes(sha256(f"b{i}".encode()).digest()[:8],"big")%PRIME)
                   for i in range(48))

def _text(x,limit=MAX_TEXT):
    return isinstance(x,str) and 0<len(x.strip())<=limit and len(x)<=limit

def _norm(x):
    return " ".join(unicodedata.normalize("NFC",x).casefold().split()) if isinstance(x,str) else ""

def _hash(x):
    return sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,
                             separators=(",",":")).encode()).hexdigest()

def _strict_dict(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError("Duplicate JSON key")
        d[k]=v
    return d

def _reject_constant(_):
    raise ValueError("Non-finite JSON")

def _decode(raw):
    if not isinstance(raw,str) or len(raw)>65536:
        raise ValueError("Invalid payload size/type")
    p=json.loads(raw,object_pairs_hook=_strict_dict,parse_constant=_reject_constant)
    if not isinstance(p,dict):raise ValueError("Not an object")
    return p

def _urls(p):
    leads=set()
    for k in ("sources","provenance","source","source_url","evidence","citations"):
        values=p.get(k)
        if not isinstance(values,list):values=[values]
        for item in values[:MAX_PORTION]:
            url=(item.get("url") or item.get("source_url")) if isinstance(item,dict) else item
            if public_source_url(url) and len(url)<=2048:
                leads.add(url)
    return leads

def _source_packet(p,urls,now):
    if not urls:return "NO_URL"
    if all(urlsplit(url).path.rstrip("/").endswith("/collection.json") for url in urls):
        return "COLLECTION_METADATA_ONLY"
    if not (_text(p.get("publisher"),256) and _text(p.get("locator"),1024)):
        return "URL_LEAD_ONLY"
    try:
        raw=p.get("accessed_on")
        day=date.fromisoformat(raw)
        if day.isoformat()!=raw or day>now.date():raise ValueError
    except (TypeError,ValueError):return "METADATA_DATE_INVALID"
    return "LOCATOR_PRESENT_UNVERIFIED"

def _reviewed_index(approved,now):
    if len(approved)>MAX_PROOF:raise ValueError("Approved snapshot exceeds bound")
    index=defaultdict(list);edges=set();entities=set();claims=set();sources=set()
    versions={}
    for row in approved:
        key=(validate_ledger_record(row),claim_revision(row))
        if key in versions and versions[key]!=row:raise ValueError("Conflicting reviewed revision")
        versions[key]=row
    latest=latest_claims(row for _,row in sorted(versions.items()))
    for kid,row in sorted(latest.items()):
        if (row.get("publication_authorized") is not True or
            row.get("publication_status")!="APPROVED_FOR_PUBLICATION" or
            row.get("rights_status")!="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION" or
            row.get("curator_approved_for_publication") is not True or
            row.get("identity_resolution_status") not in {"SAME_ENTITY_CONFIRMED","DISTINCT_ENTITY_CONFIRMED"} or
            row.get("conflicts") or row.get("conflict_count") or
            type(row.get("revision")) is not int or not has_public_evidence(row,now=now)):
            continue
        cites=claim_citations(row)
        urls=sorted({c.get("url") or c.get("source_url") for c in cites})
        if (not urls or set(urls)!=set(row["sources"]) or
            any(c.get("revision")!=row["revision"] or c.get("entity_id")!=row["entity_id"] or
                c.get("topic_id")!=row["topic_id"] or c.get("conflicts") or c.get("conflict_count") or
                not c.get("source") or not c.get("locator") or
                c.get("review_method") not in {"PUBLISHER_PAGE_TEXT","PUBLISHER_PDF_VISUAL"}
                for c in cites)):
            continue
        ref={"knowledge_id":kid,"revision":row["revision"],"source_urls":urls}
        claim=(kid,row["revision"])
        claims.add(claim);entities.add(row["entity_id"]);sources.update(urls)
        for url in urls:edges.add((claim,url))
        if row.get("related_entity_id"):entities.add(row["related_entity_id"])
        if _text(row.get("question")) and _text(row.get("value")):
            key=(row["entity_id"],row["topic_id"],row.get("related_entity_id"),
                 _norm(row.get("entity")),_norm(row.get("domain")),_norm(row["question"]))
            index[key].append((_norm(row["value"]),ref))
    return index,{"reviewed_claims":len(claims),"entity_nodes":len(entities),
                  "source_urls":len(sources),"claim_source_edges":len(edges),
                  "not_admitted_to_strict_review_graph":len(latest)-len(claims),
                  "relation_inference":False}

def _observed_gap_scopes(gaps):
    """Bind independent observed probe hashes to a single recognised identity.

    The probe is an acquisition *hint*. Never reinterpret nearby relations as
    plain geography, force architecture for an either/or question, or promote
    a scope when any observation says the topic exists in the snapshot.
    """
    from qa.retrieval_diagnostics import scope_key, diagnose_topics
    from knowledge_recognition import recognize
    observed=defaultdict(set);priorities=defaultdict(set)
    for gap in gaps:
        if not isinstance(gap,dict) or type(gap.get("ok")) is not bool:continue
        query=gap.get("query")
        place,domain=map(_norm,(gap.get("entity_name"),gap.get("domain")))
        if not _text(query) or not place or not domain:continue
        audit=gap.get("independent_audit")
        if not isinstance(audit,dict):continue
        d=audit.get("retrieval")
        if not isinstance(d,dict) or d.get("availability")!="OBSERVED":continue
        probes=d.get("probes")
        if not isinstance(probes,list) or len(probes)>MAX_PORTION:continue
        identity=recognize(query);entities=identity.get("entities",[])
        if (len(entities)!=1 or identity.get("ambiguities") or identity.get("unresolved_specific")):continue
        entity=entities[0];eid=entity.get("entity_id")
        if (not _text(eid,256) or not entity.get("is_geographic") or _norm(entity.get("name"))!=place
                or entity.get("recognition_status") not in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}):continue
        extras=audit.get("topics",[])
        if not isinstance(extras,list) or len(extras)>MAX_PORTION:continue
        topics=diagnose_topics(query,{t for t in extras if explicit_topic_id(t)})
        for probe in probes:
            if not isinstance(probe,dict):continue
            topic=probe.get("topic");present=probe.get("in_snapshot");shown=probe.get("delivered")
            if (not explicit_topic_id(topic) or topic not in topics or probe.get("scope") is not None
                    or probe.get("scope_key")!=scope_key(eid,topic,None)
                    or type(present) is not bool or type(shown) is not bool or (shown and not present)):
                continue
            key=(eid,topic);observed[key].add(present)
            if (not gap["ok"] and not present and not shown and d.get("stage") in {"NO_CANDIDATE","CANDIDATE_NOT_SHOWN"}
                    and not (topic=="topic:27" and d.get("alternative_scope_hint")=="ARCHITECTURE_OR_LANDSCAPE_REVIEW")):
                priorities[key].add((place,domain,eid,topic))
    return {item for key,items in priorities.items() if observed[key]=={False} for item in items}

def _gap_keys(gaps):
    if len(gaps)>5000:raise ValueError("Gap list exceeds bound")
    exact=set();broad=set();scoped=set()
    for gap in gaps:
        if not isinstance(gap,dict) or gap.get("ok") is not False:continue
        place,domain,q=map(_norm,(gap.get("entity_name"),gap.get("domain"),gap.get("query")))
        if place and domain and q:
            exact.add((place,domain,q));broad.add((place,domain))
            missing=gap.get("missing_scopes",[])
            if isinstance(missing,list):
                for m in missing[:MAX_PORTION]:
                    if (isinstance(m,dict) and m.get("state")=="REQUESTED_UNCONFIRMED"
                            and _text(m.get("entity_id"),256) and explicit_topic_id(m.get("topic_id"))):
                        scoped.add((place,domain,m["entity_id"],m["topic_id"]))
    return exact,broad,scoped,_observed_gap_scopes(gaps)

def _scope(row,p):
    # Never use place labels alone as identity. A separate proposed relation
    # has a different scope and must be checked independently.
    eid=p.get("entity_id");topic=p.get("topic_id");related=p.get("related_entity_id")
    if not (_text(eid,256) and not eid.casefold().startswith("pending:") and explicit_topic_id(topic) and
            (related is None or (_text(related,256) and not related.casefold().startswith("pending:")))):
        return None
    return (eid,topic,related,_norm(row["place"]),_norm(row["domain"]),_norm(row["question"]))

def _place_reference(place,p,cache):
    """Exact registered place hint only, never the subject of the proposition."""
    from knowledge_recognition import recognize
    if place not in cache:
        r=recognize(place)
        entities=r.get("entities",[])
        cache[place]=(entities[0] if len(entities)==1 and not r.get("ambiguities")
                      and not r.get("unresolved_specific") and entities[0].get("is_geographic")
                      and _norm(entities[0].get("name"))==_norm(place)
                      and entities[0].get("recognition_status")!="PENDING_OFFICIAL_RECONCILIATION" else None)
    e=cache[place]
    codes=p.get("province_codes")
    if codes is not None and (not isinstance(codes,list) or not codes or len(codes)>34 or
                              any(not isinstance(x,str) or not re.fullmatch(r"[0-9]{2}",x) for x in codes)):
        return None,"INVALID_PROVINCE_CODES"
    if e is None:return None,None
    code=e.get("admin_code")
    if not code and re.fullmatch(r"adm:[0-9]{2}",e["entity_id"]):code=e["entity_id"][4:]
    if codes is not None and code is not None and code not in codes:
        return None,"PLACE_CODE_CONFLICT"
    return e["entity_id"],None

def _qualifiers(q):
    # Block numeric/negation drift. Other possible drift remains a review lead,
    # not an equivalence conclusion.
    return tuple(re.findall(r"\d+(?:[.,:/-]\d+)*|\b(?:không|chưa|trước|sau|cũ|mới)\b",q))

def _shingles(q):
    words=re.findall(r"[^\W_]+",q)
    return {tuple(words[i:i+2]) for i in range(len(words)-1)}

def _signature(shingles):
    values=[int.from_bytes(blake2b(" ".join(s).encode(),digest_size=8).digest(),"big")%PRIME
            for s in shingles]
    return tuple(min((a*x+b)%PRIME for x in values) for a,b in PERMUTATIONS)

def _near_pairs(items):
    buckets=defaultdict(list);sets={};overflows=0;comparisons=0;links=defaultdict(set)
    for ident,block,q in items:
        sh=_shingles(q)
        if len(sh)<6:continue
        sets[ident]=sh
        sig=_signature(sh)
        for i in range(0,len(sig),3):
            key=(block,i,sig[i:i+3])
            bucket=buckets[key]
            if len(bucket)<MAX_PORTION:bucket.append(ident)
            elif len(bucket)==MAX_PORTION:bucket.append(None);overflows+=1
    seen=set();budgets=Counter()
    for ids in buckets.values():
        # Hot buckets are not silently treated as duplicates.
        if ids[-1] is None:continue
        for i,a in enumerate(ids):
            for b in ids[i+1:]:
                pair=(a,b)
                if pair in seen or budgets[a]>=128 or budgets[b]>=128:continue
                seen.add(pair);budgets[a]+=1;budgets[b]+=1;comparisons+=1
                if len(links[a])>=8 or len(links[b])>=8:continue
                ratio=len(sets[a]&sets[b])/len(sets[a]|sets[b])
                if .65<=ratio<1:links[a].add(b);links[b].add(a)
    return links,overflows,comparisons

def audit_intake(rows,*,approved=(),gaps=(),now):
    if (not isinstance(rows,(list,tuple)) or len(rows)>MAX_ROWS or
            not isinstance(now,datetime) or now.tzinfo is None):
        raise ValueError("Bounded intake and frozen instant required")
    approved_index,graph=_reviewed_index(approved,now)
    exact_gaps,broad_gaps,scoped_gaps,observed_gaps=_gap_keys(gaps)
    seen=set();records=[];exact=defaultdict(list);variants=defaultdict(set);blocks=[]
    counts=Counter();place_cache={}
    for row in sorted(rows,key=lambda x:str(x.get("id")) if isinstance(x,dict) else ""):
        if not isinstance(row,dict):raise ValueError("Invalid row container")
        ident=str(row.get("id",""))
        if not re.fullmatch(r"[0-9]{1,20}",ident) or ident in seen:
            raise ValueError("Invalid/duplicate intake ID")
        seen.add(ident);counts["total"]+=1
        out={"id":ident,"lane":"MALFORMED","reasons":[],"gap_priority":"NONE",
             "source_lead_count":0,"source_packet_state":"NOT_CHECKED","place_reference_hint":None,"reviewed_refs":[],"evidence_relation":"UNKNOWN","exact_duplicate_group":None,
             "same_question_variant":False,"near_duplicate_ids":[],
             "review_only":True,"publication_authorized":False,"execution_authorized":False}
        records.append(out)
        try:p=_decode(row.get("payload_json"))
        except (TypeError,ValueError,RecursionError):
            out["reasons"]=["INVALID_PAYLOAD"];continue
        if not all(_text(row.get(k),MAX_TEXT if k=="question" else 256)
                   for k in ("question","place","domain")) or not _text(p.get("content")):
            out["reasons"]=["MISSING_OR_OVERSIZE_FIELD"];continue
        if (row.get("status")!="CANDIDATE" or p.get("status")!="CANDIDATE" or
                p.get("review_only") is not True or p.get("manual_review_required") is not True or
                p.get("publication_authorized") is not False or p.get("execution_authorized") is not False):
            out.update(lane="HOLD_POLICY",reasons=["REVIEW_BOUNDARY_NOT_EXPLICIT"]);continue
        q,place,domain,content=map(_norm,(row["question"],row["place"],row["domain"],p["content"]))
        scope=_scope(row,p)
        # If explicit scope fields are incomplete, keep a separate fingerprint
        # using the raw qualified scope; never infer or merge an entity.
        rawscope=tuple(_norm(p.get(k)) for k in ("entity_id","topic_id","related_entity_id"))
        key=(place,domain,rawscope,q)
        fh=_hash([key,content]);exact[fh].append(out);variants[key].add(content)
        out["_variant_key"]=key
        blocks.append((ident,(place,domain,rawscope,_qualifiers(q)),q))
        urls=_urls(p);out["source_lead_count"]=len(urls)
        out["source_packet_state"]=_source_packet(p,urls,now)
        if not urls:out["reasons"].append("NO_SOURCE_URL_LEAD");counts["missing_source"]+=1
        if p.get("rights_status")!="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION":
            out["reasons"].append("RIGHTS_NOT_CONFIRMED");counts["rights_pending"]+=1
        if any(isinstance(p.get(k),str) and p[k].casefold().startswith("pending:") for k in ("entity_id","related_entity_id")):
            out["reasons"].append("PENDING_IDENTITY_NOT_CANONICAL");counts["pending_identity"]+=1
        if scope is None:out["reasons"].append("EXACT_IDENTITY_TOPIC_NOT_CONFIRMED");counts["scope_missing"]+=1
        if (place,domain,q) in exact_gaps:out["gap_priority"]="EXACT_QUESTION"
        elif (place,domain) in broad_gaps:out["gap_priority"]="PLACE_DOMAIN_ONLY"
        hint,issue=_place_reference(row["place"],p,place_cache)
        out["place_reference_hint"]=hint
        if hint:counts["place_reference_hints"]+=1
        if out["gap_priority"]!="EXACT_QUESTION":
            if scope and (place,domain,scope[0],scope[1]) in scoped_gaps:
                out["gap_priority"]="EXACT_SCOPE_PROPOSAL"
            elif hint and explicit_topic_id(p.get("topic_id")) and (place,domain,hint,p["topic_id"]) in scoped_gaps:
                out["gap_priority"]="PLACE_TOPIC_HINT"
            elif scope and (place,domain,scope[0],scope[1]) in observed_gaps:
                out["gap_priority"]="INDEPENDENT_SCOPE_PROPOSAL"
            elif (hint and explicit_topic_id(p.get("topic_id")) and
                  (not p.get("entity_id") or (isinstance(p["entity_id"],str) and
                   (p["entity_id"].casefold().startswith("pending:") or p["entity_id"]==hint))) and
                  (place,domain,hint,p["topic_id"]) in observed_gaps):
                out["gap_priority"]="INDEPENDENT_PLACE_TOPIC_HINT"
        if issue:
            out["reasons"].append(issue);out["lane"]="HOLD_IDENTITY_CONFLICT";continue
        matches=approved_index.get(scope,[]) if scope is not None else []
        if matches:
            out["reviewed_refs"]=[ref for _,ref in matches[:MAX_PORTION]]
            out["lane"]=("RECONCILE_EXISTING" if len(matches)<=MAX_PORTION and all(v==content for v,_ in matches)
                         else "REVIEW_CONFLICT")
            if out["lane"]=="RECONCILE_EXISTING":
                out["evidence_relation"]="REVIEWED_LITERAL_MATCH"
            else:
                from qa.claim_review import premise_check
                out["evidence_relation"]=("POTENTIAL_LITERAL_CONTRADICTION"
                    if any(premise_check(v,content)=="CONTRADICTED" for v,_ in matches[:MAX_PORTION])
                    else "SAME_SCOPE_VALUE_VARIANT")
        elif not urls:out["lane"]="NEEDS_SOURCE"
        elif out["source_packet_state"]=="COLLECTION_METADATA_ONLY":out["lane"]="NEEDS_RECORD_SOURCE"
        elif "RIGHTS_NOT_CONFIRMED" in out["reasons"]:out["lane"]="NEEDS_RIGHTS"
        elif scope is None:out["lane"]="NEEDS_IDENTITY_SCOPE"
        else:out["lane"]="NEEDS_PASSAGE_REVIEW"
    for fh,group in exact.items():
        if len(group)>1:
            for out in group:out["exact_duplicate_group"]=fh
    links,overflows,comparisons=_near_pairs(blocks)
    for out in records:
        key=out.pop("_variant_key",None)
        out["same_question_variant"]=key is not None and len(variants[key])>1
        out["near_duplicate_ids"]=sorted(links.get(out["id"],()))
    lanes=Counter(r["lane"] for r in records)
    # Priority is an explicit review ordering, never the independent grade.
    order={"MALFORMED":0,"HOLD_POLICY":1,"HOLD_IDENTITY_CONFLICT":1,"REVIEW_CONFLICT":2,"RECONCILE_EXISTING":3,
           "NEEDS_SOURCE":8,"NEEDS_RECORD_SOURCE":7,"NEEDS_RIGHTS":4,"NEEDS_IDENTITY_SCOPE":5,"NEEDS_PASSAGE_REVIEW":6}
    gap_rank={"EXACT_QUESTION":0,"EXACT_SCOPE_PROPOSAL":1,"PLACE_TOPIC_HINT":2,"INDEPENDENT_SCOPE_PROPOSAL":3,"INDEPENDENT_PLACE_TOPIC_HINT":4,"PLACE_DOMAIN_ONLY":5,"NONE":6}
    records.sort(key=lambda r:(0 if r["lane"] in {"MALFORMED","HOLD_POLICY","HOLD_IDENTITY_CONFLICT","REVIEW_CONFLICT"} else 1,
                               gap_rank[r["gap_priority"]],order[r["lane"]],int(r["id"])))
    for k in ("missing_source","rights_pending","scope_missing","place_reference_hints","pending_identity"):counts.setdefault(k,0)
    counts.update({"exact_duplicate_members":sum(bool(r["exact_duplicate_group"]) for r in records),
        "same_question_variant_members":sum(r["same_question_variant"] for r in records),
        "near_duplicate_members":sum(bool(r["near_duplicate_ids"]) for r in records)})
    return {"version":VERSION,"as_of":now.isoformat(),"counts":dict(counts),"lanes":dict(lanes),
            "source_packet_states":dict(Counter(r["source_packet_state"] for r in records)),
            "provenance":graph,"near_pair_comparisons":comparisons,"hot_buckets_held":overflows,
            "records":records,"published":0,"score_effect":False,"review_only":True,
            "publication_authorized":False,"execution_authorized":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates",type=Path);parser.add_argument("approved",type=Path)
    parser.add_argument("selfqa",type=Path);parser.add_argument("output",type=Path)
    parser.add_argument("--as-of",required=True)
    args=parser.parse_args()
    def read(path):
        with path.open("rb") as f:data=f.read(20_000_001)
        if len(data)>20_000_000:raise ValueError("Review input too large")
        return json.loads(data,object_pairs_hook=_strict_dict,parse_constant=_reject_constant)
    candidates,approved,selfqa=map(read,(args.candidates,args.approved,args.selfqa))
    result=audit_intake(candidates,approved=approved["facts"],gaps=selfqa["quality_checks"],
                        now=datetime.fromisoformat(args.as_of.replace("Z","+00:00")))
    # New file only; never replace evidence, source, or release-score files.
    with args.output.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print("INTAKE_REVIEW",result["counts"],result["lanes"],result["provenance"])

if __name__=="__main__":
    main()
