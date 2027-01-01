"""Bounded context for a single destination's unqualified history.

An approved property can supply background explicitly about its city. This
edge is directional, not an alias. The property retains its own evidence ID.
"""
import os
import re

from knowledge_claims import claim_source_urls
from knowledge_recognition import normalize
from reviewed_overview import _supported

_GENERAL = re.compile(
    r"(?:(?:xin|hay|vui long|ban|cho toi hoi|giup toi|toi muon|tim hieu|ke|tom tat|"
    r"gioi thieu|soan|viet|loi|bai|thuyet minh|tren xe|tai diem|sinh dong|"
    r"khoang|trong|[1-9]\d? phut|ve) )*lich su (?:cua )?"
    r"zzsubjectboundaryzz(?: zzsubjectboundaryzz)*(?: la gi| nhu the nao| ra sao)?"
    r"(?: nhe| a| giup toi)?"
)


def broad_history(masked, primary):
    return primary in ("HISTORY", "GUIDE_SCRIPT") and bool(_GENERAL.fullmatch(normalize(masked, fold=True)))


def _property(identity):
    """Require both existing attraction and WHC registries to agree on the link."""
    from answer_recovery import _HERITAGE, _SIGHTS
    city_id, name = identity
    sight = _SIGHTS.get(city_id)
    if not sight:
        return None
    site_id, site, title = sight
    listing = _HERITAGE.get(site.casefold())
    if (site == title and site_id != city_id and site.endswith(" " + name) and listing
            and listing[1:] == (site_id, site, city_id)):
        return site_id, site, listing[0]


def _single(index, identity, topic, domain):
    eid, name = identity
    rows = index.get((eid, topic), ())
    if not isinstance(rows, (list, tuple)) or len(rows) != 1:
        return None
    row = rows[0]
    if (not isinstance(row, dict) or row.get("entity_id") != eid or row.get("entity") != name
            or row.get("topic_id") != topic or row.get("domain") != domain
            or row.get("publication_authorized") is not True or row.get("related_entity_id")
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or not isinstance(row.get("value"), str) or not 0 < len(row["value"]) <= 600
            or not _supported(row)):
        return None
    return row


def contextual_plan(plan, index, taxonomy):
    """Each additional job still passes native conflict, revision and source checks."""
    if (os.getenv("HDVIA_AUTOMATION_STOP") != "0" or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or plan.get("action") not in {"GUIDE_SCRIPT", "LOOKUP"}
            or plan.get("scope_mode") != "SHARED" or plan.get("topics") != ["topic:09"]
            or plan.get("excluded_topics") or plan.get("year") or plan.get("time_unresolved")
            or plan.get("causal_scope_gap") or plan.get("response_focus_gap")
            or len(plan["jobs"]) != 1):
        return None
    anchor = plan["jobs"][0]
    subject = anchor["entity"]
    if (not anchor.get("broad_history") or anchor.get("strict") or anchor.get("hold")
            or not subject.get("is_geographic") or subject.get("entity_type") != "DESTINATION"):
        return None
    identity = subject["entity_id"], subject["name"]
    history = _single(index, identity, "topic:09", "HISTORY")
    if not history or history["entity"] not in history["value"]:
        return None
    context = []
    if link := _property(identity):
        eid, site, listing = link
        background = _single(index, (eid, site), "overview", "DESTINATION")
        if (background and background["knowledge_id"] == f"whc:unesco-{listing}:overview"
                and set(claim_source_urls(background)) == {f"https://whc.unesco.org/en/list/{listing}"}
                and re.match(r"Từ thế kỷ [IVX]+ đến [IVX]+, " + re.escape(identity[1]) + r" là ",
                             background["value"])):
            context.append({"entity": {"entity_id": eid, "name": site}, "strict": True,
                            "facet": "overview", "label": "Bối cảnh lịch sử"})
    event = _single(index, identity, "topic:12", "HISTORY")
    if (event and event["value"] != history["value"]
            and re.search(r"(?<!\w)" + re.escape(identity[1]) + r"(?!\w)", event["value"])
            and re.match(r"(?:(?:Đầu|Giữa|Cuối) thế kỷ [IVX]+|Năm [1-9]\d{2,3})\b", event["value"])):
        context.append({"entity": subject, "strict": True,
                        "facet": "topic:12", "label": taxonomy["topic:12"][1]})
    if context:
        return {**plan, "jobs": [*context, anchor], "historical_context": True}
