"""Deterministic tourism analysis of a fresh provider forecast, not stored facts.

Only inspect the requested local dates; never infer exact hours or safety
clearance from daily maxima. Thresholds are planning indicators, not official
warnings. Network access and provider freshness are handled by the caller.
"""
from datetime import date, datetime, timedelta
from functools import lru_cache
import math
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")
FORECAST_DAYS = 7
PLANNING_METRICS = ("code", "rain", "wind", "tmax")

FIELDS={"rain":"precipitation_probability_max","wind":"wind_speed_10m_max",
        "tmin":"temperature_2m_min","tmax":"temperature_2m_max","code":"weather_code","rain_mm":"precipitation_sum"}


def forecast_daily(result, lat, lon):
    """Accept the weather provider's daily arrays only for the requested scope."""
    from weather_shared import FIELDS as units_required, number
    if not isinstance(result, dict) or result.get("ok") is not True or result.get("provider") != "open_meteo":
        return None
    data = result.get("data")
    if (not isinstance(data, dict) or data.get("utc_offset_seconds") != 25200
            or data.get("timezone") not in {LOCAL.key, "Asia/Saigon"}):
        return None
    if (not all(number(data.get(key)) for key in ("latitude", "longitude"))
            or abs(data["latitude"] - lat) > 0.2 or abs(data["longitude"] - lon) > 0.2):
        return None
    daily, units = data.get("daily"), data.get("daily_units")
    if (not isinstance(daily, dict) or not isinstance(units, dict) or units.get("time") != "iso8601"
            or any(units.get(key) != unit for key, unit in units_required.items())):
        return None
    return daily


def daily_rows(daily, today, *, selected_date=None, days=FORECAST_DAYS):
    if isinstance(today,str):
        today=date.fromisoformat(today)
    if not isinstance(daily,dict):
        return []
    dates=daily.get("time")
    if not isinstance(dates,list) or not dates or dates[0]!=today.isoformat():
        return []
    out=[]
    seen=set()
    for i,day in enumerate(dates[:days]):
        if day!=(today+timedelta(days=i)).isoformat() or day in seen:
            continue
        seen.add(day)
        if selected_date and day!=selected_date:
            continue
        row={"date":day}
        for key,field in FIELDS.items():
            values=daily.get(field)
            if not isinstance(values,list) or i>=len(values):
                continue
            value=values[i]
            if type(value) not in (int,float) or not math.isfinite(value):
                continue
            if key=="rain" and not 0<=value<=100:
                continue
            if key=="rain_mm" and value<0:
                continue
            if key=="wind" and not 0<=value<=500:
                continue
            if key=="code" and (type(value)!=int or value not in {0,1,2,3,45,48,51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99}):
                continue
            row[key]=value
        if ("tmin" in row and "tmax" in row and row["tmin"]>row["tmax"]):
            row.pop("tmin");row.pop("tmax")
        if len(row)>1:
            out.append(row)
    return out



@lru_cache(maxsize=64)
def _unknown_forecast_slots(start, days):
    # This is an empty calendar template, never a cache of provider responses.
    return tuple({"date": (start + timedelta(days=offset)).isoformat(),
                  "condition": "Chưa có dữ liệu", "code": -1,
                  "tmin": None, "tmax": None, "rain": None, "wind": None,
                  "rain_mm": None, "provider_state": "ERROR"}
                 for offset in range(days))


def align_forecast_slots(rows, start, *, days=FORECAST_DAYS):
    """Keep day slots attached to actual dates; gaps remain unknown.

    No date interpolation, numerical synthesis, or implicit movement of a
    later forecast to an earlier slot. Duplicate conflicting dates are held.
    """
    if isinstance(start,str):
        start=date.fromisoformat(start)
    if type(start) is not date or type(days) is not int or not 1<=days<=16:
        raise ValueError("Invalid forecast horizon")
    template = _unknown_forecast_slots(start, days)
    if not isinstance(rows, list) or not rows:
        return [slot.copy() for slot in template]
    scope = {slot["date"] for slot in template}
    indexed={}
    conflicts=set()
    for row in rows:
        if not isinstance(row,dict):
            continue
        key=row.get("date")
        if not isinstance(key,str) or key not in scope:
            continue
        if key in indexed and indexed[key]!=row:
            conflicts.add(key)
        else:
            indexed[key]=row
    aligned = []
    for slot in template:
        key = slot["date"]
        match = indexed.get(key) if key not in conflicts else None
        aligned.append((match or slot).copy())
    return aligned



def planning_metric(row, key):
    """Return a valid measured planning input, never coerce missing to zero."""
    if not isinstance(row, dict) or row.get("provider_state", "LIVE") not in {"LIVE", "CACHE"}:
        return None
    value=row.get(key)
    if type(value) not in (int,float) or not math.isfinite(value):
        return None
    if key=="rain" and not 0<=value<=100:
        return None
    if key=="wind" and not 0<=value<=500:
        return None
    if key=="rain_mm" and value<0:
        return None
    if key=="code" and (type(value)!=int or value not in {0,1,2,3,45,48,51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99}):
        return None
    return value


