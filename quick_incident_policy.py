"""HDVIA quick incident intake policy, isolated until persistence/auth acceptance.

No network, database writes, publication, role inference or location tracking.
The caller supplies an authenticated identity and server clock. A community
report is a review lead, not official traffic information.
"""
from datetime import datetime, timedelta, timezone
from math import isfinite
from uuid import UUID
import re

# Initial conservative review windows, not promises that roads reopen.
TRAFFIC_TTL = {
    "CONGESTION": 30, "ACCIDENT": 60, "ROAD_CLOSED": 120,
    "FLOOD": 60, "LANDSLIDE": 120, "VEHICLE_RESTRICTION": 120,
    "VENUE_CLOSED": 120, "CLEAR_REPORTED": 20,
}
SYSTEM_KINDS = frozenset({"LOGIN", "RESPONSE", "WRONG_INFORMATION", "IMAGE",
                          "JOURNEY", "PERFORMANCE", "MAP", "OTHER"})
SYSTEM_COMPONENTS = frozenset({"AUTH", "AI", "MEDIA", "JOURNEY", "MAP", "UI", "OTHER"})
ERROR_CODES = frozenset({"TIMEOUT", "UNAVAILABLE", "INVALID_RESPONSE",
                         "SERVER_ERROR", "CLIENT_ERROR", "UNKNOWN"})
MAX_LOCATION_AGE_SECONDS = 120
MAX_ACCURACY_METERS = 100
MIN_REPORT_INTERVAL_SECONDS = 20
MAX_REPORTS_PER_HOUR = 12

def _check(ok, message):
    if not ok:
        raise ValueError(message)

def _clock(value):
    _check(isinstance(value, datetime) and value.tzinfo is not None
           and value.utcoffset() is not None, "invalid server clock")
    return value.astimezone(timezone.utc)

def _stamp(value, *, timespec="auto"):
    # Keep fractional seconds for private intake and admin review cutoffs.
    # Whole-second UTC timestamps keep the legacy form for TEXT ordering.
    return _clock(value).isoformat(timespec=timespec)

def _id(value):
    _check(isinstance(value, str) and len(value) == 36, "invalid request id")
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        raise ValueError("invalid request id") from None
    _check(parsed.version == 4 and str(parsed) == value, "invalid request id")
    return value

def _number(value, low, high):
    _check(type(value) in (int, float) and isfinite(value) and low <= value <= high,
           "invalid location")
    return float(value)

def _location(value, now):
    _check(isinstance(value, dict) and set(value) ==
           {"lat", "lon", "accuracy_m", "captured_at", "consent"}, "invalid location envelope")
    _check(value["consent"] is True, "explicit location consent required")
    lat = _number(value["lat"], -90, 90)
    lon = _number(value["lon"], -180, 180)
    accuracy = _number(value["accuracy_m"], 0, MAX_ACCURACY_METERS)
    _check(isinstance(value["captured_at"], str) and len(value["captured_at"]) <= 40,
           "invalid location timestamp")
    try:
        captured = _clock(datetime.fromisoformat(value["captured_at"].replace("Z", "+00:00")))
    except (ValueError, TypeError):
        raise ValueError("invalid location timestamp") from None
    age = (now - captured).total_seconds()
    _check(0 <= age <= MAX_LOCATION_AGE_SECONDS, "location expired or future")
    # Round before retention, never return raw device coordinates or accuracy.
    # Grid cells are only approximate; not verified road segments or direction.
    return {"lat_cell": round(lat, 3), "lon_cell": round(lon, 3),
            "scope": "APPROXIMATE_UNVERIFIED", "accuracy_within_m": MAX_ACCURACY_METERS}

def build_report(payload, *, actor_id, now):
    now = _clock(now)
    _check(type(actor_id) is int and actor_id > 0, "authentication required")
    _check(isinstance(payload, dict), "invalid report")
    kind = payload.get("kind")
    _check(isinstance(kind, str), "invalid report kind")
    base = {"kind", "request_id"}
    rid = _id(payload.get("request_id"))
    result = {"request_id": rid, "actor_id": actor_id, "kind": kind,
              "received_at": _stamp(now, timespec="auto" if kind in SYSTEM_KINDS else "seconds"),
              "publication_authorized": False,
              "automatic_repair_authorized": False}
    if kind in TRAFFIC_TTL:
        _check(set(payload) == base | {"location"}, "invalid traffic fields")
        result.update(lane="COMMUNITY_INCIDENT_REVIEW", state="UNVERIFIED",
                      location=_location(payload["location"], now),
                      expires_at=_stamp(now + timedelta(minutes=TRAFFIC_TTL[kind]), timespec="seconds"),
                      road_identity_verified=False, direction_verified=False,
                      vehicle_access_verified=False, traffic_clearance=False)
    elif kind in SYSTEM_KINDS:
        _check(set(payload) == base | {"component"}, "invalid system fields")
        component = payload["component"]
        _check(isinstance(component, str) and component in SYSTEM_COMPONENTS,
               "invalid component")
        result.update(lane="PRIVATE_TECHNICAL_REVIEW", state="OPEN",
                      component=component, expires_at=None)
    else:
        raise ValueError("invalid report kind")
    return result

def public_candidate(report, *, now):
    """No public identity, GPS history or automatic verified/clear state."""
    now = _clock(now)
    if report.get("lane") != "COMMUNITY_INCIDENT_REVIEW":
        return None
    if report.get("kind") not in TRAFFIC_TTL or report.get("kind") == "CLEAR_REPORTED":
        return None
    if report.get("state") != "UNVERIFIED" or report.get("publication_authorized") is not False:
        return None
    try:
        expires = _clock(datetime.fromisoformat(report["expires_at"]))
    except (KeyError, TypeError, ValueError):
        return None
    if expires <= now:
        return None
    # No coordinates or reporter identifiers in this public-safe draft.
    return {"kind": report["kind"], "state": "UNVERIFIED", "expires_at": report["expires_at"],
            "scope": "REQUIRES_ROAD_AND_JOURNEY_MATCH", "publication_authorized": False,
            "traffic_clearance": False}

def technical_event(*, component, code, status, now):
    """Only fixed classifications. No request body, URL, token or stack trace."""
    _check(isinstance(component, str) and component in SYSTEM_COMPONENTS, "invalid component")
    _check(isinstance(code, str) and code in ERROR_CODES, "invalid code")
    _check(type(status) is int and 400 <= status <= 599, "invalid HTTP status")
    return {"lane": "PRIVATE_TECHNICAL_REVIEW", "component": component,
            "code": code, "http_status": status, "received_at": _stamp(now, timespec="seconds"),
            "state": "OPEN", "publication_authorized": False,
            "automatic_repair_authorized": False}

def admit_report(previous, *, now):
    """Pure policy; durable atomic enforcement must happen in the repository."""
    now = _clock(now)
    _check(isinstance(previous, (list, tuple)), "invalid history")
    times = [_clock(t) for t in previous]
    _check(all(t <= now for t in times), "invalid history clock")
    recent = [t for t in times if (now - t).total_seconds() < 3600]
    return len(recent) < MAX_REPORTS_PER_HOUR and not any(
        (now - t).total_seconds() < MIN_REPORT_INTERVAL_SECONDS for t in recent)
