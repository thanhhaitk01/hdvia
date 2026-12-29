"""Current reviewed alert matching for explicit programme windows and routes.

Interval overlap describes a planned window, not the actual time of travel
or arrival at a particular point. No match never implies safe conditions.
"""
from datetime import date, datetime, time, timedelta, timezone
import re
import unicodedata
from weather_tour_analysis import LOCAL


def _clock(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        return None
    return time.fromisoformat(value)


def _day(value):
    try:
        parsed = date.fromisoformat(value)
        return parsed if parsed.isoformat() == value else None
    except (TypeError, ValueError):
        return None


def _stamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.utcoffset() is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


def programme_window(segment, target_date):
    """Only an explicit, single, nonoptional same-day window can be compared."""
    day = _day(target_date)
    begin, end = _clock(segment.get("start")), _clock(segment.get("end"))
    if (not day or not begin or not end or begin >= end or segment.get("choice")
            or segment.get("time_scope") != "EVENT_WINDOW"
            or len(segment.get("modes") or []) != 1):
        return None
    return datetime.combine(day, begin, LOCAL), datetime.combine(day, end, LOCAL)


def review_alert_windows(segment, target_date, alerts, entity_ids):
    """Reviewed alert rows come exclusively from active_alerts, not user inputs."""
    day = _day(target_date)
    window = programme_window(segment, target_date)
    results = []
    if not day:
        return results
    begin_day = datetime.combine(day, time(), LOCAL)
    end_day = begin_day + timedelta(days=1)
    for alert in alerts:
        if not isinstance(alert, dict) or alert.get("entity_id") not in entity_ids:
            continue
        start, end = _stamp(alert.get("valid_from")), _stamp(alert.get("valid_to"))
        if not start or not end or start >= end or not (start < end_day and begin_day < end):
            continue
        state = "PROGRAMME_WINDOW_UNCONFIRMED"
        if window:
            state = ("OVERLAPS_PROGRAMME_WINDOW" if start < window[1] and window[0] < end
                     else "OUTSIDE_PROGRAMME_WINDOW")
        results.append({"bulletin_id": alert.get("bulletin_id"),"revision": alert.get("revision"),
                        "entity_id": alert.get("entity_id"),"place":alert.get("place"),
                        "source_url":alert.get("source_url"),"valid_from":start.isoformat(),"valid_to":end.isoformat(),
                        "newer_revision_unconfirmed":bool(alert.get("newer_revision_unconfirmed")),
                        "state":state,"planned_window": [x.isoformat() for x in window] if window else None,
                        "passage_time_verified":False,"safety_clearance":False})
    return results


def alert_window_messages(matches, origin, destination):
    messages=[]
    if not origin or not destination:
        return messages
    phrases={"OVERLAPS_PROGRAMME_WINDOW":"hiệu lực bản tin giao với khung giờ dự kiến",
             "OUTSIDE_PROGRAMME_WINDOW":"hiệu lực bản tin không giao với khung giờ ghi trong chương trình",
             "PROGRAMME_WINDOW_UNCONFIRMED":"chưa đủ giờ riêng của chặng để đối chiếu"}
    for row in matches:
        state = row.get("state")
        if state not in phrases:
            continue
        messages.append(f"Chặng {origin} → {destination}, {row.get('place') or 'khu vực cảnh báo'}: "
                        + phrases[state] + "; chưa xác định giờ thực tế đi qua và không xác nhận an toàn."
                        + (" Phiên bản mới chưa được xác minh." if row.get("newer_revision_unconfirmed") else ""))
    return list(dict.fromkeys(messages))


def reviewed_corridor_alerts(review, segment, target_date, *, lookup):
    """Use exact province code and unique catalog name/alias from a verified route.

    Commune and unknown administrative codes remain unconfirmed. No spatial
    approximation, inferred polygon, or generalization from endpoints.
    """
    from province_data import PROVINCES_CURRENT
    base={"date":target_date,"state":"CORRIDOR_SCOPE_UNCONFIRMED","matches":[],
          "official_alerts":[],"messages":[],"safety_clearance":False,
          "passage_time_verified":False,"official_coverage_complete":False}
    if (not _day(target_date) or not isinstance(review,dict)
            or review.get("admin_level")!="province" or not review.get("crossing_source")
            or not review.get("route_sha256") or not review.get("boundary_sha256")):
        return base
    crossings=review.get("crossings")
    if not isinstance(crossings,list) or not 1<=len(crossings)<=256:
        return base
    def name_key(value):
        return " ".join(unicodedata.normalize("NFC",value).casefold().split()) if isinstance(value,str) else ""
    canonical={str(p["code"]):p for p in PROVINCES_CURRENT}
    owners={}
    for code,province in canonical.items():
        for label in [province["name"],*province.get("aliases",[])]:
            owners.setdefault(name_key(label),set()).add(code)
    scope={}
    unresolved=0
    for crossing in crossings:
        if not isinstance(crossing,dict):
            unresolved+=1
            continue
        code,name=crossing.get("code"),crossing.get("name")
        if not isinstance(code,str) or code not in canonical or owners.get(name_key(name))!={code}:
            unresolved+=1
            continue
        scope["adm:"+code]=canonical[code]["name"]
    if not scope:
        return base
    alerts=[]; messages=[]
    for eid,name in scope.items():
        record=lookup({"entity_id":eid,"name":name},target_date)
        alerts.extend(a for a in record.get("alerts",[]) if a.get("entity_id")==eid)
        messages.extend(record.get("messages",[]))
    matches=review_alert_windows(segment,target_date,alerts,set(scope))
    return {**base,"state":"MATCHING_REVIEWED_CORRIDOR_ALERT" if alerts else "OFFICIAL_COVERAGE_UNCONFIRMED",
            "route_sha256":review["route_sha256"],"boundary_sha256":review["boundary_sha256"],
            "matched_scope_count":len(scope),"unresolved_crossings":unresolved,
            "matches":matches,"official_alerts":alerts,"messages":list(dict.fromkeys(messages))}
