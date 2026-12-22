"""Bounded comparison training. No prompts, credentials or mutable user data."""
from functools import lru_cache
from math import exp, fsum, isfinite
import os
from random import Random
import re
from time import time
from types import MappingProxyType

# These cues are outside the original comparison vocabulary.
MARKER = re.compile(r"\b(?:ban can|doi sanh|net tuong phan|diem tuong dong|"
                    r"diem trung nhau|net trung nhau|diem tuong tu|dat canh nhau)\b")
BLOCK = re.compile(r"\b(?:khong|dung|ngoai tru|lich trinh|thoi tiet|ngay|gio|"
                   r"gia ve|ve tham quan|chi phi|an toan|dat cho|xe|may bay|"
                   r"chi duong|chuyen di|thuoc|du bao|khach san|phong|"
                   r"di chuyen|le hoi|hom nay|tin tuc|khoang cach|tuyen|"
                   r"bo qua|rui ro|canh bao|mua|bao|sap toi|kg|hang hoa|"
                   r"trong luong|ky gui|hanh ly|can nang|cong cu)\b")
POS = ("dat x va x len ban can", "doi sanh x voi x", "doi sanh van hoa x va x", "doi sanh x va x",
       "x va x co diem trung nhau nao", "dat canh nhau x va x",
       "chi ra net trung nhau giua x va x")
NEG = ("toi can ban can tai x va x", "tim cua hang ban can o x va x",
       "x va x nam canh nhau", "dat ban o x va x", "gioi thieu x va x",
       "tim cho nghi o x va x", "x va x o dau")
CHECK = (
    ("thu dat x voi x len ban can ve van hoa", True),
    ("doi sanh am thuc x va x", True),
    ("x va x co diem trung nhau gi", True),
    ("tim noi ban can tai x va x", False),
    ("x va x co ban can dien tu", False),
    ("can phong o x va x", False),
    ("dat x va x len ban can ve gia ve", False),
    ("doi sanh x va x ve an toan", False),
    ("khong doi sanh x va x", False),
)


def tokens(s):
    words = s.split()
    return set(words).union(a + " " + b for a, b in zip(words, words[1:]))


def infer(weights, s):
    if not MARKER.search(s) or BLOCK.search(s):
        return False
    if "ban can" in s and "len ban can" not in s:
        return False
    return fsum(weights.get(k, 0.) for k in tokens(s)) >= 1.5


def accepted(weights):
    return (bool(weights) and all(isfinite(v) and abs(v) < 8 for v in weights.values())
            and all(infer(weights, q) == expected for q, expected in CHECK))


@lru_cache(maxsize=1)
def trial(day):
    # Rebuild from the same reviewed curriculum, without accumulating drift.
    rng = Random(day)
    train = [(tokens(prefix + frame + topic), label)
             for label, frames in enumerate((NEG, POS)) for frame in frames
             for prefix in ("", "xin ", "hay ", "giup toi ")
             for topic in ("", " ve lich su", " ve kien truc", " ve dia ly")]
    weights = {}
    for _ in range(4):
        rng.shuffle(train)
        for keys, label in train:
            score = fsum(weights.get(k, 0.) for k in keys)
            step = .12 * (label - 1 / (1 + exp(-score)))
            for key in keys:
                weights[key] = weights.get(key, 0.) + step
    return MappingProxyType(weights if accepted(weights) else {})


def active():
    if os.environ.get("HDVIA_AUTOMATION_STOP") != "0":
        return {}
    try:
        return trial(int((time() + 7 * 3600) // 86400))
    except Exception:
        return {}


def additional_comparison(text):
    if not MARKER.search(text) or BLOCK.search(text):
        return False
    normalized = re.sub(r"(?:zzsubjectboundaryzz *)+", " x ", text)
    normalized = " ".join(normalized.split())
    if normalized.split().count("x") != 2:
        return False
    weights = active()
    return bool(weights) and infer(weights, normalized)
