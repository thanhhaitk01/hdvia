"""Classify individual research questions, not whole destinations.

A profile may contain several lifecycles; a stable history fact never proves
current opening hours. Review targets are not assurances of source access.
"""
import re
from tourism_temporal_policy import policy_for

LIVE={"WEATHER":5/60,"TRAFFIC":5/60,"CURRENT_STATUS":1,"SAFETY":.25,"RISK":.25}
VERSIONED={"PRICE","OPENING_HOURS","SERVICE","ACCOMMODATION","ACCESSIBILITY","ENTRY","TOURISM_MANAGEMENT","CURRENT","ADMIN","PEOPLE","ECONOMY","ROUTE"}
DURABLE={"HISTORY","CULTURE","FOOD","ARCHITECTURE","RELIGION","PEOPLE_HISTORY","RELATIONSHIPS","HERITAGE_INSCRIPTION"}
TEMPORAL=re.compile(r"\b(?:hôm nay|ngày mai|tuần này|hiện tại|hiện nay|bây giờ|mới nhất|đang hoạt động|đang mở cửa|còn hiệu lực)\b")

def _exact_provincial_craft_topic(question):
    """Bare provincial craft facet: cultural examples, not operating status.

    Do not make all ECONOMY questions durable. Only the existing exact
    single-facet query shape qualifies; added time, service or commercial
    qualifiers continue through the ordinary versioned policy.
    """
    from province_data import PROVINCES_CURRENT, _lookup_key
    canonical={_lookup_key(p["name"]) for p in PROVINCES_CURRENT}
    # Accept the current official name and its short form. Do not include
    # the full alias index: it also contains historical provinces, towns
    # and individual destinations whose scope is not the whole province.
    names=canonical | {re.sub(r"^(?:tỉnh|thành phố)\s+","",name) for name in canonical}
    question=_lookup_key(question).rstrip("?.! ")
    return any(question==prefix+" "+name for prefix in ("làng nghề","nghề truyền thống")
               for name in names)


def classify(domain,question=""):
    domain=str(domain or "").strip().upper()
    q=" ".join(str(question or "").casefold().split())
    special=policy_for(domain,q)
    # Exact typed domain takes priority over incidental words in a question.
    if domain in LIVE:
        kind="LIVE_OBSERVATION"
        interval=LIVE[domain]
        mode="FETCH_CURRENT_PROVIDER_OR_REPORT_UNAVAILABLE"
        storage="TIMESTAMPED_OBSERVATION_NOT_PERMANENT_FACT"
    elif special and special.get("refresh_interval_hours"):
        kind="VERSIONED_FACT"
        interval=special["refresh_interval_hours"]
        mode="CHECK_EFFECTIVE_SCOPE_AND_LATEST_NOTICE"
        storage="RETAIN_PRIOR_REVISIONS"
    elif domain=="MEDIA":
        kind="IDENTITY_VERIFIED_MEDIA"
        interval=None
        mode="CHECK_EXACT_SUBJECT_PIXELS_AND_RIGHTS"
        storage="RETAIN_ASSET_IDENTITY_AND_LICENSE"
    elif domain=="ECONOMY" and _exact_provincial_craft_topic(q):
        kind="DURABLE_KNOWLEDGE"
        interval=None
        mode="RETRIEVE_VERIFIED_FACTS_REVIEW_CONTRADICTIONS"
        storage="RETAIN_PROVENANCE_AND_CORRECTIONS"
    elif special or domain in DURABLE:
        if not special and TEMPORAL.search(q):
            kind="MIXED_OR_UNRESOLVED"
            interval=24
            mode="SEPARATE_STABLE_FACT_FROM_CURRENT_REQUEST"
            storage="SEPARATE_FACTS_BY_SCOPE"
        else:
            kind="DURABLE_KNOWLEDGE"
            interval=None
            mode="RETRIEVE_VERIFIED_FACTS_REVIEW_CONTRADICTIONS"
            storage="RETAIN_PROVENANCE_AND_CORRECTIONS"
    elif domain in VERSIONED:
        kind="VERSIONED_FACT"
        interval=24 if domain in {"SERVICE","CURRENT","ACCOMMODATION","ACCESSIBILITY","ROUTE"} else 168
        mode="CHECK_EFFECTIVE_SCOPE_AND_LATEST_NOTICE"
        storage="RETAIN_PRIOR_REVISIONS"
    else:
        kind="MIXED_OR_UNRESOLVED"
        interval=24 if TEMPORAL.search(q) else None
        mode="SEPARATE_STABLE_FACT_FROM_CURRENT_REQUEST"
        storage="SEPARATE_FACTS_BY_SCOPE"
    return {"kind":kind,"review_interval_hours":interval,"retrieval":mode,
            "storage":storage,"require_exact_identity":True,"require_source_provenance":True,
            "may_auto_publish":False}


DIMENSION_DOMAINS={"weather":"WEATHER","distance":"ROUTE","history":"HISTORY",
                   "culture":"CULTURE","people":"PEOPLE","festival":"FESTIVAL",
                   "food":"FOOD","architecture":"ARCHITECTURE","price":"PRICE",
                   "opening_hours":"OPENING_HOURS","risk":"RISK","plan_b":"RISK",
                   "current":"CURRENT_STATUS","media":"MEDIA"}

def for_query(primary,dimensions,question):
    """Keep component policies separate, even for a multi-part request."""
    parts={}
    for dimension in dimensions:
        domain=DIMENSION_DOMAINS.get(dimension)
        # 'current' is often only a modifier of another requested fact.
        if dimension=="current" and len(dimensions)>1:
            continue
        if domain:
            # A dated history clause is not rendered live just because another
            # clause asks for a current tariff. Mixed queries retain each lane.
            context=question
            if len(dimensions)>1 and domain in DURABLE:
                context=""
            parts[dimension]=classify(domain,context)
    if not parts:
        parts[str(primary).lower()]=classify(primary,question)
    return {"primary":classify(primary,question),"components":parts,
            "allow_unverified_publication":False}


def source_review_due(domain,question,checked_at,*,now=None):
    from tourism_temporal_policy import review_due
    interval=classify(domain,question)["review_interval_hours"]
    return review_due({"refresh_interval_hours":interval},checked_at,now=now)
