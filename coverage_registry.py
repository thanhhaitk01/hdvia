"""Vietnam tourism coverage registry for HDVIA Journey/Conversation AI.

This registry deliberately separates recognition from verified knowledge. A place can
be recognized as a tourism hub or landmark without HDVIA pretending it has enough
curated facts to answer detailed questions about it.
"""
from province_data import BY_PROVINCE_NAME, CURRENT_BY_CODE, PROVINCES_CURRENT
from functools import lru_cache
import re
from destination_catalog import DESTINATIONS

CATEGORIES = [
    "điểm du lịch", "địa danh", "di tích lịch sử", "khu vui chơi giải trí",
    "làng nghề", "bảo tàng", "thắng cảnh", "tâm linh", "biển đảo",
    "thiên nhiên", "văn hóa", "ẩm thực", "cộng đồng", "nghỉ dưỡng",
    "mua sắm", "trải nghiệm", "sự kiện"
]

def _norm(s):
    import re
    return " ".join(re.sub(r"[^\wÀ-ỹĐđ→>\- ]+", " ", str(s or "").lower()).split())

RECOGNIZED_PLACES = {}
PROVINCE_BY_ALIAS = {}
for p in PROVINCES_CURRENT:
    province = p.get("name", "")
    for raw in [province, *(p.get("aliases") or []), *(p.get("tourism_hubs") or [])]:
        key = _norm(raw)
        if key:
            PROVINCE_BY_ALIAS.setdefault(key, p)
            RECOGNIZED_PLACES.setdefault(key, {
                "name": raw,
                "province": province,
                "admin_unit": province,
                "admin_code": str(p["code"]),
                "admin_type": p.get("type"),
                "admin_region": p.get("region"),
                "tourism_hubs": list(p.get("tourism_hubs") or []),
                "region": p.get("region"),
                "kind": "tourism-hub",
            })

def _admin_record_for_destination(destination_name):
    key = _norm(destination_name)
    if key in PROVINCE_BY_ALIAS:
        return PROVINCE_BY_ALIAS[key]
    for p in PROVINCES_CURRENT:
        aliases = [p.get("name", ""), *(p.get("aliases") or []), *(p.get("tourism_hubs") or [])]
        if key and any(_norm(alias) == key for alias in aliases):
            return p
    return None

for d in DESTINATIONS:
    # Keep tourism region and current administrative parent separate. A destination
    # may be a landmark/hub inside a province or city rather than an admin unit itself.
    destination_name = d.get("name")
    admin = _admin_record_for_destination(destination_name) or {}
    admin_unit = admin.get("name")
    admin_code = str(admin["code"]) if admin else None
    admin_type = admin.get("type")
    admin_region = admin.get("region")
    destination_record = {
        "name": destination_name,
        "province": admin_unit,
        "admin_unit": admin_unit,
        "admin_code": admin_code,
        "admin_type": admin_type,
        "admin_region": admin_region,
        "region": d.get("region") or admin_region,
        "kind": "destination",
        "catalog": d,
    }
    for raw in [destination_name, *(d.get("aliases") or [])]:
        key = _norm(raw)
        if key:
            RECOGNIZED_PLACES[key] = dict(destination_record)
    for raw in (d.get("highlights") or []):
        landmark_key = _norm(raw)
        # A highlight may repeat a catalog destination or describe a category
        # shared by many places. Keep both as display text, without assigning
        # the highlighting destination as their geographic parent.
        if (landmark_key and landmark_key != "làng chài"
                and not RECOGNIZED_PLACES.get(landmark_key, {}).get("catalog")):
            RECOGNIZED_PLACES[landmark_key] = {
                "name": raw,
                "province": admin_unit,
                "admin_unit": admin_unit,
                "admin_code": admin_code,
                "admin_type": admin_type,
                "admin_region": admin_region,
                "region": d.get("region") or admin_region,
                "kind": "landmark",
                "parent_destination": destination_name,
            }

