"""Read-only historical disaster context for tourism.

No empirical rainfall threshold or probability model is claimed. A reviewed
incident and comparable *forecast* accumulation are only a reason to seek
current authoritative advice, never a forecast of a landslide. No external
calls, spatial extrapolation or automatic publication.
"""
from datetime import date,timedelta
from pathlib import Path
from functools import lru_cache
import json,math
from knowledge_claims import public_source_url

FILE=Path(__file__).resolve().parent/"data/warehouse/reviewed_historical_hazards.json"


def _amount(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def _valid(row,today):
    if not isinstance(row,dict) or row.get("review_status")!="VERIFIED_HISTORICAL_OBSERVATION":
        return False
    if row.get("hazard_type") not in {"LANDSLIDE","FLASH_FLOOD","FLOOD"}:
        return False
    if not all(isinstance(row.get(k),str) and row[k].strip() for k in
               ("incident_id","entity_id","area_name","measurement_location","rainfall_scope")):
        return False
    # Require explicitly reviewed spatial comparability at the exact entity,
    # not just a nearby rain station or a province-wide name match.
    if row["rainfall_scope"]!="REVIEWED_EXACT_AREA":
        return False
    if not public_source_url(row.get("incident_source_url")) or not public_source_url(row.get("rainfall_source_url")):
        return False
    try:
        incident,start,end=(date.fromisoformat(row[k]) for k in
                            ("incident_date","rainfall_start","rainfall_end"))
    except (ValueError,TypeError,KeyError):
        return False
    return (start<=end==incident<today and (end-start).days<7
            and _amount(row.get("observed_total_mm")) and row["observed_total_mm"]>0)


@lru_cache(maxsize=1)
def _load():
    try:
        if FILE.stat().st_size>2_000_000:
            return ()
        doc=json.loads(FILE.read_text(encoding="utf8"))
        if doc.get("schema_version")!=1 or not isinstance(doc.get("records"),list):
            return ()
        return tuple(doc["records"])
    except (OSError,ValueError,TypeError,AttributeError):
        return ()


def historical_context(place,forecast,*,today,ending_on=None,records=None):
    out={"status":"NO_REVIEWED_EXACT_CASE","messages":[],"sources":[],
         "matched_comparable_window":False,"official_warning":False,"safety_clearance":False}
    entity=place.get("entity_id")
    if not isinstance(entity,str) or not entity:
        return out
    reviewed=[r for r in (_load() if records is None else records)
              if _valid(r,today) and r["entity_id"]==entity and r["area_name"]==place.get("name")]
    if not reviewed:
        return out
    out["status"]="HISTORICAL_CONTEXT_ONLY"
    # Forecast rows must be distinct, in range and consecutive for each window.
    amounts={}
    duplicates=set()
    for row in forecast:
        if not isinstance(row,dict):
            continue
        try: day=date.fromisoformat(row["date"])
        except (ValueError,KeyError,TypeError): continue
        if not today<=day<=today+timedelta(days=6):
            continue
        if day in amounts:
            duplicates.add(day)
        amounts[day]=row.get("rain_mm")
    for day in duplicates:
        amounts.pop(day,None)
    hazards={"LANDSLIDE":"sạt lở đất","FLASH_FLOOD":"lũ quét","FLOOD":"ngập lụt"}
    for row in sorted(reviewed,key=lambda r:r["incident_date"],reverse=True)[:3]:
        duration=(date.fromisoformat(row["rainfall_end"])-date.fromisoformat(row["rainfall_start"])).days+1
        observed=row["observed_total_mm"]
        matches=[]
        for end in sorted(amounts):
            if ending_on and end.isoformat()!=ending_on:
                continue
            days=[end-timedelta(days=i) for i in range(duration)]
            vals=[amounts.get(day) for day in days]
            if all(_amount(v) for v in vals) and sum(vals)>=observed:
                matches.append((end,days[-1],sum(vals)))
        if matches:
            end,start,total=matches[0]
            out["matched_comparable_window"]=True
            out["status"]="COMPARABLE_RAINFALL_CONTEXT"
            out["messages"].append(
                f"Lưu ý tại {row['area_name']}: từng ghi nhận {hazards[row['hazard_type']]} ngày {row['incident_date']} "
                f"sau khoảng {observed:g} mm mưa trong {duration} ngày. Dự báo từ {start:%d/%m} đến {end:%d/%m} "
                f"có tổng khoảng {total:g} mm trong cùng độ dài thời gian. "
                "Đây chỉ là đối chiếu lượng mưa lịch sử, không phải dự báo sự cố sẽ lặp lại. "
                "Bạn nên kiểm tra cảnh báo chính thức, tình trạng đường và chỉ tiếp tục theo hướng dẫn của cơ quan chức năng.")
        else:
            out["messages"].append(
                f"Tiền sử tại {row['area_name']}: đã ghi nhận {hazards[row['hazard_type']]} ngày {row['incident_date']}. "
                "Chưa có đối chiếu lượng mưa đầy đủ đạt mức từng ghi nhận; điều này không loại trừ nguy cơ. "
                "Bạn nên kiểm tra cảnh báo và tình trạng tuyến mới nhất.")
        out["sources"].extend([row["incident_source_url"],row["rainfall_source_url"]])
    out["sources"]=list(dict.fromkeys(out["sources"]))
    return out
