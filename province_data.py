import json, os
from functools import lru_cache

BASE=os.path.dirname(__file__)
DATA_FILE_2025=os.path.join(BASE,'data','province_catalog_2025.json')
DATA_FILE_CURRENT=os.path.join(BASE,'data','province_catalog_2026.json')

@lru_cache(maxsize=1)
def load_provinces_2025():
    with open(DATA_FILE_2025,'r',encoding='utf-8') as f:
        return json.load(f)

@lru_cache(maxsize=1)
def load_provinces_current():
    with open(DATA_FILE_CURRENT,'r',encoding='utf-8') as f:
        return json.load(f)

# Keep the dated 2025 snapshot available for historical lookups and compatibility.
PROVINCES_2025=load_provinces_2025()["provinces"]
PROVINCE_CATALOG_CURRENT=load_provinces_current()
PROVINCES_CURRENT=PROVINCE_CATALOG_CURRENT["provinces"]
BY_PROVINCE_SLUG={p['slug']:p for p in PROVINCES_CURRENT}
BY_PROVINCE_NAME={p['name'].lower():p for p in PROVINCES_CURRENT}
BY_PROVINCE_ALIAS={a.lower():p for p in PROVINCES_CURRENT for a in p.get('aliases',[])}

# Old province labels remain searchable but always resolve to the current entity
# sharing the same stable administrative code.
CURRENT_BY_CODE={str(p['code']):p for p in PROVINCES_CURRENT}
for old in PROVINCES_2025:
    current=CURRENT_BY_CODE.get(str(old['code']))
    if current and old['name'].lower()!=current['name'].lower():
        BY_PROVINCE_ALIAS[old['name'].lower()]=current

def resolve_province(value):
    if not value: return None
    key=str(value).strip().lower()
    return BY_PROVINCE_SLUG.get(key) or BY_PROVINCE_NAME.get(key) or BY_PROVINCE_ALIAS.get(key)

# Backward-compatible loader name for the current administrative reference.
load_provinces = load_provinces_current
DATA_FILE = DATA_FILE_CURRENT
