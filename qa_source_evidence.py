"""Read-only bounded provider and media evidence audit. No production database or AI calls."""
import json
import math
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from collections import Counter
from api_adapters import OpenAPIAdapter
from media_warehouse import load_index, media_is_publishable, review_reasons


def weather_probe(adapter, name, lat, lon):
    payload = adapter.weather(lat, lon, 1)
    data = payload.get("data") or {}
    daily = data.get("daily") or {} if isinstance(data, dict) else {}
    dates = daily.get("time") or []
    expected = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    def number(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    metrics = [key for key in ("temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "wind_speed_10m_max")
               if isinstance(daily.get(key), list) and daily[key] and number(daily[key][0])]
    valid = bool(payload.get("ok") and dates and dates[0] == expected and metrics and (payload.get("freshness") or {}).get("state") in {"LIVE", "CACHE"})
    return {"subject": name, "provider": "Open-Meteo", "forecast_date": dates[0] if dates else None,
            "freshness": payload.get("freshness"), "verified_fields": metrics if valid else [],
            "status": "FORECAST_AVAILABLE" if valid else "BLOCKED", "official_alert_acceptance": "NOT_TESTED"}


def main(destination):
    rows = load_index().get("records", [])
    reviewed = [{"id": r.get("media_id"), "subject": r.get("entity_name"), "status": r.get("status"),
                 "publishable": media_is_publishable(r), "reasons": review_reasons(r)} for r in rows if isinstance(r, dict)]
    adapter = OpenAPIAdapter()
    # A small direct live smoke test, not a blanket claim about provider coverage.
    forecasts = [weather_probe(adapter, "Đà Nẵng", 16.0471, 108.2068),
                 weather_probe(adapter, "Hà Nội", 21.0285, 105.8542)]
    result = {"checked_at": datetime.now(timezone.utc).isoformat(),
              "media": {"total": len(reviewed), "publishable": sum(r["publishable"] for r in reviewed),
                        "defect_counts": dict(Counter(reason for r in reviewed for reason in r["reasons"])),
                        "records": reviewed},
              "forecasts": forecasts,
              "remaining_live_acceptance": {"official_alerts": "NOT_TESTED", "events": "NOT_TESTED",
                                            "services_operating_now": "NOT_TESTED", "pixel_review": "NOT_COMPLETED"},
              "formal_acceptance": "LOCKED", "production_write": False}
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SOURCE_EVIDENCE_AUDIT", json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
