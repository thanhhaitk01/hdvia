"""HDVIA Knowledge Trust/Quality layer.

Scores provenance, freshness and corroboration without turning retrieved external
content into verified knowledge automatically.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict, Iterable
from urllib.parse import urlsplit

TRUSTED_DOMAIN_HINTS=("gov.vn","unesco.org","who.int","vietnamtourism.gov.vn")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")


def _age_days(value: Any) -> float | None:
    if not value: return None
    try:
        dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        age=(datetime.now(timezone.utc)-dt).total_seconds()/86400
        return age if age>=0 else None
    except Exception:
        return None


def _source_identity(source):
    """Return a host or an exact known provider label, never a substring."""
    s=str(source or "").strip().casefold()
    if not s or any(c.isspace() for c in s) and "://" in s:
        return ""
    try:
        parsed=urlsplit(s if "://" in s else "https://"+s)
        if (parsed.scheme in {"http","https"} and parsed.hostname and
                parsed.username is None and parsed.password is None and
                "." in parsed.hostname and not any(c.isspace() for c in parsed.hostname)):
            return parsed.hostname.rstrip(".")
    except ValueError:
        return ""
    labels={"wikipedia","wikipedia vi","wikipedia en","wikipedia tiếng việt","wikipedia tiếng anh","wikidata","openstreetmap","nominatim"}
    return s if s in labels else ""


def _under(host, domain):
    return host == domain or host.endswith("."+domain)


def source_score(source: str, source_type: str="") -> float:
    host=_source_identity(source)
    if any(_under(host,d) for d in TRUSTED_DOMAIN_HINTS): return .95
    if host in {"wikipedia","wikipedia vi","wikipedia en","wikipedia tiếng việt","wikipedia tiếng anh","wikidata"} or any(_under(host,d) for d in ("wikipedia.org","wikidata.org")): return .80
    if host in {"openstreetmap","nominatim"} or _under(host,"openstreetmap.org"): return .75
    # A self-declared source type is not provenance.
    return .50


def assess(entry: Dict[str,Any], corroborating_sources: Iterable[str]=()) -> Dict[str,Any]:
    source=str(entry.get("source") or "")
    stype=str(entry.get("source_type") or "")
    base=source_score(source,stype)
    age=_age_days(entry.get("updated_at") or entry.get("collected_at") or entry.get("validated_at"))
    freshness=.55 if age is None else (1.0 if age<=30 else .9 if age<=180 else .75 if age<=365 else .55)
    identities={identity for x in corroborating_sources if (identity:=_source_identity(x))}
    corroborated=len(identities)
    # Multiple URLs from one publisher are not independent corroboration.
    # This remains a source-diversity proxy, not semantic agreement.
    source_identity=_source_identity(source)
    distinct_sources=identities-{source_identity}
    corroboration=min(.15, len(distinct_sources)*.05)
    score=min(1.0, round(base*.65+freshness*.25+corroboration,3))
    status="HIGH" if score>=.85 else "MEDIUM" if score>=.65 else "LOW"
    return {"score":score,"status":status,"source_score":base,"freshness_score":round(freshness,3),"corroboration_count":corroborated,"assessed_at":now()}
