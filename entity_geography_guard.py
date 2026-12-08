"""Local type guard: a person is not a geographic destination.

Recognition-only person aliases are not evidence for biographical facts or
coordinates. Explicitly named sites remain separate and require verification.
"""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_NON_GEO = {"PERSON", "HISTORICAL_PERSON", "FOOD", "FESTIVAL", "BELIEF",
            "DYNASTY", "HISTORIC_EVENT", "ARCHAEOLOGICAL_CULTURE"}
_SITE_PREFIXES = ("đền thờ", "đền", "nhà thờ", "từ đường", "khu lưu niệm",
                  "nhà lưu niệm", "khu di tích", "di tích", "bảo tàng", "lăng",
                  "tượng đài", "đường", "phố", "phường", "xã", "trường",
                  "chùa", "miếu", "đình", "cầu", "công viên", "quảng trường")

def _norm(value, fold=False):
    s = unicodedata.normalize("NFC", str(value or "")).casefold()
    if fold:
        s = "".join(c for c in unicodedata.normalize("NFD", s)
                    if unicodedata.category(c) != "Mn").replace("đ", "d")
    return " ".join(re.findall(r"[^\W_]+", s, flags=re.UNICODE))

@lru_cache(maxsize=1)
def _person_aliases():
    seed = Path(__file__).resolve().parent / "data" / "recognition_seed_v3.json"
    rows = json.loads(seed.read_text(encoding="utf-8"))["entities"]
    return frozenset(_norm(n) for row in rows if row["type"] == "PERSON"
                     for n in [row["name"], *row.get("aliases", [])] if _norm(n))

def _forms(value):
    exact = _norm(value)
    folded = _norm(value, fold=True)
    # Accent fallback for genuinely unaccented text only.
    aliases = _person_aliases()
    if exact == folded:
        return exact, {_norm(n, fold=True) for n in aliases}, tuple(_norm(p, fold=True) for p in _SITE_PREFIXES)
    return exact, aliases, _SITE_PREFIXES

def known_person_name(value):
    name, aliases, _ = _forms(value)
    return name in aliases

def has_unqualified_person(query):
    q, aliases, prefixes = _forms(query)
    for alias in aliases:
        for match in re.finditer(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", q):
            preceding = q[:match.start()].rstrip()
            if not any(preceding == p or preceding.endswith(" " + p) for p in prefixes):
                return True
    return False

def non_geographic(row):
    if not isinstance(row, dict):
        return False
    kind = str(row.get("entity_type") or "").upper()
    return (row.get("is_geographic") is False or kind in _NON_GEO
            or known_person_name(row.get("name")))
