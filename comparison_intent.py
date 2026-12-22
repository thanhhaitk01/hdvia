"""Offline fallback for two already resolved geographic subjects."""
import re
from math import fsum


def features(text):
    words = re.sub(r"(?:zzsubjectboundaryzz *)+", " place ", text).split()
    return set(words) | {a + " " + b for a, b in zip(words, words[1:])}


def comparison(text):
    # Earlier explicit rules take precedence. Never turn live requests or
    # exclusions into static destination comparisons.
    if len(text) > 512 or re.search(
        r"\b(khong|dung|tru|bo qua|thay vi|ngoai|gia|ve vao|gio|hom nay|mai|"
        r"thoi tiet|mua|bao|an toan|rui ro|lich trinh|lich di|tuyen|di tu|di den|duong|"
        r"xa|km|khoang cach|phuong tien|xe|tau|dat phong|nha hang|khach san|"
        r"le hoi|su kien|chi phi|tim anh|video|canh bao|nguy hiem|chuyen bay)\b", text):
        return False
    tokens = features(text)
    if not tokens.intersection({"khac", "giong", "chung", "doi chieu", "phan biet",
                                "tuong dong", "tuong phan", "rieng", "tuong tu", "so voi"}):
        try:
            from guide_practice import additional_comparison
            return additional_comparison(text)
        except Exception:
            return False
    from comparison_weights import BIAS, WEIGHTS
    return BIAS + fsum(WEIGHTS.get(key, 0) for key in tokens) >= 1.5