def has_forecast_values(row):
    return any(planning_metric(row, key) is not None for key in FIELDS)


def complete_planning_metrics(row):
    return all(planning_metric(row, key) is not None for key in PLANNING_METRICS)


def context_forecast_state(rows, now):
    """Saved forecast receipts remain references after the freshness window."""
    states = set()
    for row in rows:
        try:
            fetched_at = datetime.fromisoformat(str(row.get("fetched_at")).replace("Z", "+00:00"))
            age = now - fetched_at
        except (TypeError, ValueError):
            return "REFERENCE"
        state = row.get("provider_state")
        if state not in {"LIVE", "CACHE"} or not timedelta(0) <= age < timedelta(minutes=15):
            return "REFERENCE"
        states.add(state)
    if not states:
        return "UNKNOWN"
    return "CACHE" if states == {"CACHE"} else "LIVE"


def has_daily_planning_metrics(rows):
    return any(planning_metric(row,"rain") is not None
               and planning_metric(row,"wind") is not None for row in rows)


def focused_forecast_details(rows, focuses):
    """Use validated daily rows to distinguish forecast from hazard questions.

    No new provider call, hourly prediction, warning or clearance.
    Existing impact advice remains separate and is rendered by the caller.
    """
    if not rows or not focuses:
        return []
    lines = []
    if "FORECAST" in focuses:
        for row in rows:
            bits = []
            low, high = planning_metric(row, "tmin"), planning_metric(row, "tmax")
            if low is not None and high is not None and low <= high:
                bits.append(f"{low:.0f}–{high:.0f}°C")
            rain, wind = planning_metric(row, "rain"), planning_metric(row, "wind")
            if rain is not None:
                bits.append(f"mưa {rain:.0f}%")
            if wind is not None:
                bits.append(f"gió tối đa {wind:.0f} km/h")
            if bits:
                lines.append("Ngày " + date.fromisoformat(row["date"]).strftime("%d/%m") + ": " + ", ".join(bits) + ".")
    if "HAZARDS" in focuses:
        # Missing indicators are not a low-risk assessment.
        labels = {"rain":"xác suất mưa", "wind":"gió", "tmax":"nhiệt độ cao nhất", "code":"hiện tượng thời tiết"}
        missing = [label for key,label in labels.items()
                   if any(planning_metric(row,key) is None for row in rows)]
        lines.append("Đánh giá rủi ro dựa trên chỉ báo dự báo theo ngày, không phải xác nhận an toàn hoặc cảnh báo chính thức.")
        if missing:
            lines.append("Cần bổ sung chỉ số: " + ", ".join(missing) + ".")
        lines.append("Trước khi quyết định giữ hay đổi lịch, kiểm tra bản tin cảnh báo chính thức, điều kiện tại điểm và khả năng tiếp nhận của phương án thay thế.")
    return lines


def impact_groups(rows):
    """Use identical planning thresholds in live answers and tracked forecasts."""
    rain=[r for r in rows if (v:=planning_metric(r,"rain")) is not None and v>=70]
    wind=[r for r in rows if (v:=planning_metric(r,"wind")) is not None and v>=30]
    heat=[r for r in rows if (v:=planning_metric(r,"tmax")) is not None and v>=35]
    storm=[r for r in rows if planning_metric(r,"code") in {95,96,99}]
    return rain, wind, heat, storm


def describe_impact(rows):
    if not rows:
        return []
    def dates(items):
        return ", ".join(date.fromisoformat(r["date"]).strftime("%d/%m") for r in items)
    rain,wind,heat,storm=impact_groups(rows)
    lines=[]
    if rain:
        lines.append("Ngày "+dates(rain)+": xác suất mưa cao; nên chuẩn bị phương án tham quan trong nhà và kiểm tra lại lịch ngoài trời.")
    if wind:
        lines.append("Ngày "+dates(wind)+": gió đáng lưu ý; cần kiểm tra cảnh báo và điều kiện vận hành trước hoạt động trên cao hoặc ven biển.")
    if heat:
        lines.append("Ngày "+dates(heat)+": dự báo nắng nóng; nên bố trí nghỉ phù hợp, nước uống và tránh thời điểm nắng nóng nhất.")
    if storm:
        lines.append("Ngày "+dates(storm)+": dự báo có dông; ưu tiên hoạt động trong nhà và làm theo cảnh báo chính thức.")
    if not lines:
        lines.append("Chưa thấy chỉ báo vượt ngưỡng lưu ý trong các dữ liệu hiện có; điều này không xác nhận chuyến đi an toàn.")
    if any(any(planning_metric(r,key) is None for key in ("rain","wind","tmax","code")) for r in rows):
        lines.append("Một số chỉ số dự báo còn thiếu; đánh giá ảnh hưởng chưa đầy đủ.")
    lines.append("Đây là nhận định theo dự báo ngày, không phải cảnh báo chính thức; chưa đủ căn cứ xác định khung giờ tốt nhất.")
    return lines
