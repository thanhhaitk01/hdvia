"""Daily synthetic routing curriculum. Never train on customer queries."""
import os
import random
import re
from functools import lru_cache
from time import time
from math import exp, isfinite
from types import MappingProxyType
from province_data import PROVINCES_CURRENT

# First two columns train. Last column is reserved for evaluation.
FRAMES = {
    "overview": ("giới thiệu về", "tổng quan về", "xin giới thiệu đôi nét về"),
    "topic:09": ("dấu mốc xưa", "dấu mốc lịch sử", "những dấu mốc xưa của"),
    "topic:18": ("nếp sinh hoạt truyền thống", "nếp sinh hoạt văn hóa", "vài nét về nếp sinh hoạt truyền thống ở"),
    "topic:26": ("món ngon địa phương", "món ngon ẩm thực", "kể về món ngon địa phương tại"),
    "topic:27": ("phong cách xây dựng", "phong cách kiến trúc", "nêu phong cách xây dựng ở"),
    "compare": ("đối sánh", "so sánh", "hãy so sánh hai nơi"),
    "guide": ("thuyết minh trên xe về", "bài thuyết minh tại", "soạn thuyết minh cho khách về"),
    "brief": ("tóm tắt về", "nói ngắn gọn về", "tóm tắt ngắn gọn về"),
    "weather": ("dự báo thời tiết tại", "thời tiết hôm nay tại", "thời tiết ngày mai ở"),
}
TOPICS = tuple(k for k in FRAMES if k.startswith("topic:"))
PLAN = ((1000, ("overview",)), (2000, TOPICS), (3000, ("compare",)),
        (2000, ("guide",)), (1500, ("brief", "weather")), (500, tuple(FRAMES)))
NAMES = tuple(p["aliases"][0] for p in PROVINCES_CURRENT)


def features(s):
    words = s.casefold().split()
    return words + [a+" "+b for a,b in zip(words,words[1:])]


VARIANTS = {
    "topic:09": "lịch sử",
    "topic:27": "kiến trúc",
    "topic:26": "ẩm thực",
    "topic:18": "văn hóa",
    "brief": "trong ba câu ngắn",
}


def examples():
    for stage, (size, labels) in enumerate(PLAN):
        for i in range(size):
            j = i % 34
            label = labels[(j+i//34) % len(labels)]
            name = NAMES[j]
            if label == "compare":
                name += " và " + NAMES[(j+1+i//34%33)%34]
            prefix = ("", "xin ", "hãy ", "cho biết ", "giúp tôi ")[i//68%5]
            context = ("", "cho đoàn khách ", "cho học sinh ", "cho khách quốc tế ",
                       "cho khách nội địa ", "cho gia đình ", "cho hướng dẫn viên ",
                       "cho nhóm nhỏ ", "cho đoàn lớn ", "cho người mới đi ")[i//340]
            if stage == 5:
                context = "ôn tập "+context
            frame = FRAMES[label][i//34%2]
            if label in VARIANTS and i//34%3 == 1:
                frame = VARIANTS[label]
            yield stage, label, context + prefix + frame + " " + name


def predict(w, s):
    keys = features(s)
    scores = [(sum(row.get(k,0.) for k in keys),label) for label,row in w.items()]
    scores.sort()
    return scores[-1][1] if scores[-1][0]-scores[-2][0] >= .5 else None


def evaluate(w):
    return {label:sum(predict(w, frames[2]+" "+name+
                  (" và "+NAMES[(i+7)%34] if label=="compare" else "")) == label
                  for i,name in enumerate(NAMES)) for label,frames in FRAMES.items()}


@lru_cache(maxsize=1)
def train(day):
    data = list(examples())
    if len(data)!=10000 or len(set(NAMES))!=34:
        return {}
    random.Random(day).shuffle(data)
    w = {label:{} for label in FRAMES}
    for _, target, query in data:
        keys = features(query)
        scores = {l:sum(r.get(k,0.) for k in keys) for l,r in w.items()}
        top = max(scores.values())
        prob = {l:exp(v-top) for l,v in scores.items()}
        total = sum(prob.values())
        for l,r in w.items():
            step = .09*((l==target)-prob[l]/total)
            for k in keys:
                r[k] = r.get(k,0.)+step
    if any(not isfinite(v) or abs(v)>8 for r in w.values() for v in r.values()):
        return {}
    if min(evaluate(w).values()) < 34:
        return {}
    for label in TOPICS:
        for name in NAMES:
            if predict(w, "thông tin về " + VARIANTS[label] + " tại " + name) != label:
                return {}
        if predict(w, FRAMES[label][0] + " @") != label:
            return {}
    return MappingProxyType({l:MappingProxyType(r) for l,r in w.items()})


def active():
    if os.getenv("HDVIA_AUTOMATION_STOP") != "0":
        return {}
    try:
        return train(int((time()+25200)//86400))
    except Exception:
        return {}


def fallback(masked):
    # Only narrow, single-subject, static queries left unclassified by existing rules.
    s = re.sub(r"(?:zzsubjectboundaryzz *)+", "@", masked.strip()).strip()
    for label in TOPICS:
        cue = FRAMES[label][0]
        if re.fullmatch(r"(?:(?:xin|hãy|kể về|nêu|những|vài nét về) )?"+cue+
                        r"(?: (?:ở|tại|của))? @", s):
            w = active()
            if w and predict(w, s) == label:
                return label
    return None