# High-frequency guide aliases that are commonly used without the full catalog name.
# Recognition remains separate from detailed fact coverage.
_LANDMARK_ALIASES = {
    "bà nà": "Bà Nà Hills",
    "ba na": "Bà Nà Hills",
    "bana": "Bà Nà Hills",
}
for _alias, _canonical in _LANDMARK_ALIASES.items():
    _a = _norm(_alias); _c = _norm(_canonical)
    _item = dict(RECOGNIZED_PLACES.get(_c, {
        "name": _canonical, "province": "Đà Nẵng", "region": "Miền Trung", "kind": "landmark"
    }))
    RECOGNIZED_PLACES[_c] = _item
    RECOGNIZED_PLACES[_a] = dict(_item)

# Name-only aliases shared by multiple sites cannot pick a single registry row.
LINH_UNG_NAMES = ("Chùa Linh Ứng Sơn Trà", "Chùa Linh Ứng Bà Nà", "Chùa Linh Ứng Ngũ Hành Sơn")
for _name in LINH_UNG_NAMES:
    RECOGNIZED_PLACES.setdefault(_norm(_name), {
        "name": _name, "province": "Đà Nẵng", "region": "Miền Trung", "kind": "landmark",
    })

RECOGNIZED_PLACES.setdefault(_norm("Thành nhà Hồ"), {
    "name": "Thành nhà Hồ", "province": "Thanh Hóa", "region": "Bắc Trung Bộ", "kind": "landmark",
})

def current_province_for_place(place):
    """Use a current unit only where the published registry binds this exact place."""
    name = place.get("name")
    identity = str(place.get("entity_id") or "")
    if place.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
        return None
    if place.get("entity_type") == "PROVINCE" and identity.startswith("adm:"):
        current = CURRENT_BY_CODE.get(identity[4:])
        return current if current and current["name"] == name else None
    record = RECOGNIZED_PLACES.get(_norm(name))
    if not record or record.get("name") != name:
        return None
    if record.get("parent_destination") != place.get("parent_destination"):
        return None
    slug = (record.get("catalog") or {}).get("slug")
    if identity and slug and identity != "dst:" + slug:
        return None
    declared = place.get("admin_code")
    code = record.get("admin_code")
    if declared is not None and declared != code:
        return None
    if code:
        return CURRENT_BY_CODE.get(code)
    # Some scoped local name references identify a province explicitly in the
    # registry. Accept only the exact current canonical name on that row.
    explicit = record.get("province")
    return BY_PROVINCE_NAME.get(str(explicit or "").casefold())


def scoped_administration(place):
    # A recognition label and a tourism region may exist without a confirmed
    # current provincial parent. Do not propagate guesses in structured data.
    province = current_province_for_place(place)
    if province is None:
        invalid = {key: None for key in ("province", "admin_unit", "admin_type", "admin_code", "admin_region")
                   if key in place}
        return {**place, **invalid}
    return {**place, "province": province["name"], "admin_unit": province["name"],
            "admin_type": province["type"], "admin_code": str(province["code"]),
            "admin_region": province["region"]}


_FIRST_TOKEN_INDEX = {}
for _key in RECOGNIZED_PLACES:
    _FIRST_TOKEN_INDEX.setdefault(_key.split()[0], []).append(_key)
for _token in _FIRST_TOKEN_INDEX:
    _FIRST_TOKEN_INDEX[_token].sort(key=len, reverse=True)

@lru_cache(maxsize=4096)
def resolve_known_place(query, limit=8):
    limit=max(1,min(64,int(limit)))
    q = _norm(query)
    hits=[]; seen=set()
    # Restrict substring checks to names whose first token is actually present.
    tokens=set(q.split()) | set(re.findall(r"\w+", q))
    candidate_keys=[]
    for token in tokens:
        candidate_keys.extend(_FIRST_TOKEN_INDEX.get(token, ()))
    matches = []
    for key in set(candidate_keys):
        # A complete name must not match a substring of another word.
        if key and key not in seen:
            occurrence = re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", q)
            if occurrence:
                matches.append((occurrence.start(), -len(key), key))
    for _, _, key in sorted(matches):
        if key in seen:
            continue
        item = dict(RECOGNIZED_PLACES[key])
        hits.append(item)
        seen.add(key)
        if len(hits) >= limit:
            break
    return hits
