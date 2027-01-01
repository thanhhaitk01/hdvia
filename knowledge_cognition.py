"""HDVIA Beta 3.0 cognition: separate user purpose, requested facets and evidence.
Deterministic, local, conservative. Recognition is not fact verification.
"""
from __future__ import annotations
from request_timing import timed_phase
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from knowledge_claims import has_public_evidence
from source_independence_engine import _document_key
from heritage_scope import elapsed_years, heritage_plan, historical_assertion, inscription_fact
from response_structure import build_response_structure, editorial_review
from guide_composition import render_guide_clause
from guide_discourse import render_vivid_clause, discourse_profile, order_explicit_centuries, render_linked_cause, plan_reviewed_causal_order
from answer_focus import (CAUSAL_BACKGROUND_NOTICE, CAUSAL_GAP, FOOD_MENU_CUES, TOPIC_EXCLUSION,
                          explicit_causal_request, explicit_focus_gap, focus_gap_notice,
                          direct_food_pair_request, food_serving_request, mark_food_requirements, required_food_checks,
                          split_food_request, geographic_followups, local_requirement_clauses,
                          requirement_waiver, local_topic_waived)
from guide_structure import (VERSION as GUIDE_STRUCTURE_VERSION, guide_output_format,
    guide_topic_order, guide_topic_rank, guide_transition, guide_default_facets, guide_delivery_profile, guide_duration_target, GUIDE_ESTIMATED_UNITS_PER_MINUTE,
    guide_context_bridge, guide_reflection_prompt, guide_theme_opening, guide_interpretive_cue,
    guide_story_opening, guide_story_lens, guide_focused_opening,
    guide_chronology_prefix, guide_content_class, guide_mode_request, LEGEND_LABEL)
from knowledge_recognition import facet_terms, normalize, taxonomy, deep_facets, is_seasonal_travel_query
from knowledge_layer import load_typed_claims, shared_knowledge_authority
from knowledge_synthesis import (ARCHITECTURE_SCOPE_INCOMPLETE, DATED_EVENT_FACETS, dated_event_text,
    collect_facet, disputed_event_year, render_sections,
    reviewed_pair_links, reviewed_two_hop_paths, compare_approved_population, explanation_request,
    requested_explanation_aspect, collect_explanation, scoped_excerpt_text, VERSION as SYNTHESIS_VERSION)

VERSION="3.0-cognition-1"
# Explicit query facets. Stable topic IDs connect to the approved 40-domain
# taxonomy. Sub-facets prevent a generic paragraph from satisfying a statistic,
# date, origin or other pinpoint request.
FACETS=(
 ("topic:01","Địa lý",("vị trí địa lý","địa lý","ranh giới","vị trí chính xác","nằm chính xác ở đâu","nằm ở đâu"),"geography"),
 ("topic:02","Địa hình và địa chất",("địa hình","địa chất"),"geology"),
 ("topic:03","Khí hậu",("khí hậu",),"climate"),
 ("topic:04","Sông ngòi, hồ và đầm phá",("sông ngòi","hệ thống sông","đầm phá"),"hydrology"),
 ("topic:05","Núi, đèo, hang động",("hang động","hệ thống núi","đèo núi"),"mountains_caves"),
 ("topic:06","Biển, đảo và bán đảo",("biển đảo","hệ thống đảo"),"marine_geography"),
 ("topic:07","Tài nguyên thiên nhiên",("tài nguyên thiên nhiên","khoáng sản"),"natural_resources"),
 ("topic:08","Hệ sinh thái",("hệ sinh thái","đa dạng sinh học"),"ecology"),
 ("topic:09","Lịch sử",("lịch sử","lịch sử hình thành","quá trình hình thành","mốc hình thành","sự hình thành","hình thành và phát triển","phát triển qua các thời kỳ","trở thành kinh đô","được chọn làm kinh đô","đặt kinh đô"),"history"),
 ("topic:10","Nguồn gốc tên gọi",("nguồn gốc tên","tên gọi","tên gọi bắt nguồn"),"name_origin"),
 ("topic:11","Triều đại",("triều đại","thời kỳ lịch sử"),"dynasties"),
 ("topic:12","Sự kiện lịch sử",("sự kiện lịch sử","mốc lịch sử"),"historical_events"),
 ("topic:13","Lịch sử cách mạng",("lịch sử cách mạng","cách mạng","kháng chiến"),"revolution_history"),
 ("topic:14","Hành chính",("địa giới","hành chính","sáp nhập"),"administration"),
 ("topic:15","Danh nhân",("danh nhân","nhân vật lịch sử","nhân vật nổi tiếng","nhân vật tiêu biểu","nhân vật hoặc sự kiện lịch sử","nhân vật hay sự kiện lịch sử","nhân vật và sự kiện lịch sử","sự kiện lịch sử và nhân vật","sự kiện lịch sử hoặc nhân vật","sự kiện lịch sử hay nhân vật","tiểu sử","cuộc đời","sự nghiệp"),"biography"),
 ("topic:16","Di tích và di sản",("di tích","di sản lịch sử"),"heritage"),
 ("topic:17","Con người và đời sống",("con người","đời sống","người dân"),"people"),
 ("topic:18","Văn hóa",("văn hóa",),"culture"),
 ("topic:18/customs","Phong tục, tập quán",("phong tục","tập quán"),"customs"),
 ("topic:19","Lễ hội",("lễ hội","ngày hội","festival"),"festival"),
 ("topic:20","Tôn giáo, tín ngưỡng",("tôn giáo","tín ngưỡng","phật giáo"),"religion"),
 ("topic:21","Công trình tôn giáo",("đình đền","đền chùa","chùa miếu","những chùa","các chùa","nhà thờ","cơ sở thờ tự","công trình thờ tự"),"religious_sites"),
 ("topic:22","Nghệ thuật",("nghệ thuật","âm nhạc","diễn xướng","nhã nhạc"),"arts"),
 ("topic:23","Văn học",("văn học","thơ ca","tác phẩm"),"literature"),
 ("topic:24","Truyền thuyết và giai thoại",("truyền thuyết","giai thoại","chuyện dân gian"),"legends"),
 ("topic:25","Làng nghề",("làng nghề","nghề truyền thống"),"crafts"),
 ("topic:26","Ẩm thực",("ẩm thực","đặc sản","món ăn","món đặc trưng",*FOOD_MENU_CUES),"food"),
 ("topic:26/origin","Nguồn gốc ẩm thực",("nguồn gốc ẩm thực","nguồn gốc món ăn","nguồn gốc món"),"food_origin"),
 ("topic:26/serving","Cách thưởng thức món ăn",(),None),
 ("topic:27","Kiến trúc",("kiến trúc","phong cách kiến trúc"),"architecture"),
 ("topic:28","Kinh tế",("kinh tế","tăng trưởng kinh tế"),"economy"),
 ("topic:29","Nông, lâm, ngư nghiệp",("nông nghiệp","lâm nghiệp","ngư nghiệp"),"agriculture"),
 ("topic:30","Công nghiệp, thương mại",("công nghiệp","thương mại"),"industry"),
 ("topic:31/population_total","Tổng dân số",("dân số","bao nhiêu người"),"population_total"),
 ("topic:31/population_density","Mật độ dân số",("mật độ dân số",),"population_density"),
 ("topic:31/ethnic_count","Số lượng dân tộc",("bao nhiêu dân tộc","số lượng dân tộc","mấy dân tộc"),"ethnic_count"),
 ("topic:31/ethnic_composition","Thành phần dân tộc",("thành phần dân tộc","những dân tộc nào","tỷ lệ dân tộc"),"ethnic_composition"),
 ("topic:31/distribution","Phân bố dân cư",("phân bố dân cư",),"population_distribution"),
 ("topic:31/urban_rural","Dân số thành thị và nông thôn",("dân số thành thị","dân số nông thôn"),"urban_rural"),
 ("topic:31/age_structure","Cơ cấu độ tuổi",("cơ cấu độ tuổi",),"age_structure"),
 ("topic:31/growth","Tỷ lệ tăng dân số",("tỷ lệ tăng dân số","tăng dân số"),"population_growth"),
 ("topic:31/labor","Nguồn lao động",("nguồn lao động",),"labor"),
 ("topic:31/migration","Di cư",("di cư",),"migration"),
 ("topic:31","Cơ cấu dân cư",("cơ cấu dân cư","dân cư","dân tộc"),"demography"),
 ("topic:32","Giáo dục, khoa học và công nghệ",("giáo dục","khoa học","công nghệ"),"education"),
 ("topic:33","Giao thông, hạ tầng",("giao thông","cơ sở hạ tầng","đô thị hóa"),"infrastructure"),
 ("topic:34","Chủ quyền, biên giới",("chủ quyền","biên giới","quốc phòng","an ninh"),"sovereignty"),
 ("topic:35","Thành tựu và định hướng",("thành tựu","định hướng phát triển"),"development"),
 ("topic:36","Điểm du lịch",("điểm du lịch","thắng cảnh","điểm tham quan"),"highlights"),
 ("topic:37","Vui chơi, giải trí",("check in","vui chơi","giải trí"),"recreation"),
 ("topic:38","Sản phẩm du lịch",("sản phẩm du lịch","loại hình du lịch"),"tourism_products"),
 ("topic:39","Dịch vụ du lịch",("nhà hàng","khách sạn","dịch vụ du lịch"),"services"),
 ("topic:40","Tuyến và trải nghiệm du lịch",("tuyến du lịch","tiềm năng du lịch","trải nghiệm"),"tourism_routes"),
 ("overview","Tổng quan",("tổng quan","giới thiệu chung","du lịch"),"overview"),
)
# Only explicit new routes are enabled; legacy IDs and generic wording stay stable.
_DEEP_ROWS=tuple((f["id"],f["label"],tuple(term.replace(";", " zzclauseboundaryzz ") for term in facet_terms(f)),None)
                 for f in deep_facets() if f["routing"]=="EXACT_NEW")
_DEEP_IDS=frozenset(row[0] for row in _DEEP_ROWS)
FACETS=FACETS+_DEEP_ROWS
BY_ID={row[0]:row for row in FACETS}
# Known output requests must not be treated as subject matter.
OPERATIONAL={"WEATHER","CURRENT_STATUS","ITINERARY","ROUTE","RISK","PLAN_B","PRICE","OPENING_HOURS","ACCESSIBILITY","ENTRY","SERVICE","TOURISM_MANAGEMENT","CURRENT_EVENTS","MEDIA","KNOWLEDGE_GAP","TOURIST_PROFILE"}
TYPE_DEFAULT={"PERSON":"topic:15","FESTIVAL":"topic:19","BELIEF":"topic:20","FOOD":"topic:26","DYNASTY":"topic:11","ARCHAEOLOGICAL_CULTURE":"topic:09/archaeological_cultures"}
NUMERIC_PREFIX="topic:31/"
EXACT_FIELDS={"topic:31","topic:26/origin","topic:26/serving","topic:10","topic:18/customs","topic:15","topic:12","topic:13","topic:34"}
@lru_cache(maxsize=512)
def _term_forms(term):
    # Only static taxonomy/intent terms are cached, never user questions.
    return " "+normalize(term)+" ", " "+normalize(term,fold=True)+" "

def _phrase_context(text):
    bounded=re.sub(r"[;\n]+", " zzclauseboundaryzz ", str(text))
    normal=normalize(bounded)
    return " "+normal+" ",normal==normalize(bounded,fold=True)

def _phrase_in(context,term):
    q,unaccented=context
    exact,folded=_term_forms(term)
    return exact in q or (unaccented and folded in q)

def _phrase(text,term):
    return _phrase_in(_phrase_context(text),term)

def _listed_religious_ritual(context):
    """A bare ritual item, rather than an unrelated qualified ceremony.

    Only used with explicit religion and places-of-worship topics. Accept
    list order/quantifiers without treating an arbitrary following noun as
    a religious rite. Masked entities and clause separators remain boundaries.
    """
    text, plain = context
    ritual = "nghi le" if plain else "nghi lễ"
    endings = ("và", "hoặc", "hay", "cùng", "tôn giáo", "tín ngưỡng",
               "cơ sở thờ tự", "công trình thờ tự", "ở", "tại", "gắn với",
               "nào", "là gì", "như thế nào", "zzsubjectboundaryzz", "zzclauseboundaryzz")
    endings = tuple(normalize(x, fold=plain) for x in endings)
    for match in re.finditer(r"(?<!\w)" + ritual + r"(?!\w)", text):
        tail = text[match.end():].strip()
        if not tail or any(tail == end or tail.startswith(end + " ") for end in endings):
            return True
    return False


def _facets(text):
    from answer_focus import request_phrase

    def matches(facet, phrase_context):
        terms = BY_ID[facet][2]
        if facet == "topic:27":
            return request_phrase(phrase_context[0], *terms)
        return any(_phrase_in(phrase_context, term) for term in terms)

    context=_phrase_context(text)
    rows=[row[0] for row in FACETS if matches(row[0], context)]
    # Mask matched deep phrases before rechecking generic parent keywords,
    # including broad terms from another parent ("lịch sử lãnh thổ", for
    # example, is not a separate request for general local history).
    # Token spans retain separation and work for accented and plain input.
    if any(f in _DEEP_IDS for f in rows):
        tokens=context[0].split()
        masked=tokens[:]
        for f in rows:
            if f not in _DEEP_IDS: continue
            for term in BY_ID[f][2]:
                exact,folded=_term_forms(term)
                parts=(folded if context[1] else exact).split()
                for i in range(len(tokens)-len(parts)+1):
                    if tokens[i:i+len(parts)]==parts:
                        masked[i:i+len(parts)]=["__deep__"]*len(parts)
        remaining=(" "+" ".join(masked)+" ",context[1])
        rows=[f for f in rows if (not f.startswith("topic:") and f != "overview") or "/" in f
              or matches(f, remaining)]
    # An explicitly listed ritual alongside religion and places of worship
    # needs its own evidence, not just a paragraph about a pagoda. Do not
    # infer religious rituals from unrelated ceremonies or festival wording.
    ritual = "topic:20/ritual_practice"
    if ("topic:20" in rows and "topic:21" in rows and not any(f == "topic:19" or f.startswith("topic:19/") for f in rows)
            and ritual not in rows
            and _listed_religious_ritual(context)):
        rows.append(ritual)
    # In alternative descriptions of festivals, "cultural" modifies the
    # event. Keep any separate culture request, including a second clause.
    if "topic:18" in rows and "topic:19" in rows:
        remaining = context[0]
        for term in ("lễ hội hoặc sự kiện văn hóa", "lễ hội hay sự kiện văn hóa",
                     "sự kiện văn hóa hoặc lễ hội", "sự kiện văn hóa hay lễ hội"):
            forms = _term_forms(term)
            remaining = remaining.replace(forms[int(context[1])], " zzfestivalboundaryzz ")
        if not _phrase_in((remaining, context[1]), "văn hóa"):
            rows = [f for f in rows if f != "topic:18"]

    # A broad history keyword embedded in a named narrower facet is not
    # an additional request. Remove only those token spans before checking
    # whether the user independently asked for general history.
    if "topic:09" in rows and any(x in rows for x in ("topic:11","topic:12","topic:13","topic:15","topic:16")):
        remaining=context[0]
        specific_history=("thời kỳ lịch sử","sự kiện lịch sử","mốc lịch sử","lịch sử cách mạng","nhân vật lịch sử","di sản lịch sử")
        for term in specific_history:
            exact,folded=_term_forms(term)
            remaining=remaining.replace(folded if context[1] else exact," ")
        if not any(_phrase_in((remaining,context[1]),k) for k in BY_ID["topic:09"][2]):
            rows=[x for x in rows if x!="topic:09"]

    if any(x.startswith(NUMERIC_PREFIX) for x in rows):
        rows=[x for x in rows if x!="topic:31"]
    if any(x in rows for x in ("topic:31/population_density","topic:31/urban_rural","topic:31/growth")):
        # Mask only the matched phrase spans, using the same accent policy
        # as the facet matcher. A standalone population request must survive.
        tokens=context[0].split()
        masked=tokens[:]
        for key in ("mật độ dân số","dân số thành thị","dân số nông thôn","tỷ lệ tăng dân số","tăng dân số"):
            exact,folded=_term_forms(key)
            parts=(folded if context[1] else exact).split()
            for i in range(len(tokens)-len(parts)+1):
                if tokens[i:i+len(parts)]==parts:
                    masked[i:i+len(parts)]=["__measure__"]*len(parts)
        remaining=(" "+" ".join(masked)+" ",context[1])
        if not any(_phrase_in(remaining,k) for k in ("dân số","bao nhiêu người")):
            rows=[x for x in rows if x!="topic:31/population_total"]
    # Generic audience wording is not a tourism overview request when a
    # specific subject is already asked. Explicit "tổng quan" stays.
    if len(rows)>1 and not any(_phrase_in(context,k) for k in ("tổng quan","giới thiệu chung","và du lịch","kinh tế và du lịch")):
        rows=[x for x in rows if x!="overview"]
    return rows

def _general_local_culture(masked):
    """Allow regional context for a general question, never a narrower subject."""
    if not _phrase(masked, "văn hóa địa phương"):
        return False
    # The place name has already been resolved. Any other unrecognized
    # detail could constrain locality, community, event or time.
    remainder = re.sub(
        r"\b(?:zzsubjectboundaryzz|van hoa dia phuong|giai thich|gioi thieu|ke|thuyet minh|"
        r"huong dan vien|hdv|du khach|khach|doan|dac sac|noi bat|tieu bieu|dac trung|"
        r"hay|xin|vui long|giup|minh|toi|ban|mot|vai|nhung|cac|net|dieu|gi|nao|"
        r"trong|ve|tai|o|ma|nen|can|de|cho|cua|co|la|nhu|the|duoc)\b",
        " ", normalize(masked, fold=True))
    return not remainder.strip()


def _without_names(query, recognition):
    words=normalize(query).split()
    for span in recognition.get("mention_spans",[]):
        for i in range(span["start"],min(span["end"],len(words))): words[i]="zzsubjectboundaryzz"
    return " ".join(words)

# A single per-process index for each immutable warehouse snapshot. Do not
# hash every claim per request; test/custom mutable loaders bypass the cache.
from threading import Lock
_typed_index_lock=Lock()
_typed_index_snapshot=None
_typed_index_data=None

class _ClaimPairIndex(dict):
    """Exact pair lookup plus an entity-local index sharing the same row tuples."""
    def __init__(self, pairs):
        super().__init__(pairs)
        groups = defaultdict(list)
        for ordinal, ((entity_id, _), rows) in enumerate(self.items()):
            groups[entity_id].append((ordinal, rows))
        self.by_entity = {key: tuple(values) for key, values in groups.items()}
        # Reverse relation index stores source IDs, not copied claims.
        # It is bound to this same reviewed snapshot. A resource cap disables
        # expanded graph review rather than returning incomplete paths.
        incoming = defaultdict(set)
        memberships = 0
        for (source, _), rows in self.items():
            if not isinstance(source, str):
                continue
            for row in rows:
                links = row.get("relation_links")
                if not isinstance(links, list):
                    continue
                for link in links:
                    if not isinstance(link, dict):
                        continue
                    target = link.get("target_entity_id")
                    if (not isinstance(target, str) or not target.strip()
                            or link.get("review_status") != "ANNOTATED_EXISTING_REVIEWED_CLAIM"):
                        continue
                    if source not in incoming[target]:
                        incoming[target].add(source)
                        memberships += 1
                        if memberships > 100000:
                            self.incoming = None
                            return
        self.incoming = {key: frozenset(values) for key, values in incoming.items()}

    def rows_for(self, entity_ids):
        # Preserve the original pair-index ordering even for interleaved
        # entities. Single-subject lookups never scan unrelated pairs.
        ids = set(entity_ids)
        groups = [group for eid in ids for group in self.by_entity.get(eid, ())]
        if len(ids) > 1:
            groups.sort(key=lambda group: group[0])
        return [row for _, rows in groups for row in rows]

    def relation_rows_for(self, entity_ids):
        if self.incoming is None:
            return []
        ids = set(entity_ids)
        expanded = set(ids)
        for eid in ids:
            sources = self.incoming.get(eid, ())
            if len(sources) > 128:
                return []
            expanded.update(sources)
        if len(expanded) > 258:
            return []
        groups = [group for eid in expanded for group in self.by_entity.get(eid, ())]
        if sum(len(rows) for _, rows in groups) > 2000:
            return []
        return [row for _, rows in sorted(groups, key=lambda group: group[0]) for row in rows]


def _typed_subject_rows(index, entity_ids):
    if isinstance(index, _ClaimPairIndex):
        return index.rows_for(entity_ids)
    # Preserve support for test/custom pair mappings.
    ids = set(entity_ids)
    return [row for (eid, _), rows in index.items() if eid in ids for row in rows]


def _typed_index():
    global _typed_index_snapshot, _typed_index_data
    claims=load_typed_claims()
    def build():
        by_pair=defaultdict(list)
        subjects=set()
        for row in claims:
            eid=row.get("entity_id")
            subjects.add(eid)
            by_pair[(eid,row.get("topic_id"))].append(row)
        return frozenset(subjects),_ClaimPairIndex({k:tuple(v) for k,v in by_pair.items()})
    if not isinstance(claims,tuple):
        return build()
    with _typed_index_lock:
        if claims is not _typed_index_snapshot:
            _typed_index_data=build()
            _typed_index_snapshot=claims
        return _typed_index_data


# Historical event dates are not publication/measurement dates.
# Do not infer event years from prose, nor silently select the first year
# from a request for several periods.
HISTORICAL_EVENT_TOPICS=frozenset(("topic:09","topic:10","topic:11","topic:12","topic:13","topic:15","topic:16","topic:24"))

def _requested_years(text):
    q=normalize(text,fold=True)
    # Explicit "năm 938" and common four-digit historical years.
    # Keep 3-digit counts without a year marker out of temporal routing.
    years=re.findall(r"\b(?:1[0-9]{3}|20[0-9]{2})\b",q)
    years+=re.findall(r"\bnam\s+([1-9]\d{2,3})\b",q)
    return tuple(dict.fromkeys(years))

def _time_constraint(text):
    q=normalize(text,fold=True)
    years=_requested_years(text)
    # Ranges and before/after requests need an interval-aware evidence schema.
    # Until supported, fail closed instead of answering an arbitrary endpoint.
    interval=bool(years) and bool(re.search(r"\b(?:truoc|sau|tu|den|toi|giai doan)\s+(?:nam\s+)?[1-9]\d{2,3}\b",q))
    centuries=bool(re.search(r"\bthe ky\s+(?:[ivxlcdm]+|[0-9]{1,2})\b",q))
    return (years[0] if len(years)==1 and not interval and not centuries else None,
            len(years)>1 or interval or centuries)

_INTEREST = {
    "lich su": "history", "hang dong": "caves", "hang dong va canh quan": "caves",
    "ngam pho": "city",
}
_VISIT_ASK = re.compile(
    r"(?:(?:du khach )?nen trai nghiem (?:o |tai )?@ nhu the nao va diem nao dang uu tien"
    r"|trai nghiem noi bat va cach tham quan hieu qua (?:o|tai) @ la gi"
    r"|(?:o |tai )?@ (?:thi )?nen uu tien diem nao"
    r"|nen uu tien diem nao (?:o|tai) @"
    r"|(?:tham quan|den|di) @ (?:thi )?nen (?:chon|ghe|uu tien) (?:diem|noi) nao"
    r"|(?:o |tai )?@ (?:thi )?nen ghe (?:diem|noi) nao"
    r"|nen (?:chon|ghe) (?:diem|noi) nao (?:o|tai) @"
    r"|(?:du lich |den |toi |di )?@ (?:thi )?nen (?:di dau|tham quan (?:dau|diem nao))"
    r"|(?:toi|minh) (?:muon|dinh) (?:di )?du lich (?:o |tai )?@"
    r"|@ co gi (?:hay|thu vi)(?: de tham quan)?)"
)
_VISIT_FILTER = re.compile(
    r"(?:neu )?(?:(?:toi|minh|khach|du khach|doan|nhom) )?(?P<neg>khong )?(?:thich|muon|me) "
    r"(?P<interest>hang dong va canh quan|hang dong|lich su|ngam pho) (?:thi )?"
)


def visit_preference(query, recognition):
    """Interpret a preference only in a single-place visit-choice request."""
    subjects = recognition.get("entities") or []
    if (len(subjects) != 1 or not subjects[0].get("is_geographic")
            or recognition.get("purpose", "LOOKUP") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or subjects[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    masked = normalize(_without_names(query, recognition), fold=True)
    masked = re.sub(r"zzsubjectboundaryzz(?: zzsubjectboundaryzz)*", "@", masked)
    prefix = _VISIT_FILTER.match(masked)
    preference = prefix
    if not _VISIT_ASK.fullmatch(masked[prefix.end():] if prefix else masked):
        # A trailing conditional is scoped to a complete single-place request.
        # Never absorb a second preference, a second location or a live question.
        ask, marker, tail = masked.rpartition(" neu ")
        if prefix or not marker or not _VISIT_ASK.fullmatch(ask):
            return None
        preference = _VISIT_FILTER.fullmatch(tail + " ")
        if not preference or tail.endswith(" thi"):
            return None
    return {"interest": _INTEREST[preference["interest"]] if preference else None,
            "exclude": bool(preference and preference["neg"])}


_VOLATILE_VISIT = re.compile(
    r"\b(?:hom nay|toi nay|ngay mai|tuan nay|hien nay|hien tai|gio mo cua|mo cua|dong cua|"
    r"phi vao cua|phi tham quan|mien phi|gia vao|[0-9]+ (?:nghin|ngan|trieu) dong|"
    r"gia [0-9]+ (?:nghin|ngan|trieu)|tam (?:ngung|dung|dong)|ngung don khach|"
    r"mo luc|dong luc|gio don khach|"
    r"gia ve|ve vao|[0-9]+ dong|vnd|lich (?:mo|trinh|dien|chay)|xep hang|hang nhat|tot nhat|"
    r"dep nhat|dung dau|so mot|bat buoc|phun lua|phun nuoc|[0-9]+ (?:gio|phut))\b"
)


def _time_or_price_detail(text):
    return (_VOLATILE_VISIT.search(normalize(text, fold=True))
            or re.search(r"\b(?:gia vao cua|mo tu|lich phun|lich bieu dien)\b",
                         normalize(text, fold=True))
            or re.search(r"\b\d+(?:[.:]\d{2,3}|\s*(?:h\d{0,2}|k|đ|vnd))\b", text.casefold()))


def _visit_matches(text, preference):
    # Require a concrete recommendation and an activity in the same fact.
    # A slot or an interest label alone cannot establish a match.
    value = normalize(text, fold=True)
    if (len(value) > 1100 or _time_or_price_detail(text) or value.count("neu ") > 1
            or re.search(r"\b(?:khong|chua) (?:nen|the|co|duoc|thich|muon|phu hop)\b", value)):
        return False
    intro = re.fullmatch(
        r"(?:neu (?:thich|muon) (.+?) )?(?:co the |nen )?(?:uu tien|chon|ghe tham|ghe) (.+)", value)
    if not intro:
        return False
    category = _INTEREST.get(intro[1])
    wanted = preference["interest"]
    if intro[1] and not category:
        return False
    if wanted and (not category or (category == wanted) == preference["exclude"]):
        return False
    activity = re.search(r"\b(?:quan sat|chu y|tim hieu|chiem nguong|ngam|kham pha|xem)\b", intro[2])
    if not activity:
        return False
    site = re.sub(r"(?: (?:de|hay|thu|nen|co the))+$", "", intro[2][:activity.start()].strip())
    detail = intro[2][activity.end():].strip()
    # One recommendation must not bring a second, unfiltered choice along.
    if re.search(r"\b(?:nen|co the|sau do|tiep theo) (?:uu tien|chon|ghe|den|toi)\b", detail):
        return False
    if len(detail.split()) < 2 or re.match(r"(?:mot|cac|nhung|bat ky) ", site):
        return False
    cues = {
        "history": r"bao tang|di tich|thanh co|den tho|khu luu niem|di chi|nha co|nha tho|dai noi",
        "caves": r"hang|dong|nui|vom da|thach nhu",
        "city": r"song|cau|pho|quang truong|ben cang",
    }
    original = re.findall(r"\w+", unicodedata.normalize("NFC", text))
    if len(original) != len(value.split()):
        return False
    start = len(value[:intro.start(2)].split())
    # Inspect only the name immediately following the site type. Initials
    # in a later instruction do not turn a generic site into a named one.
    for kind, pattern in cues.items():
        if category and category != kind:
            continue
        match = re.search(r"\b(?:" + pattern + r") \w+", site)
        if match:
            first = start + len(site[:match.end()].split()) - 1
            if first < len(original) and original[first][0].isupper():
                return True
    return False


def _reviewed_guide_examples(row):
    """Keep an explicitly scoped guide packet distinct from frequency data."""
    text, scope = row.get("value"), row.get("scope")
    if (not isinstance(text, str) or not isinstance(scope, str) or "%" in text
            or len(text) > 1200 or row.get("domain") != "GUIDE"
            or row.get("topic_id") != "topic:36/site_interpretation"
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("verification_method") != "MANUAL_AUTHORITATIVE_SOURCE_REVIEW"
            or row.get("evidence_grade") != "AUTHORITATIVE_SOURCE_SCOPED"
            or "khong phai khao sat" not in normalize(scope, fold=True)):
        return False
    header, _, body = text.partition("\n")
    heading = normalize(header, fold=True)
    # "Tỉnh ... hiện nay" can qualify an administrative area. Only allow
    # the exact place in an editorial title with the survey disclaimer.
    # Check all other header text, and every word in the body, as before.
    place = row.get("entity")
    checked_header = header
    if isinstance(place, str) and place.strip():
        checked_header = re.sub(
            r"(\bvề du lịch (?:tỉnh|thành phố) " + re.escape(place.strip()) +
            r") hiện nay(?= \(không phải thống kê tần suất câu hỏi của khách\)[:.]?\s*$)",
            r"\1", header, count=1, flags=re.IGNORECASE)
    if (not heading.startswith("goi y hoi dap ")
            or "khong phai thong ke tan suat" not in heading
            or _FREQUENCY.findall(heading) != ["tan suat"]
            or _FREQUENCY.search(normalize(body, fold=True))
            or _time_or_price_detail(checked_header + "\n" + body)):
        return False
    return sum(bool(re.match(r"^\s*•\s*[^?]+\?\s+\S", line))
               for line in body.splitlines()) >= 2


def _attributed_faq(row):
    """Return true for a dated observation only, never for a survey estimate."""
    from datetime import date
    from knowledge_claims import claim_citations

    text = row.get("value")
    if (not isinstance(text, str) or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or _time_or_price_detail(text)):
        return False
    normalized = normalize(text, fold=True)
    if (len(text) > 1200 or "%" in text
            or len(_FREQUENCY.findall(normalized)) != 1
            or not re.search(r"\b(?:goi y|giai thich|tra loi|co the)\b", normalized)
            or re.search(r"\b(?:vi du|gia dinh|minh hoa|khong|chua|ty le|nhat|phan tram)\b", normalized)):
        return False
    for item in claim_citations(row):
        try:
            mark = date.fromisoformat(item.get("published_at"))
        except (ValueError, TypeError):
            continue
        if not isinstance(item.get("source"), str) or not item.get("locator"):
            continue
        publisher = normalize(item["source"], fold=True)
        if not publisher or mark > date.today() or mark.isoformat() != item["published_at"]:
            continue
        if normalized.startswith(f"theo {publisher} nam {mark.year} khach thuong hoi "):
            return True
        if (normalized.startswith("khach co the hoi ")
                and f" {publisher} tung mo ta day la cau thuong gap nam {mark.year} " in normalized
                and " goi y " in normalized):
            return True
    return False


_FREQUENCY = re.compile(
    r"\b(?:thuong hoi|thuong gap|hay hoi|pho bien nhat|tan suat|"
    r"(?:thuong|hay) thac mac|(?:tren muoi|da so|phan lon) (?:du )?khach)\b"
)


def guide_faq_subject(query, recognition):
    """Exact single geographic FAQ request; never a generic or operational override."""
    subjects = recognition.get("entities", [])
    if (len(subjects) != 1 or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or not subjects[0].get("is_geographic")
            or subjects[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    masked = _without_names(query, recognition)
    faq_text = normalize(re.sub(r"\b(?:zzsubjectboundaryzz\s*)+", " subject ", masked))
    if faq_text not in {
        "những câu hỏi du khách thường hỏi về subject và cách hdv giải thích chính xác là gì",
        "câu hỏi du khách thường hỏi về subject",
        "những câu hỏi thường gặp về subject dành cho hdv",
    }:
        return None
    return subjects[0]["entity_id"]


_RECIPIENT = r"(?:tôi|mình|em|anh|chị)"
_BROAD_INTRO = (
    # Match complete requests after names have been masked. Never remove
    # particles from the original text: a name can itself end in "Nhé".
    rf"(?:(?:bạn )?(?:cho {_RECIPIENT} hỏi|xin hỏi) )?"
    r"(?:(?:(?:bạn )?hãy |bạn có thể )?"
    rf"(?:giới thiệu(?: (?:cho|giúp) {_RECIPIENT})?(?: chi tiết| đầy đủ)?(?: về)?|"
    rf"(?:cho {_RECIPIENT} biết )?tổng quan(?: về)?|tìm hiểu về|cho (?:tôi|mình) biết về|"
    r"kể cho (?:tôi|mình) nghe về) SUBJECT(?: chi tiết| đầy đủ)?"
    r"|SUBJECT (?:có gì đặc biệt|có gì nổi bật))"
    r"(?: được không)?(?: nhé| ạ)?")


def _word_spellings(match):
    # Expand only literal words in our grammar. Folding the user's request
    # would make a different accented word (e.g. "thiêu") match "thiệu".
    word = match.group()
    # A standalone "A" may identify a site or a section of a building.
    return word if word.isascii() or word == "ạ" else f"(?:{word}|{normalize(word, fold=True)})"


_MIXED_BROAD_INTRO = re.compile(re.sub(r"[^\W\d_]+", _word_spellings, _BROAD_INTRO))


def is_place_overview(query, recognition):
    """Allow intent routing to use the exact same scoped grammar as synthesis."""
    entities = recognition.get("entities", ())
    return _rich_overview_plan(_without_names(query, recognition), entities, recognition,
                               "DESTINATION") is not None


def _rich_overview_plan(masked, subjects, recognition, primary):
    """Expand an explicitly broad introduction, never a pinpoint/live question.

    Scope comes from exact recognition. Use the existing typed evidence and
    catalog-reference rules, rather than generating new factual content.
    """
    if (len(subjects)!=1 or not subjects[0].get("is_geographic")
            or len(recognition.get("mention_spans", ())) != 1
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or recognition.get("unresolved_geographic_mentions")
            or subjects[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"
            or recognition.get("purpose","LOOKUP")!="LOOKUP"):
        return None
    # A market name alone can trigger the shopping intent. The complete
    # masked request must still be an introduction, with no purchase terms.
    named_market = primary == "SHOPPING" and normalize(subjects[0].get("name")).startswith("chợ ")
    if primary not in {"GENERAL_QA","DESTINATION","TOURISM","GUIDE_SCRIPT"} and not named_market:
        return None
    # Only the entire broad request qualifies. Explicit qualifiers such as
    # dates, prices, safety, why, exclusions and "briefly" stay on old routes.
    request=re.sub(r"\bzzsubjectboundaryzz(?: zzsubjectboundaryzz)*\b",
                   " SUBJECT ",masked)
    request=" ".join(request.split())
    if not _MIXED_BROAD_INTRO.fullmatch(request):
        return None
    entity=subjects[0]
    entity_type=entity.get("entity_type")
    detailed=bool(re.search(r"\b(?:chi tiet|day du)\b", normalize(request, fold=True)))
    if entity_type in {"DESTINATION","PROVINCE","CITY","DISTRICT","COMMUNE"}:
        facets=["overview","topic:09","topic:18","topic:27","topic:26","topic:36"]
        if detailed:
            facets=["overview","topic:01","topic:09","topic:16","topic:18",
                    "topic:27","topic:25","topic:26","topic:36","topic:40"]
    elif entity_type in {"RIVER","BAY","ISLAND","PENINSULA","MOUNTAIN","CAVE","NATURAL_SITE"}:
        facets=["overview","topic:01","topic:02","topic:08","topic:36"]
    else:
        facets=["overview","topic:09","topic:27","topic:18","topic:36"]
    return {"version":VERSION,"action":"LOOKUP","topics":facets,"excluded_topics":[],
            "duration_minutes":None,"scope_mode":"SHARED","year":None,
            "time_unresolved":False,"rich_overview":True,
            "answer_depth":"DETAILED" if detailed else "BALANCED",
            "jobs":[{"entity":entity,"facet":f,"label":BY_ID[f][1],
                     "strict":False} for f in facets]}


# A facet identifies the subject area. These narrower requests also need a
# reviewed question tied to the exact object and relation being asked about.
_SPECIALIST_DETAILS = (
    ("topic:26/ingredients", "nguyên liệu của sản phẩm được hỏi",
     r"\b(?:dung|lam tu|che bien tu|chon) (?:loai )?(?:ca|gao|bot|thit|hat|nguyen lieu) (?:nao|gi)\b"),
    ("topic:25/craft_products", "công dụng của sản phẩm thủ công",
     r"\b(?:tranh|gom|do go|do thu cong|san pham lang nghe)\b.*"
     r"\b(?:dung|su dung) (?:de |vao viec )?(?:tho cung|tho tu|trang tri)\b"),
    ("topic:22/folk_performance", "trình tự các phần diễn xướng",
     r"\b(?:hat|mua|dien xuong|trinh dien)\b.*\b(?:chang|phan dien|giai doan|lop dien) nao\b"),
    ("topic:27", "các bộ phận của công trình",
     r"\b(?:bo phan|hang muc|cau kien)(?: cau thanh)? (?:nao|gi)\b"),
    ("topic:04", "tên các dòng sông được hỏi",
     r"\b(?:nam|o|toa lac) giua (?:hai |ba |cac |nhung )?(?:dong )?song (?:nao|gi)\b"),
    ("topic:17/livelihoods", "sinh kế của nhóm cư dân được hỏi",
     r"\b(?:sinh ke (?:gi|nao)|muu sinh bang nghe gi|song bang nghe gi|lam nghe gi)\b"),
)
_CRAFT_USES = (
    ("công dụng thờ cúng", r"\b(?:tho cung|tho tu)\b"),
    ("công dụng trang trí", r"\b(?:trang tri|bay tri)\b"),
)


def _specialist_detail_plan(query, masked, subjects, action, year, time_unresolved):
    if (action != "LOOKUP" or len(subjects) != 1 or not subjects[0].get("is_geographic")
            or len(query) > 280):
        return None
    text = normalize(masked, fold=True)
    jobs = []
    for facet, label, cue in _SPECIALIST_DETAILS:
        if not re.search(cue, text):
            continue
        roles = [(name, pattern) for name, pattern in _CRAFT_USES if re.search(pattern, text)] if facet == "topic:25/craft_products" else []
        jobs.append({"entity": subjects[0], "facet": facet, "label": label, "strict": True,
                     "reviewed_detail_question": normalize(query), "required_roles": roles})
    if not jobs:
        return None
    return {"version": VERSION, "action": action, "topics": [job["facet"] for job in jobs],
            "excluded_topics": [], "scope_mode": "EXACT_DETAIL", "duration_minutes": None,
            "year": year, "time_unresolved": time_unresolved, "jobs": jobs,
            "specialist_detail_scope": True, "shared_qualified_gap_scope": True}


# Strip only grammatical framing. The remaining words must still form a
# complete introduction with one subject. In particular, an unrecognised
# landmark before a recognised province cannot disappear with the masking.
_AUDIENCE = r"(?:toi|minh|em|anh|chi|khach|du khach|doan khach)"
_BRIEF = r"(?:vai|doi|mot vai) net(?: chinh)?"
_INTRO = re.compile(
    rf"(?:(?:ban(?: co the)?|hay|xin|vui long|{_AUDIENCE} muon(?: biet)?) )?"
    rf"(?:(?:cho|giup) {_AUDIENCE} (?:xin )?)?"
    rf"(?:(?:gioi thieu|ke|noi|tom tat|tim hieu)(?: (?:cho|giup) {_AUDIENCE})?"
    rf"(?: chung| ngan gon| so luoc| so qua| qua| tong quan| {_BRIEF})?|"
    rf"tong quan|{_BRIEF}|mot doan gioi thieu|thong tin(?: chung)?|du lich)(?: ve)?"
)
_INTRO_END = re.compile(
    rf"(?: (?:cho|giup) {_AUDIENCE})?(?: duoc khong)?(?: (?:nhe|nha|voi|vay|a)){{0,2}}$"
)


def _explicit_overview(masked):
    request = normalize(masked, fold=True)
    request = re.sub(r"\bzzsubjectboundaryzz(?: zzsubjectboundaryzz)*\b", "@", request)
    request = re.split(r"\b(?:chua|khong) can\b", request, maxsplit=1)[0].strip()
    request = _INTRO_END.sub("", request)
    if request == "@":
        return True
    if re.fullmatch(r"(?:du lich )?@ co (?:net )?gi(?: dac biet| noi bat| dang chu y)?", request):
        return True
    request = request.removesuffix(" noi chung")
    return request.endswith(" @") and bool(_INTRO.fullmatch(request[:-2]))


_LOCAL_RELATION_TOPICS = (
    ("topic:36", "Địa điểm liên quan", ("địa điểm", "địa danh", "điểm tham quan", "thắng cảnh")),
    ("topic:15", "Nhân vật liên quan", ("nhân vật", "danh nhân")),
    ("topic:12", "Sự kiện liên quan", ("sự kiện", "mốc lịch sử", "biến cố")),
    ("topic:16", "Di sản liên quan", ("di sản", "di tích")),
)
_RELATION_PREDICATE = re.compile(
    r"\b(?:(?:moi )?(?:lien he|lien quan|quan he|ket noi)(?: truc tiep| mat thiet)? (?:voi|den|toi)"
    r"|zzrelationattachedzz(?: lien| bo| truc tiep)? voi)\b"
)
_RELATION_LIST = re.compile(r"\b(?:nhung|cac|nao|gi|ke ten|liet ke)\b")
_RELATION_CONTROL = re.compile(
    r"\b(?:(?P<exclude>khong (?:can|hoi|ke|lay|de cap)|dung (?:noi|ke|lay|de cap)|loai tru|(?<!khong )bo qua)"
    r"|(?P<only>(?<!khong )chi (?:can|hoi|lay|giu|noi ve|muon biet))"
    r"|(?P<keep>zzrelationcontrastzz|nhung(?= (?:van|can|giu)\b)|van (?:can|hoi|giu|muon biet)))\b"
)


def _local_relation_topics(text):
    context = _phrase_context(text)
    return {facet for facet, _, terms in _LOCAL_RELATION_TOPICS
            if any(_phrase_in(context, term) for term in terms)}


def local_relationship_plan(query, recognition, primary):
    """A place-specific list needs evidence for each requested category."""
    subjects = recognition.get("entities", ())
    if (primary not in {"RELATIONSHIPS", "GENERAL_QA", "FESTIVAL", "GEOGRAPHY"}
            or recognition.get("purpose", "LOOKUP") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or len(subjects) != 1 or not subjects[0].get("is_geographic")
            or subjects[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    masked = _without_names(query, recognition)
    # Preserve the distinction between gắn and gần, and between nhưng and những.
    masked = re.sub(r"\bgắn\b(?= (?:liền |bó |trực tiếp )?với\b)", "zzrelationattachedzz", masked)
    masked = re.sub(r"\bnhưng\b", "zzrelationcontrastzz", masked)
    scope = normalize(masked, fold=True)
    controls = list(_RELATION_CONTROL.finditer(scope))
    directives = [(match.lastgroup, scope[match.end():end]) for match, end in
                  zip(controls, [match.start() for match in controls[1:]] + [len(scope)])]
    main = scope[:controls[0].start()] if controls else scope
    leading_only = not main.strip() and bool(directives) and directives[0][0] == "only"
    if leading_only:
        main = directives[0][1]
    clauses = _RELATION_PREDICATE.split(main, maxsplit=1)
    if len(clauses) != 2:
        return None
    left, right = clauses
    subject = "zzsubjectboundaryzz"
    if (subject in left) == (subject in right) or not (leading_only or _RELATION_LIST.search(main)):
        return None
    requested = right if subject in left else left
    topics = _local_relation_topics(requested)
    if not topics or (primary == "FESTIVAL" and len(topics) == 1
                      and any(_phrase(requested, term) for term in ("lễ hội", "ngày hội", "festival"))):
        return None

    excluded = set()
    for directive, clause in directives:
        affected = _local_relation_topics(clause)
        if directive == "exclude":
            topics -= affected
            excluded |= affected
        elif directive == "only" and affected:
            excluded |= topics - affected
            topics = affected
            excluded -= affected
        elif directive == "keep":
            topics |= affected
            excluded -= affected
    entity = subjects[0]
    jobs = [{"entity": entity, "facet": facet, "label": label, "strict": True}
            for facet, label, _ in _LOCAL_RELATION_TOPICS if facet in topics]
    if not jobs:
        return None
    year, time_unresolved = _time_constraint(" ".join([main, *(clause for directive, clause in directives
                                                            if directive != "exclude")]))
    return {"version": VERSION, "action": "LOOKUP", "scope_mode": "SHARED", "duration_minutes": None,
            "topics": [job["facet"] for job in jobs],
            "excluded_topics": [facet for facet, _, _ in _LOCAL_RELATION_TOPICS if facet in excluded], "jobs": jobs,
            "year": year, "time_unresolved": time_unresolved, "local_relationship_scope": True,
            "shared_qualified_gap_scope": True}


_LOCAL_MAIN_FACETS = {"topic:09": "HISTORY", "topic:26": "FOOD", "topic:40": "TOURISM",
                      "topic:03/seasonal_tourism": "TOURISM"}


def _local_main_facet(query):
    if is_seasonal_travel_query(query) or (
            any(_phrase(query, term) for term in ("tham quan", "thăm", "du lịch"))
            and any(_phrase(query, term) for term in ("mùa nào", "tháng nào"))
            and not any(_phrase(query, term) for term in ("mấy giờ", "dự báo", "hôm nay", "mở cửa"))):
        return "topic:03/seasonal_tourism"
    facets = _facets(query)
    if len(facets) == 1 and facets[0] in _LOCAL_MAIN_FACETS:
        if facets[0] != "topic:26" or any(_phrase(query, term) for term in FOOD_MENU_CUES):
            return facets[0]
    return None


def qualified_geographic_plan(query, recognition):
    """Plan independent requirements about one resolved place and stable core."""
    entities = recognition["entities"]
    if (len(query) > 1000 or len(entities) != 1 or not entities[0]["is_geographic"]
            or recognition["purpose"] != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific")):
        return None
    clauses = list(local_requirement_clauses(query, _local_main_facet))
    if len(clauses) < 2:
        return None
    entity = entities[0]
    supplementary = []
    food_checks = []
    main = None
    for clause in clauses:
        if waiver := requirement_waiver(clause):
            # A leading waiver suppresses only this clause. An inline waiver
            # with its own preceding request is left to the existing planner.
            if normalize(clause[:waiver.start()]) not in {"", "tôi", "mình", "em", "và", "nhưng"}:
                return None
            continue
        checks = tuple(geographic_followups(clause))
        if checks:
            supplementary.extend({"entity": entity, "facet": f"request:{key}", "label": label,
                                  "strict": True, "hold": True} for key, label in checks)
        elif _facets(clause) == ["topic:31/population_total"]:
            year, unresolved = _time_constraint(clause)
            label = f"dân số năm {year}" if year else "dân số theo mốc và địa giới được hỏi"
            supplementary.append({"entity": entity, "facet": "topic:31/population_total",
                                  "label": label, "strict": True, "year": year,
                                  "hold": unresolved or not year})
        elif needs := required_food_checks(clause):
            food_checks.extend(needs)
        else:
            if main is not None or not (facet := _local_main_facet(clause)):
                return None
            year, unresolved = _time_constraint(clause)
            main = {"entity": entity, "facet": facet, "label": BY_ID[facet][1], "strict": True,
                    "year": year, "hold": unresolved}
            if explicit_focus_gap(clause, _LOCAL_MAIN_FACETS[facet]) or explicit_causal_request(clause, _LOCAL_MAIN_FACETS[facet]):
                return None
    if not main:
        return None
    primary = _LOCAL_MAIN_FACETS[main["facet"]]
    if food_checks and primary != "FOOD":
        return None
    jobs = [main, *{(job["facet"], job.get("year"), job["label"]): job for job in supplementary}.values()]
    return {"action": "LOOKUP", "version": VERSION, "output_intent": primary,
            "qualified_geographic_scope": True, "jobs": jobs, "scope_mode": "CLAUSE",
            "topics": list(dict.fromkeys(job["facet"] for job in jobs)), "duration_minutes": None,
            "response_structure": build_response_structure(query, primary),
            "food_requirements": tuple(dict.fromkeys(food_checks))}


def plan_query(query, recognition, primary, *, typed_view=None):
    """Return bounded local work units; a supplied QA view avoids global reads."""
    def index_view():
        return _typed_index() if typed_view is None else typed_view
    food_text, food_exclusions = split_food_request(query)
    food_requirements = required_food_checks(food_text)
    serving = food_serving_request(food_text, culinary_context=primary == "FOOD")
    if primary in {"PRICE", "OPENING_HOURS", "CURRENT_STATUS"} and serving and food_requirements:
        primary = "FOOD"
    if primary in OPERATIONAL or recognition.get("ambiguities") or recognition.get("unresolved_specific"):
        return None
    subjects=list(recognition.get("entities",[]))
    if not subjects or any(e.get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION" for e in subjects):
        return None
    if recognition.get("purpose") == "COMPARE":
        from comparison_detail import comparison_plan
        if detail := comparison_plan(query, recognition):
            return {"version": VERSION, **detail}
    masked=_without_names(query,recognition)
    if (typed_view is None and shared_knowledge_authority() and len(subjects) == 1
            and primary in {"ARCHITECTURE", "PEOPLE", "HISTORY", "CULTURE", "HERITAGE",
                            "GENERAL_QA", "DESTINATION", "ADMIN"}):
        from reviewed_subject_profiles import profile_plan
        if profile := profile_plan(masked, recognition, lambda: index_view()[1]):
            return {"version": VERSION, **profile}
    if primary in {"TOURISM", "DESTINATION", "GENERAL_QA"} and (choice := visit_preference(query, recognition)):
        return {"version": VERSION, "action": "LOOKUP", "scope_mode": "SHARED",
                "topics": ["topic:40"], "excluded_topics": [], "duration_minutes": None,
                "shared_qualified_gap_scope": True, "visit_preference": choice,
                "jobs": [{"entity": subjects[0], "facet": "topic:40", "strict": True,
                          "visit_preference": choice, "label": "Gợi ý tham quan"}]}
    if primary in {"GENERAL_QA", "RELATIONSHIPS", "CULTURE", "ECONOMY", "FOOD", "RELIGION"}:
        from local_detail_scope import detail_job
        if job := detail_job(query, recognition):
            return {"version": VERSION, "action": "LOOKUP", "topics": [job["facet"]],
                    "excluded_topics": [], "scope_mode": "EXACT_DETAIL", "duration_minutes": None,
                    "jobs": [job], "specialist_detail_scope": True, "shared_qualified_gap_scope": True}
    from site_event_detail import site_detail_plan
    if site_detail := site_detail_plan(query, recognition):
        return {"version": VERSION, **site_detail}
    if historical := heritage_plan(query, masked, recognition):
        return {"version": VERSION, **historical}
    rich=_rich_overview_plan(masked,subjects,recognition,primary)
    if rich:
        rich["response_structure"]=build_response_structure(query,primary)
        return rich
    relationships = local_relationship_plan(query, recognition, primary)
    if relationships:
        return relationships
    # Resolve food aliases only for a food-scoped request. The same mapping
    # must be used on both sides of an explicit exclusion.
    food_subjects=[e for e in subjects if not e.get("is_geographic")]
    food_scope=bool(food_subjects) and all(e.get("entity_type")=="FOOD" for e in food_subjects)
    if recognition.get("purpose","LOOKUP")=="COMPARE":
        food_scope=food_scope and len(food_subjects)==len(subjects)

    def food_facets(text, rows):
        rows=list(rows)
        terms = (
            ("nguyên liệu", "topic:26/ingredients"),
            ("gồm những gì", "topic:26/ingredients"),
            ("thành phần gì", "topic:26/ingredients"),
            ("được làm từ những gì", "topic:26/ingredients"),
            ("làm từ gì", "topic:26/ingredients"),
            ("thành phần", "topic:26/ingredients"),
            ("ăn kèm", "topic:26/ingredients"),
            ("ăn cùng", "topic:26/ingredients"),
            ("đặc trưng", "topic:26/ingredients"),
            ("đặc trưng", "topic:26/food_preparation"),
            ("cách chế biến", "topic:26/food_preparation"),
            ("cách nấu", "topic:26/food_preparation"),
            ("cách làm", "topic:26/food_preparation"),
            ("nguồn gốc", "topic:26/origin"),
            ("bắt nguồn từ đâu", "topic:26/origin"),
            ("xuất xứ từ đâu", "topic:26/origin"),
            ("năm ra đời", "topic:26/origin"),
        )
        for term, facet in terms:
            if facet == "topic:26/origin" and "topic:10" in rows:
                continue
            if facet not in rows and _phrase(text, term):
                rows.append(facet)
        if ("topic:26" in rows and any(f.startswith("topic:26/") for f in rows)
                and not any(_phrase(text, term) for term in ("ẩm thực", "đặc sản"))):
            rows.remove("topic:26")
        return rows

    # Explicit trailing exclusions are constraints, not requested topics.
    exclusion=TOPIC_EXCLUSION.search(masked)
    excluded_text = food_exclusions if primary == "FOOD" else exclusion[1] if exclusion else ""
    excluded = _facets(excluded_text)
    guide_topic_scope=(primary=="GUIDE_SCRIPT" or recognition.get("purpose")=="GUIDE_SCRIPT")
    if guide_topic_scope and _phrase(excluded_text,"di sản") and "topic:16" not in excluded:
        excluded.append("topic:16")
    if primary == "FOOD" and food_serving_request(excluded_text, culinary_context=True):
        excluded.append("topic:26/serving")
    if excluded_text and food_scope:
        excluded = food_facets(excluded_text, excluded)
    if excluded and exclusion and primary != "FOOD":
        masked=masked[:exclusion.start()].strip()
    facets=[f for f in _facets(masked) if f not in excluded]
    # General lookup retains its narrower heritage handling. An explicit
    # guide script asking about heritage needs the exact topic and a visible
    # gap if evidence is absent, not an unrelated cultural paragraph.
    if (guide_topic_scope and _phrase(masked,"di sản") and "topic:16" not in facets
            and "topic:16" not in excluded):
        facets.append("topic:16")
    if primary != "FOOD" and not exclusion and not excluded:
        action = recognition.get("purpose", "LOOKUP")
        year, unresolved = _time_constraint(query)
        detail = _specialist_detail_plan(query, masked, subjects, action, year, unresolved)
        if detail:
            return detail
    if primary == "FOOD" and "opening_hours" in food_requirements and "topic:39" in facets:
        service_clauses = [part for part in re.split(r"[.!?;,\n]|\s+và\s+", food_text, flags=re.I)
                           if "topic:39" in _facets(part)]
        if service_clauses and all("opening_hours" in required_food_checks(part) for part in service_clauses):
            facets.remove("topic:39")
    # A geographic culinary question can mention "món đặc trưng" without
    # the literal parent keyword. Keep origin and serving as separate exact
    # evidence requirements; never substitute the destination overview.
    local_food_detail = (primary == "FOOD" and len(subjects) == 1
        and subjects[0].get("is_geographic")
        and recognition.get("purpose", "LOOKUP") == "LOOKUP"
        and not set(facets) - {"overview", "topic:26", "topic:26/origin"}
        and not any(_phrase(masked, t) for t in ("tổng quan", "giới thiệu chung")))
    if local_food_detail and not serving:
        # Asking how to enjoy a dish is distinct from asking for a list.
        # A generic local menu cannot supply the missing serving method.
        serving = any(_phrase(food_text, cue) for cue in (
            "thưởng thức như thế nào", "thưởng thức thế nào", "thưởng thức ra sao"))
    local_food_detail = local_food_detail and (serving or _phrase(food_text, "nguồn gốc"))
    if local_food_detail:
        details = []
        if _phrase(food_text, "nguồn gốc") and "topic:26/origin" not in excluded:
            details.append("topic:26/origin")
        if serving and "topic:26/serving" not in excluded:
            details.append("topic:26/serving")
        if details:
            # A separate request for representative specialties must not
            # disappear when serving/origin is also explicitly requested.
            enumerating = "topic:26" not in excluded and any(_phrase(food_text, term) for term in (
                "đặc sản tiêu biểu", "những món ăn", "các món ăn tiêu biểu",
                "đặc sản nào", "món ăn nào", "đặc sản và nguồn gốc", "ẩm thực và nguồn gốc", "một món",
                *FOOD_MENU_CUES))
            facets = (["topic:26"] if enumerating else []) + details
    # The same explicit seasonal intent used by recognition must route to
    # the specialist typed facet, not an unrelated generic destination summary.
    # Only one geographic subject and no mixed/exclusion request: preserve
    # legacy multi-subject and operational routes.
    seasonal_facet = "topic:03/seasonal_tourism"
    if (primary == "TOURISM" and len(subjects) == 1 and subjects[0].get("is_geographic")
            and not exclusion and is_seasonal_travel_query(masked)
            and not set(facets) - {"overview", seasonal_facet}):
        facets=[seasonal_facet]
    if primary == "GUIDE_SCRIPT" and guide_faq_subject(query, recognition) and not exclusion:
        facets = ["topic:36/site_interpretation"]
    year,time_unresolved=_time_constraint(masked)
    nongeo=[e for e in subjects if not e.get("is_geographic")]
    action=recognition.get("purpose","LOOKUP")
    from guide_request_policy import explicit_intro_script, explicit_route_script
    script=action=="GUIDE_SCRIPT" or primary=="GUIDE_SCRIPT" and (_phrase(masked,"thuyết minh") or explicit_intro_script(query) or explicit_route_script(query))
    if script: action="GUIDE_SCRIPT"
    guide_mode = guide_mode_request(masked) if script else None
    analysis_key=explanation_request(masked) if action=="LOOKUP" and len(subjects)==1 and not excluded else None
    # Narrow paraphrase resolution: only for the same recognized entity and
    # an already annotated, verified explanation. Preserve exact legacy keys,
    # operational routing, exclusions and all temporal constraints.
    if (not analysis_key and action=="LOOKUP" and len(subjects)==1
            and not excluded and not exclusion and not year and not time_unresolved):
        from cognitive_evidence_bridge import normalized, reviewed_explanation_key, explanation_alias_candidates
        clean=" ".join(w for w in normalized(masked).split() if w!="zzsubjectboundaryzz")
        if explanation_alias_candidates(clean):
            eid=subjects[0]["entity_id"]
            _,idx=index_view()
            records=_typed_subject_rows(idx, (eid,))
            keys={k for r in records for note in (r.get("explanation_annotations") or [])
                  if isinstance(note,dict) and isinstance(note.get("request_keys"),list)
                  for k in note["request_keys"] if isinstance(k,str)}
            candidate=reviewed_explanation_key(clean,keys)
            if candidate:
                facts,conflicts=collect_explanation(records,eid,candidate)
                if facts or conflicts:
                    analysis_key=candidate
            # Explicit requests to explain significance/process should not
            # silently become a generic topic summary when evidence is absent.
            # Natural question aliases only route on reviewed exact matches.
            if not analysis_key and clean.startswith(("giai thich y nghia ", "giai thich gia tri ", "giai thich qua trinh ")):
                aliases=explanation_alias_candidates(clean)
                if len(aliases)==1:
                    analysis_key=aliases[0]
    if analysis_key:
        return {"version":VERSION,"action":"EXPLAIN","topics":[],"excluded_topics":[],
                "duration_minutes":None,"scope_mode":"SINGLE_EXPLANATION","jobs":[],
                "explain_subject":subjects[0],"analysis_key":analysis_key,"year":year,
                "time_unresolved":time_unresolved}
    from knowledge_synthesis import requested_relation_kind
    pair_kind = requested_relation_kind(masked) if len(subjects) == 2 and primary == "RELATIONSHIPS" else None
    if action=="LOOKUP" and len(subjects)==2 and not excluded and (pair_kind or not facets and any(
            _phrase(masked,k) for k in ("mối quan hệ","mối liên hệ","liên quan gì","liên hệ gì"))):

        return {"version":VERSION,"action":"RELATION","topics":[],"excluded_topics":[],
                "duration_minutes":None,"scope_mode":"PAIR","jobs":[],
                "pair_subjects":subjects,"year":year,"relation_kind":pair_kind,
                "multiple_years":time_unresolved}
    if nongeo and action!="COMPARE":
        # A named person/food/belief may be discussed in a place; the place is
        # not a substitute for the subject itself.
        subjects=nongeo
    # General history of a named dynasty belongs to its own chronological
    # facet, not a geographic history record. Keep explicit narrower requests
    # and mixed geographic comparisons separate.
    if subjects and all(e.get("entity_type")=="DYNASTY" for e in subjects) and facets==["topic:09"] and "topic:11" not in excluded:
        facets=["topic:11"]
    # Short follow-ups acquire a specialist facet only after the exact
    # subject has been resolved as food. They must not trigger a geographic
    # overview or borrow generic culinary claims. Keep exclusion requests
    # on the existing conservative path and distinguish name etymology.
    if food_scope and nongeo and all(e.get("entity_type") == "FOOD" for e in subjects) and (not exclusion or excluded):
        facets=[f for f in food_facets(masked, facets) if f not in excluded]
    if nongeo and not facets:
        for e in nongeo:
            default=TYPE_DEFAULT.get(e["entity_type"])
            if default and default not in facets: facets.append(default)
    # Long broad introductions request additional stable subject facets, not
    # unrequested metrics or invented details. Explicit topics/exclusions,
    # named years and multi-subject routes retain their original scope.
    long_broad = False
    if script and len(subjects)==1 and subjects[0].get("is_geographic") and not exclusion and not year and not time_unresolved and set(facets)<={"overview"}:
        from guide_longform import BROAD_FACETS, available_broad_facets, longform_enabled
        delivery_candidate=guide_delivery_profile(query)
        seconds_candidate=delivery_candidate.get("duration_seconds") or (delivery_candidate.get("duration_minutes") or 0)*60
        long_broad=(1800<=seconds_candidate<=3600 and guide_output_format(query)=="SPOKEN"
                    and guide_mode!="ON_ROUTE" and not any(_phrase(masked,phrase) for phrase in ("bao nhiêu","số liệu","chính xác","năm nào","ngày nào","ai là","ai đã","nguồn gốc","thành lập năm")))
        if long_broad:
            facets=[f for f in BROAD_FACETS if f in BY_ID]
            delivery_style = ("VIVID" if delivery_candidate.get("style_state") == "NOT_SPECIFIED"
                              else delivery_candidate.get("guide_style", "STORY"))
            foreign = any(code != "vi" for code in delivery_candidate.get("output_languages", []))
            if longform_enabled(seconds_candidate, guide_mode, "SPOKEN", delivery_style, 1, foreign):
                _, reviewed_index = index_view()
                facets.extend(f for f in available_broad_facets(subjects[0]["entity_id"], reviewed_index)
                              if f in BY_ID and f not in facets)
    if (script and guide_mode in {"ON_COACH","ON_SITE"} and subjects
            and all(e.get("is_geographic") for e in subjects) and not exclusion
            and not year and not time_unresolved and set(facets) <= {"overview"}
            and not any(_phrase(masked, p) for p in ("bao nhiêu","số liệu","chính xác","năm nào","ngày nào","ai là","ai đã","nguồn gốc","thành lập năm"))):
        facets=[f for f in guide_default_facets(guide_mode) if f in BY_ID]
    if script and not facets:
        facets=["overview","topic:09","topic:18"]
    if action=="COMPARE" and not facets:
        facets=["overview"]
    # Typed evidence is preferred even for one-domain requests. This is the
    # bridge from a published source-reviewed claim to the actual answer path.
    subject_ids={e["entity_id"] for e in subjects}
    typed_subjects=index_view()[0] & subject_ids
    overview_admitted = len(subjects) == 1 and _explicit_overview(masked)
    if facets == ["overview"] and action == "LOOKUP" and not overview_admitted:
        facets = []
    if not facets and typed_subjects and primary != "FOOD" and overview_admitted:
        facets=["overview"]
    exact=any(_phrase(masked,p) for p in ("bao nhiêu","số liệu","chính xác","năm nào","ngày nào","ai là","ai đã","nguồn gốc","thành lập năm"))
    # Specific origin and numerical subtopics need their own evidence.
    if ("topic:26" in facets and _phrase(masked,"nguồn gốc")
            and "topic:26/origin" not in facets and "topic:26/origin" not in excluded):
        facets.append("topic:26/origin")
    delivery=guide_delivery_profile(query) if script else {}
    if long_broad and delivery.get("style_state")=="NOT_SPECIFIED":
        delivery.update(style_state="DEFAULT",guide_style="VIVID")
    # Leave ordinary one-domain legacy responses unchanged in this first
    # cognition rollout, except quantitative/precise requests and typed entities.
    # A full province name may trigger the legacy administrative intent even
    # when the requested facet is literature, economics, heritage, etc.
    # Route that explicit facet to exact evidence; do not label an unrelated
    # registry summary as a verified answer. Preserve pure admin/geography
    # requests and existing operational specialists.
    province_topic_mismatch = (primary in {"ADMIN","GEOGRAPHY","RELIGION"}
        and len(subjects)==1 and subjects[0].get("entity_type")=="PROVINCE"
        and any(f not in {"topic:01","topic:14","overview"} for f in facets))
    # In shared-ledger mode, an explicit single-subject durable topic
    # must retain its exact missing scope even before the first claim exists.
    # Restrict this first gap path to unqualified, whole-topic requests:
    # dates, exclusions, causal questions and operational topics keep their
    # existing specialized scope rules.
    simple_topic_by_intent={"HISTORY":("lịch sử","topic:09"),
        "CULTURE":("văn hóa","topic:18"),"ARCHITECTURE":("kiến trúc","topic:27")}
    simple_topic=simple_topic_by_intent.get(primary)
    simple_request=" ".join(re.sub(r"\bzzsubjectboundaryzz(?: zzsubjectboundaryzz)*\b",
                                   " SUBJECT ",masked).split())
    shared_exact_gap=bool(shared_knowledge_authority() and action=="LOOKUP"
        and len(subjects)==1 and subjects[0].get("is_geographic")
        and subjects[0].get("recognition_status") in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}
        and simple_topic and facets==[simple_topic[1]]
        and not exclusion and not year and not time_unresolved
        and simple_request in {simple_topic[0]+" SUBJECT",
                               simple_topic[0]+" của SUBJECT",
                               "SUBJECT "+simple_topic[0]})
    # Keep a missing locality/topic pair visible even when the ledger
    # has only dish origins or a same-name provincial culture record.
    local_subject_request = (
        ((primary == "FOOD" and facets == ["topic:26"] and not food_requirements
          and not serving and not food_exclusions and _phrase(masked, "đặc sản")
          and not local_topic_waived(query, food=True))
         or (primary == "CULTURE" and facets == ["topic:18"] and _general_local_culture(masked)))
        and not exclusion and not year and not time_unresolved
        and not explicit_causal_request(query, primary) and not explicit_focus_gap(query, primary))
    # A qualified architecture question must retain its evidence scope even
    # before the first typed record. Do not fall back to an unqualified
    # catalog overview just because the ledger currently has no subject.
    # The existing focus gap remains authoritative; admission is not proof.
    local_architecture_detail = (
        primary == "ARCHITECTURE" and facets == ["topic:27"]
        and not exclusion and not year and not time_unresolved
        and bool(explicit_focus_gap(query, primary)))
    # Keep the exact underlying topic for a qualified single-subject
    # question. A topical record cannot by itself establish causation.
    # The whole-topic admission flag remains separate.
    shared_qualified_gap=bool(shared_knowledge_authority() and action=="LOOKUP"
        and len(subjects)==1 and subjects[0].get("is_geographic")
        and subjects[0].get("recognition_status") in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}
        and (not exclusion or local_food_detail) and bool(facets)
        and ((simple_topic and facets==[simple_topic[1]]
              and (year or time_unresolved or explicit_causal_request(query,primary)))
             or local_food_detail or local_subject_request or local_architecture_detail))
    # Only a complete, single-subject disjunctive question is an evidence
    # choice. Extra clauses, "and", dates and comparisons keep their
    # independent required scopes.
    history_choice = bool(action == "LOOKUP" and len(subjects) == 1
        and set(facets) == {"topic:12", "topic:15"} and not excluded
        and not year and not time_unresolved
        and re.fullmatch(
            r"(?:(?:nhung|cac) )?(?:nhan vat (?:hoac|hay) su kien lich su|"
            r"su kien lich su (?:hoac|hay) nhan vat)(?: nao)? "
            r"(?:gan voi|lien quan den|o|tai|cua) zzsubjectboundaryzz"
            r"(?: zzsubjectboundaryzz)*(?: la gi)?", normalize(masked, fold=True)))
    # The approved HISTORY review contract accepts historical-event facts.
    # For the explicit "person OR historical event" form, choose that
    # admitted alternative instead of requiring a second PEOPLE-domain
    # answer. If the event is missing, keep the request open. A conjunction
    # or a more detailed request still carries both independent scopes.
    if history_choice:
        facets = ["topic:12"]
    if not (history_choice or shared_exact_gap or shared_qualified_gap or province_topic_mismatch or len(facets)>1 or (len(subjects)>1 and bool(facets)) or script or action=="COMPARE" or nongeo or exact or local_food_detail or excluded or typed_subjects or year or time_unresolved or any(f.startswith(NUMERIC_PREFIX) or f in _DEEP_IDS for f in facets)):
        return None
    if not facets: return None
    # Distinguish separate requests ("lịch sử Huế và ẩm thực Hội An")
    # from shared requests ("lịch sử và ẩm thực Huế và Hội An").
    # Use original clauses only if every clause has an explicit subject and facet.
    from knowledge_recognition import recognize
    # Accent fallback is permitted only for genuinely unaccented request
    # words (entity names have already been masked). Normalize the original
    # spelling to NFC and retain real punctuation/word boundaries: otherwise
    # a plain or decomposed "và" turns separate subject-facet jobs into a
    # shared Cartesian product. Accented non-conjunctions are never folded.
    conjunction = r"(?:và|va)" if normalize(masked) == normalize(masked, fold=True) else "và"
    clauses=re.split(r"(?i)\s+"+conjunction+r"\s+|[;\n]+",unicodedata.normalize("NFC",str(query)))
    scoped=[]
    if len(clauses)>1 and not excluded and not nongeo and action!="COMPARE" and not local_food_detail:
        pending=[]
        for clause in clauses:
            cr=recognize(clause)
            cf=_facets(_without_names(clause,cr))
            ce=[e for e in cr["entities"] if e["entity_id"] in {s["entity_id"] for s in subjects}]
            if cr["ambiguities"] or cr["unresolved_specific"]:
                scoped=[];break
            if not ce and cf:
                pending.extend(cf);continue
            if not ce or not cf:
                # Subject-only conjunction can mean shared scope.
                scoped=[];break
            scoped.extend((e,f) for e in ce for f in dict.fromkeys(pending+cf))
            pending=[]
        if pending: scoped=[]
    # For a single resolved subject, splitting a list must not erase a
    # whole-request facet whose contextual keywords span clauses. There is no
    # cross-subject assignment ambiguity. Multiple subjects retain the
    # independently resolved clause pairs, never a Cartesian product.
    if scoped and len(subjects) == 1:
        scoped.extend((subjects[0], f) for f in facets)
    pairs=scoped or [(e,f) for e in subjects for f in facets]
    specific=any(x.startswith(NUMERIC_PREFIX) or x.endswith("/origin") for x in facets)
    seen=set();jobs=[]
    for e,f in pairs:
        if (e["entity_id"],f) in seen: continue
        seen.add((e["entity_id"],f))
        # Do not suppress independent broad facets merely because another
        # requested facet needs a precise count or origin.
        strict=((exact and not specific) or f in EXACT_FIELDS or f.startswith(NUMERIC_PREFIX)
                or f in _DEEP_IDS or (shared_qualified_gap and local_architecture_detail and f == "topic:27"))
        jobs.append({"entity":e,"facet":f,"label":BY_ID[f][1],"strict":strict})
    if (primary == "CULTURE" and local_subject_request and len(jobs) == 1
            and jobs[0]["facet"] == "topic:18" and not recognition.get("unresolved_geographic_mentions")):
        jobs[0]["local_culture_examples"] = True
    if (primary in {"FOOD", "GENERAL_QA"} and action == "LOOKUP" and len(jobs) == 1
            and jobs[0]["facet"] == "topic:26" and jobs[0]["entity"].get("is_geographic")
            and not (serving or food_requirements or food_exclusions or exclusion or year or time_unresolved)
            and len(recognition.get("mention_spans", ())) == 1 and not recognition.get("unresolved_geographic_mentions")):
        from local_evidence_examples import broad_cuisine
        if broad_cuisine(masked):
            jobs[0]["local_cuisine_examples"] = True
    if len(jobs) == 1 and facets == ["topic:09"] and not exclusion and not year and not time_unresolved:
        from historical_context_links import broad_history
        if broad_history(masked, primary):
            jobs[0]["broad_history"] = True
    if (script and len(subjects) == 1 and jobs and not exclusion and not excluded and not year and not time_unresolved
            and (long_broad or facets == ["topic:09"]) and not recognition.get("unresolved_geographic_mentions")):
        from guide_editorial_notes import long_topic
        if long_topic(masked):
            jobs[-1]["long_topic"] = True
            if len(jobs) == 1 and facets == ["topic:09"]:
                jobs[0]["broad_history"] = True
    if (primary == "FOOD" and action == "LOOKUP" and len(jobs) == 1
            and jobs[0]["facet"] == "topic:26" and jobs[0]["entity"].get("is_geographic")
            and set(food_requirements) == {"local_produce"} and not serving
            and not food_exclusions and not exclusion and not year and not time_unresolved
            and direct_food_pair_request(masked)):
        jobs[0]["local_food_question"] = query
    if (primary == "GUIDE_SCRIPT" and len(jobs) == 1
            and jobs[0]["facet"] == "topic:36/site_interpretation"
            and guide_faq_subject(query, recognition)):
        jobs[0]["guide_faq"] = True
        shared_qualified_gap = True
    guide_audience=delivery.get("guide_audience","GENERAL")
    guide_style=delivery.get("guide_style","STORY")
    return {"historical_choice_scope":history_choice,"shared_exact_gap_scope":shared_exact_gap,"shared_qualified_gap_scope":shared_qualified_gap,"causal_scope_gap":explicit_causal_request(query,primary) if action=="LOOKUP" else False,"response_focus_gap":explicit_focus_gap(query,primary) if action=="LOOKUP" and not excluded else None,"response_structure":build_response_structure(query,primary),"guide_format":guide_output_format(query) if script else None,"guide_audience":guide_audience if script else None,"guide_style":guide_style if script else None,"guide_mode":guide_mode,"version":VERSION,"action":action,"topics":list(dict.fromkeys(facets)),"excluded_topics":excluded,"duration_minutes":delivery.get("duration_minutes"),"guide_delivery_request":delivery if script else None,"jobs":jobs,"scope_mode":"CLAUSE" if scoped else "SHARED","year":year,"time_unresolved":time_unresolved,
            "food_requirements": food_requirements if any(f.split("/")[0] == "topic:26" for f in facets) else ()}

def _reviewed_local_food(row, question):
    '''A role describes one already reviewed question, item and revision only.'''
    note = row.get("food_annotation")
    if not question or not isinstance(note, dict):
        return None
    item, raw = note.get("item"), row.get("value")
    if (note.get("review_status") != "ANNOTATED_EXISTING_REVIEWED_CLAIM"
            or note.get("role") not in ("LOCAL_DISH", "LOCAL_PRODUCE")
            or row.get("topic_id") != "topic:26" or row.get("domain") != "FOOD"
            or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("question") != question or note.get("question") != question
            or type(row.get("revision")) is not int or row["revision"] < 1
            or type(note.get("revision")) is not int
            or any(note.get(k) != row.get(k) for k in ("revision", "entity_id", "knowledge_id"))
            or not isinstance(item, str) or not item.strip() or not isinstance(raw, str)
            or item.strip() not in raw or note.get("excerpt") != raw
            or len(raw) > 1200 or re.search(r"[?？]", raw)):
        return None
    # Only direct, affirmative statements about the named locality are in
    # scope. A condiment, ingredient or place of sale is not proof of origin.
    locality = row.get("entity")
    if not isinstance(locality, str) or not locality.strip():
        return None
    # An annotated item must be a name, not a clause that can negate,
    # qualify or question the attribution after the name.
    if (not re.fullmatch(r"[^\W_]+(?: [^\W_]+){0,9}", item)
            or re.search(r"\b(?:không|chẳng|chưa|chả phải|đâu|có thể|dường như|có lẽ|"
                         r"là|phải|hình như|từng|được|nghe|đồn|cho rằng|hay|hoặc|"
                         r"có phải|chỉ|nếu|chắc|biết|khi|vẫn|khó|sẽ|muốn|bị)\b", item, re.I)):
        return None
    predicate = (r"món ăn đặc sản (?:tại|ở|của)"
                 if note["role"] == "LOCAL_DISH" else
                 r"(?:sản vật|nông sản)(?: được sản xuất| được trồng)? (?:ở|tại|của)")
    if not re.fullmatch(re.escape(item.strip()) + r" là (?:một )?" + predicate
                        + " " + re.escape(locality.strip()) + r"[.]?", raw.strip(), re.I):
        return None
    return note


def _selected_food_roles(rows, facts, question, answer):
    '''Do not infer roles from generic text, source counts or storage keys.'''
    if not question or len(facts) < 2:
        return {}
    by_id = defaultdict(list)
    for row in rows:
        if isinstance(row.get("knowledge_id"), str):
            by_id[row["knowledge_id"]].append(row)
    roles, items, slots = defaultdict(list), set(), set()
    for fact in facts:
        slot = fact["slot"]
        if (slot == "__legacy__" or slot in slots or not fact["claim_ids"]
                or fact["value"] not in answer):
            return {}
        slots.add(slot)
        annotations = set()
        for kid in fact["claim_ids"]:
            if len(by_id[kid]) != 1:
                return {}
            row = by_id[kid][0]
            note = _reviewed_local_food(row, question)
            if (not note or row["value"] != fact["value"]
                    or {"knowledge_id": kid, "revision": row["revision"]} not in fact["claim_revisions"]):
                return {}
            annotations.add((note["role"], normalize(note["item"], fold=True)))
        if len(annotations) != 1:
            return {}
        role, item = annotations.pop()
        if not item or item in items:
            return {}
        items.add(item)
        roles[role].extend(fact["claim_ids"])
    return dict(roles) if len(roles) == 2 else {}


def _typed_value(row, job, year):
    """A single disputed source must not reconstruct a valid evidence line."""
    if job["facet"] in DATED_EVENT_FACETS and disputed_event_year(row):
        return ""
    return _facet_value(row, job, year)


def _facet_value(row, job, year, *, for_guide=False):
    # Keep the disputed row for collect_facet to withhold its entire slot.
    # Removing only that row could incorrectly certify another source.
    if row.get("entity_id")!=job["entity"]["entity_id"] or row.get("topic_id")!=job["facet"]: return ""
    if not has_public_evidence(row): return ""
    # Some reviewed answers attest a whole question, not the general facet.
    # In particular a dish description cannot certify a comparison or allergy.
    if row.get("answer_scope") == "REVIEWED_QUESTION_ONLY":
        return ""
    # The tourism database's item 16 covers Ngũ Hành Sơn alone. A city
    # tag on that site record cannot establish a Đà Nẵng overview. Use
    # document identity only to withhold, never to transfer citation rights.
    if (job["facet"] == "overview" and row["entity_id"] in {"dst:da-nang", "adm:48"}
            and any(_document_key(url) == ("csdl.vietnamtourism.gov.vn", "/dest/", "item=16")
                    for url in row["sources"])):
        return ""
    # A relation-specific assertion needs an explicit pair request. Ordinary
    # facet jobs have no second identity, even if their primary entity matches.
    if row.get("related_entity_id"): return ""
    field_projection = None
    if job.get("adaptive_rank"):
        from adaptive_cognition import rank_projection
        field_projection = rank_projection(row, job)
        if not field_projection:
            return ""
    if job.get("site_detail"):
        from site_event_detail import supports_site_detail, site_field_projection, site_partial_craft_projection
        if job["site_detail"]["kind"] in {"FIELD_BUNDLE", "RANKED_LOCAL_FIELD"}:
            field_projection = site_field_projection(row, job)
            if not field_projection:
                return ""
        elif not supports_site_detail(row, job):
            field_projection = site_partial_craft_projection(row, job)
            if not field_projection:
                return ""
    if job["facet"] == "topic:27":
        # A location ID does not resolve a conflicting printed subject or domain.
        # An annotated excerpt needs both. Legacy background may omit a label.
        annotated = "architecture_annotations" in row
        if ((annotated or "entity" in row) and row.get("entity") != job["entity"].get("name")
                or ((annotated or "domain" in row) and row.get("domain") != "ARCHITECTURE"
                    and not job.get("site_detail"))):
            return ""
    if (job["facet"] == "topic:26" and "food_annotation" in row
            and (row.get("entity") != job["entity"].get("name")
                 or not _reviewed_local_food(row, job.get("local_food_question")))):
        return ""
    if job.get("guide_faq"):
        raw = row.get("value")
        if not isinstance(raw, str) or row.get("entity") != job["entity"].get("name"):
            return ""
        if not _reviewed_guide_examples(row) and (
                _time_or_price_detail(raw) or "%" in raw
                or (_FREQUENCY.search(normalize(raw, fold=True)) and not _attributed_faq(row))):
            return ""
    if job.get("visit_preference") and (
            row.get("domain") != "TOURISM" or row.get("entity") != job["entity"].get("name")
            or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"):
        return ""
    if job.get("history_field") and not historical_assertion(row, job):
        return ""
    if job.get("local_detail"):
        from local_detail_scope import supports_detail
        if not supports_detail(row, job):
            return ""
    elif job["facet"] in ("topic:20", "topic:26") and row.get("question"):
        from local_detail_scope import stored_name_supported
        if not stored_name_supported(row):
            return ""
    if question := job.get("reviewed_detail_question"):
        reviewed = normalize(row.get("question"))
        question_key = normalize(question, fold=True)
        same_request = reviewed == question or (question_key == question and normalize(reviewed, fold=True) == question_key)
        if (not same_request or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or not isinstance(row.get("value"), str) or re.search(r"[?？]", row["value"])):
            return ""
        roles = job["required_roles"]
        if roles and not any(re.search(pattern, normalize(row["value"], fold=True)) for _, pattern in roles):
            return ""
    if year:
        parent=job["facet"].split("/",1)[0]
        if parent in HISTORICAL_EVENT_TOPICS:
            event_year=row.get("event_year")
            if type(event_year) is not int or str(event_year)!=year: return ""
        else:
            as_of=str(row.get("as_of") or "")
            if not re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?",as_of) or as_of[:4]!=year: return ""
    value=field_projection if field_projection is not None else row.get("value")
    if job["facet"].startswith(NUMERIC_PREFIX):
        as_of=str(row.get("as_of") or "")
        scope=str(row.get("scope") or "").strip()
        if not re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?",as_of) or not scope: return ""
        # Counts must be numbers, not prose that happens to mention a number.
        if job["facet"] in {"topic:31/population_total","topic:31/ethnic_count"}:
            if isinstance(value,bool) or not isinstance(value,int) or value<0: return ""
            if job["facet"]=="topic:31/population_total":
                if value>=1_000_000:
                    tenth=(value+50_000)//100_000
                    display=str(tenth//10)+(","+str(tenth%10) if tenth%10 else "")+" triệu"
                elif value>=100_000:
                    display=str((value+5_000)//10_000*10)+" nghìn"
                elif value>=10_000:
                    display=str((value+500)//1_000)+" nghìn"
                elif value>=1_000:
                    display=str((value+50)//100*100).replace(" ","")+""
                    display=f"{int(display):,}".replace(",",".")
                else:
                    display=str(value)
                return f"Khoảng {display} người (mốc {as_of}; phạm vi: {scope})."
            return f"{value:,}".replace(",",".")+f" dân tộc (mốc {as_of}; phạm vi: {scope})."
        # Ethnic composition is a reviewed descriptive record, not a count.
        # Retain the survey period and geographic scope; do not infer or
        # calculate percentages from prose or reuse a different geography.
        if job["facet"] == "topic:31/ethnic_composition":
            if isinstance(value, str) and value.strip():
                return f"{value.strip()} (mốc {as_of}; phạm vi: {scope})."
            return ""
        return ""  # no unsupported numeric schema conversion
    if not isinstance(value,str) or not value.strip():
        return ""
    qualifiers = []
    for field,label in (("as_of","mốc"),("scope","phạm vi"),("valid_from","hiệu lực từ"),("unit","đơn vị")):
        if row.get(field) is not None:
            part = row[field]
            if not isinstance(part,str) or not part.strip():
                return ""
            qualifiers.append(f"{label}: {part.strip()}")
    value = value.strip()
    # Guide clauses are parsed from canonical prose before adding chronology.
    if not for_guide and job["facet"] in DATED_EVENT_FACETS:
        value = dated_event_text(value, row.get("event_year"))
    return value + (" (" + "; ".join(qualifiers) + ")." if qualifiers else "")

GUIDE_RUBRIC={"accuracy":25,"depth":15,"storytelling":15,"language":15,"logic":10,"audience":10,"duration":5,"highlights":5}
# Linguistic estimates count whitespace-separated Vietnamese units, not
# measured speaking time. Human reviewers must assess spoken delivery.
GUIDE_UNITS_PER_MINUTE=GUIDE_ESTIMATED_UNITS_PER_MINUTE
GUIDE_TOPIC_ORDER=("overview","topic:10","topic:01","topic:02","topic:09","topic:11","topic:12","topic:16","topic:27","topic:18","topic:20","topic:19","topic:23","topic:24","topic:25","topic:26")
GUIDE_TRANSITIONS={
    "topic:09":"Để hiểu thêm về chủ đề này, chúng ta cùng tìm về lịch sử.",
    "topic:27":"Tiếp theo, xin mời quý khách chú ý đến phương diện kiến trúc.",
    "topic:18":"Bên cạnh những điều vừa tìm hiểu, còn có góc nhìn văn hóa.",
    "topic:20":"Một phương diện khác đáng tìm hiểu là tín ngưỡng.",
    "topic:26":"Bây giờ chúng ta chuyển sang câu chuyện ẩm thực.",
}
def _guide_fact(fact):
    return (fact.get("source")=="HDVIA Verified Knowledge Warehouse" and bool(fact.get("source_urls"))
            and isinstance(fact.get("claim_ids"),list) and bool(fact["claim_ids"])
            and all(isinstance(cid,str) and cid for cid in fact["claim_ids"])
            and isinstance(fact.get("value"),str) and bool(fact["value"].strip()))

def build_guide_narrative(plan, sections):
    """Bounded evidence synthesis with a separate review projection.

    Apply explicit time and purpose structures when they can be safely
    reconstructed. Unparsed facts remain source material; never infer a
    causal link, anecdote, route or site observation.
    """
    from hashlib import sha256
    mode=plan.get("guide_mode") or "GENERAL"
    output_format="ARTICLE" if plan.get("guide_format")=="ARTICLE" else "SPOKEN"
    topic_order=guide_topic_order(mode, GUIDE_TOPIC_ORDER)
    audience=plan.get("guide_audience") or "GENERAL"
    style=plan.get("guide_style") or "STORY"
    grouped=defaultdict(list)
    generated = defaultdict(list)
    unparsed = []
    source_references = []
    requested={(s["entity_id"],s["facet"]) for s in sections}
    covered=set()
    for section in sections:
        for fact in section["facts"]:
            if _guide_fact(fact):
                subject = section["entity_id"], section["subject"]
                facet = section["facet"]
                compiled = render_guide_clause(fact["value"], facet, fact.get("event_year"))
                if not compiled and style=="VIVID":
                    compiled=render_vivid_clause(fact["value"],facet,fact.get("event_year"),
                                                  output_format=output_format,audience=audience,
                                                  reviewed_aspects=fact.get("reviewed_aspects") or [])
                entry = (facet, section["label"], fact, compiled)
                grouped[subject].append(entry)
                covered.add((section["entity_id"],section["facet"]))
                if compiled:
                    generated[subject].append(entry)
                else:
                    reference = {"entity_id": subject[0], "facet": facet, "claim_ids": fact["claim_ids"],
                                 "source_urls": fact["source_urls"], "event_year": fact.get("event_year"),
                                 "value_sha256": sha256(" ".join(fact["value"].split()).encode("utf-8")).hexdigest()}
                    unparsed.append(reference)
                    source_references.append((reference, subject[1], section["label"], fact["value"]))
    # In explicitly vivid drafts, preserve the breadth of reviewed facts.
    # Unparsed claims remain verbatim, not newly synthesized or verified prose.
    # The ordinary verified-clause route remains unchanged.
    mixed_requested = style=="VIVID" and bool(generated and unparsed)
    if generated and not mixed_requested:
        grouped = generated
    synthesis_state = ("MIXED_EVIDENCE_DRAFT" if mixed_requested else
                       "CONTROLLED_NARRATIVE" if generated else "SOURCE_EXCERPT" if grouped else "NO_EVIDENCE")
    report={"version":"3.0-guide-3","structure_version":GUIDE_STRUCTURE_VERSION,"format":output_format,"audience":audience,"style":style,"mode":mode,
            "requested_facets":len(requested),"supported_facets":len(covered),
            "synthesis_policy":"VERIFIED_CLAUSE_RECONSTRUCTION_V1", "synthesis_state":synthesis_state,
            "synthesized_claim_count":0, "source_excerpt_claims":unparsed, "source_reference_trace":[],
            "rubric_max":dict(GUIDE_RUBRIC),"human_scores":None,"accepted":False,
            "review_required":True,"route_verified":False,"spoken_units":0,
            "estimated_minutes":0,"duration_fit":None,"fact_count":0,
            "omitted_for_duration":0,"spoken_facets":0,"coverage_ratio":0.0,
            "rendered_claims":[],"omitted_claims":[],"trace_policy":"RENDER_EVIDENCE_AND_PARAGRAPH_V1",
            "theme_policy":"SELECTED_TOPIC_SEQUENCE_V1","theme_sequence":[],"theme_opening_included":False,
            "interpretive_policy":"REVIEWED_ASPECT_DETAIL_FIRST_V1","rendered_interpretive_fact_count":0,
            "interpretive_cue_policy":"REVIEWED_ROLE_CUE_V1","interpretive_cue_count":0,
            "chronology_link_policy":"SELECTED_CHRONOLOGY_V1","chronology_link_count":0,
            "content_label_policy":"FOLKLORE_PER_PARAGRAPH_V1",
            "body_editorial_policy":"GUIDE_BODY_EDITORIAL_V1"}
    # Keep missing evidence separate from evidence omitted during composition.
    # Neither state is a new verified fact or authorization to research.
    def update_facet_gaps(rendered):
        report["facet_gap_policy"]="GUIDE_FACET_GAPS_V1"
        report["facet_gaps"]=[
            {"entity_id":eid,"facet":facet,
             "reason":"SUPPORTED_NOT_RENDERED" if (eid,facet) in covered else "MISSING_VERIFIED_FACT"}
            for eid,facet in sorted(requested-rendered)]
        report["unrendered_facets"]=len(report["facet_gaps"])
    update_facet_gaps(set())
    delivery=plan.get("guide_delivery_request") or {}
    report["delivery_request"]=delivery
    seconds = delivery.get("duration_seconds")
    minutes = plan.get("duration_minutes")
    budget = None
    if type(seconds) is int and seconds > 0:
        budget = seconds * GUIDE_UNITS_PER_MINUTE // 60
    elif type(minutes) is int and minutes > 0:
        budget = minutes * GUIDE_UNITS_PER_MINUTE
    target_seconds = seconds if type(seconds) is int and seconds > 0 else minutes*60 if type(minutes) is int and minutes > 0 else None
    if output_format == "SPOKEN" and target_seconds:
        report["duration_target"] = guide_duration_target(target_seconds,0)
        report["duration_fit"] = False
    short_spoken = output_format == "SPOKEN" and type(seconds) is int and 0 < seconds <= 60
    foreign=any(code!="vi" for code in delivery.get("output_languages",[]))
    from guide_longform import longform_enabled, topic_rank as longform_rank, chapter_profile
    longform=longform_enabled(target_seconds,mode,output_format,style,
                              len({section["entity_id"] for section in sections}),foreign)

    report["output_language_state"]="HOLD_TRANSLATION_REVIEW" if foreign else "LOCAL_DRAFT_ONLY"
    # A foreign-language request must not open with a Vietnamese script
    # presented as deliverable. Keep the hold visible before any draft
    # paragraph; do not fabricate a translation or change the evidence trace.
    language_notice=""
    if foreign:
        if delivery.get("output_languages")==["en"]:
            language_notice="English translation unavailable — "
        else:
            language_notice="Chưa có bản dịch ngoại ngữ được kiểm chứng — "
    if not grouped:
        # The requested mode, audience and language remain visible even
        # when there is no verified fact. No generic tour script or invented
        # history may fill the gap.
        label={"ON_COACH":"trên xe","ON_SITE":"tại điểm","ON_ROUTE":"theo tuyến","GENERAL":"theo chủ đề"}.get(mode,"theo chủ đề")
        audience_label={"STUDENTS":"học sinh, sinh viên","FAMILY":"gia đình",
                        "SENIOR":"khách lớn tuổi","INTERNATIONAL":"khách quốc tế",
                        "SPECIALIST":"khách chuyên đề"}.get(audience)
        request="Yêu cầu bài thuyết minh "+label
        if audience_label:
            request+=" dành cho "+audience_label
        if seconds:
            request+=f" trong {seconds} giây"
        elif minutes:
            request+=f" trong {minutes} phút"
        lines=[language_notice+request+".","Chưa đủ dữ kiện đã kiểm chứng để viết lời thuyết minh chuyên sâu."]
        if delivery.get("duration_state") == "REVIEW_REQUIRED":
            lines.append("Cần xác nhận một thời lượng cụ thể cho lời thuyết minh.")
        if delivery.get("audience_state")=="REVIEW_REQUIRED":
            lines.append("Cần xác nhận nhóm khách chính hoặc tách lời dẫn theo từng nhóm.")
        if delivery.get("style_state")=="REVIEW_REQUIRED":
            lines.append("Cần xác nhận phong cách kể chuyện chính.")
        if foreign:
            lines.append("Hiện chưa có bản dịch được kiểm chứng theo ngôn ngữ yêu cầu.")
        return lines,report
    title={"ON_COACH":"Lời thuyết minh trên xe","ON_SITE":"Lời thuyết minh tại điểm","ON_ROUTE":"Lời thuyết minh theo tuyến","GENERAL":"Lời thuyết minh"}.get(mode,"Lời thuyết minh")
    opener={"ON_COACH":"Kính thưa quý khách, trong hành trình này, chúng ta hãy cùng tìm hiểu những câu chuyện về các địa danh được nhắc đến.",
            "ON_SITE":"Kính thưa quý khách, trước khi khám phá, chúng ta hãy cùng tìm hiểu những nét đáng chú ý về địa điểm này.",
            "ON_ROUTE":"Kính thưa quý khách, chúng ta cùng tìm hiểu về các địa danh được nêu trong hành trình.",
            "GENERAL":"Kính thưa quý khách, xin mời quý khách cùng khám phá chủ đề hôm nay."}.get(mode,"Kính thưa quý khách, xin mời quý khách cùng tìm hiểu.")
    if audience=="STUDENTS":
        opener="Các em thân mến, hôm nay chúng ta cùng khám phá chủ đề này. Hãy thử ghi nhớ một điều khiến các em tò mò nhất."
    elif audience=="FAMILY":
        opener="Xin chào cả gia đình, chúng ta hãy cùng tìm hiểu và chia sẻ những điều thú vị trong câu chuyện hôm nay."
    elif audience=="INTERNATIONAL":
        opener="Kính thưa quý khách, chúng ta sẽ tìm hiểu chủ đề hôm nay từ những nét cơ bản trước khi đi vào các chi tiết của văn hóa Việt Nam."
    elif audience=="SENIOR":
        opener="Kính thưa quý khách, chúng ta sẽ lần lượt tìm hiểu từng nét chính của chủ đề hôm nay, theo một trình tự dễ theo dõi."
    elif audience=="SPECIALIST" or style=="ACADEMIC":
        opener="Kính thưa quý khách, chúng ta sẽ lần lượt xem xét các dữ kiện theo từng chủ đề và bối cảnh."
    elif style=="DISCOVERY":
        opener+=" Quý khách thử nghĩ xem điều gì làm nên nét riêng của chủ đề này?"
    address={"STUDENTS":"các em","FAMILY":"cả gia đình"}.get(audience,"quý khách")
    closing=f"Cảm ơn {address} đã lắng nghe."
    if style=="INSPIRATION":
        closing=f"Mong rằng những điều vừa chia sẻ sẽ gợi thêm sự trân trọng và mong muốn tìm hiểu. Cảm ơn {address}."
    if output_format=="ARTICLE":
        title="Bài viết thuyết minh"
        names=", ".join(dict.fromkeys(name for _,name in grouped))
        opener=f"{names}."
        closing=""
    # Name the resolved subject in the spoken opening; avoid promising
    # unselected facets or asserting what the group can see on the route.
    if output_format=="SPOKEN" and len(grouped)==1:
        name=next(iter(grouped))[1]
        if audience=="STUDENTS":
            opener=f"Các em thân mến, hôm nay chúng ta cùng tìm hiểu về {name}. Hãy thử ghi nhớ một chi tiết khiến các em tò mò nhất."
        elif audience=="FAMILY":
            opener=f"Xin chào cả gia đình, chúng ta cùng khám phá câu chuyện về {name} nhé."
        elif audience=="SENIOR":
            opener=f"Kính thưa quý khách, chúng ta cùng tìm hiểu về {name} theo từng ý, thật dễ theo dõi."
        elif audience=="SPECIALIST" or style=="ACADEMIC":
            opener=f"Kính thưa quý khách, xin cùng xem xét các dữ kiện về {name} theo từng chủ đề."
        elif audience=="INTERNATIONAL":
            opener=f"Kính thưa quý khách, xin mời quý khách cùng tìm hiểu những nét cơ bản về {name}."
        elif mode=="ON_COACH":
            opener=f"Kính thưa quý khách, trong hành trình này chúng ta cùng tìm hiểu câu chuyện về {name}."
        else:
            opener=f"Kính thưa quý khách, xin mời quý khách cùng tìm hiểu về {name}."
        if style=="DISCOVERY" and audience!="STUDENTS":
            opener+=f" {address.capitalize()} thử chú ý đến một chi tiết đáng nhớ."
    if plan.get("historical_context") and output_format == "SPOKEN":
        focal_name = plan["jobs"][-1]["entity"]["name"]
        opener = f"Thưa {address}, hôm nay chúng ta cùng tìm hiểu lịch sử {focal_name}."
    if short_spoken:
        name = next(iter(grouped))[1] if len(grouped) == 1 else "các địa danh của hành trình"
        opener = f"Mời {address} nghe về {name}."
        closing = ""
    spoken = [opener]
    opening_and_closing_units = len(opener.split()) + len(closing.split())
    used = opening_and_closing_units
    # Keep a stable narrative order within each subject, with all facts
    # for a facet together. Allocate one fitting fact per subject/facet
    # before spending the remaining duration on extra detail.
    candidates=[]
    subject_lines={}
    facet_order={}
    for (eid,name),items in grouped.items():
        subject=(eid,name)
        if plan.get("historical_context") or (output_format == "ARTICLE" and len(grouped) == 1):
            subject_lines[subject] = ""
        elif output_format == "ARTICLE" or (short_spoken and len(grouped) > 1):
            subject_lines[subject] = f"{name}:"
        elif len(grouped) == 1:
            subject_lines[subject] = ""
        elif mode == "ON_ROUTE":
            subject_lines[subject] = f"Tiếp theo là câu chuyện về {name}."
        else:
            subject_lines[subject] = f"Xin mời {address} cùng tìm hiểu về {name}."
        for facet,label,fact,clause in items:
            facet_order.setdefault((subject,facet),len(facet_order))
        ordered=sorted(items,key=lambda x:((longform_rank(x[0],guide_topic_rank(x[0],topic_order)) if longform else (0,guide_topic_rank(x[0],topic_order))),
            facet_order[subject,x[0]],x[2].get("event_year") is None,x[2].get("event_year") or 0))
        if plan.get("historical_context"):
            # Follow the same setting, event, detail sequence as the lookup.
            # Do not infer an event year from text or change the claim identity.
            ordered = items
        elif style=="VIVID":
            ordered=order_explicit_centuries(ordered)
        for facet,label,fact,clause in ordered:
            value=" ".join(fact["value"].split())
            year=fact.get("event_year")
            content_class = guide_content_class(facet)
            trace={"entity_id":eid,"facet":facet,"event_year":year,
                   "content_class":content_class,
                   "claim_ids":list(dict.fromkeys(cid for cid in fact.get("claim_ids",[]) if isinstance(cid,str) and cid)),
                   "value_sha256":sha256(value.encode("utf-8")).hexdigest()}
            if fact.get("valid_from"):
                trace["valid_from"]=fact["valid_from"]
            roles=fact.get("reviewed_aspects")
            if isinstance(roles,list):
                roles=[role for role in ("CAUSE","PROCESS","SIGNIFICANCE") if role in roles]
                if roles:
                    trace["reviewed_aspects"]=roles
            sentence = clause[1] if clause else value if value.endswith((".", "!", "?", "…")) else value + "."
            generated_year_prefix=(not clause and content_class != "FOLKLORE" and year is not None
                                   and not re.match(r"^(?:năm\s+)?"+re.escape(str(year))+r"\b",value,re.I))
            if generated_year_prefix:
                sentence=f"Năm {year}: "+sentence
            transition=guide_transition(facet,label,mode,output_format,GUIDE_TRANSITIONS,
                                        audience=audience,style=style)
            if short_spoken or plan.get("historical_context"):
                transition = LEGEND_LABEL if content_class == "FOLKLORE" else ""
            elif mode == "ON_ROUTE" and output_format == "SPOKEN" and facet == "topic:09":
                # The stop heading already introduces this part of the route.
                transition = ""
            if output_format=="SPOKEN" and address!="quý khách":
                transition=transition.replace("quý khách",address).replace("Quý khách",address.capitalize())
            if clause:
                # The independently reconstructible clause occupies its own
                # paragraph. The selected-theme preview structures the draft.
                transition = ""
                trace["composition_operation"] = clause[0]
            candidates.append({"subject":subject,"facet":facet,"label":label,"key":(eid,value,year,content_class),
                               "trace":trace,"sentence":sentence,"transition":transition,
                               "generated_year_prefix":generated_year_prefix})
    selected=set()
    seen=set()
    active_subjects=set()
    active_facets=set()

    five_minute_spoken = output_format == "SPOKEN" and target_seconds == 300
    facet_reserve = {}
    reserved_spoken=five_minute_spoken or longform
    if reserved_spoken:
        for row in candidates:
            k=(row["subject"],row["facet"])
            facet_reserve[k]=max(facet_reserve.get(k,0),len(row["transition"].split()))

    def narration_cost(row, *, first_facet, first_subject):
        cost = len(row["sentence"].split())
        if first_facet:
            cost += (facet_reserve[(row["subject"],row["facet"])] if reserved_spoken
                     else len(row["transition"].split()))
        elif row["trace"]["content_class"] == "FOLKLORE":
            cost += len(LEGEND_LABEL.split())
        if first_subject:
            heading=subject_lines[row["subject"]]
            cost += max(len(heading.split()),len(f"Câu chuyện bắt đầu với {row['subject'][1]}.".split())) if reserved_spoken and heading and mode=="ON_ROUTE" else len(heading.split())
        return cost

    def admit(i):
        nonlocal used
        row=candidates[i]
        subject=row["subject"]
        facet=(subject,row["facet"])
        if i in selected or row["key"] in seen:
            return
        cost = narration_cost(row, first_facet=facet not in active_facets, first_subject=subject not in active_subjects)
        if budget is not None and used+cost>budget:
            return
        selected.add(i)
        seen.add(row["key"])
        active_subjects.add(subject)
        active_facets.add(facet)
        used+=cost
    coverage_anchor_policy = "NOT_APPLICABLE"
    if budget is not None:
        coverage_anchor_policy = "COMPACT_COMPLETE_FACT_FIRST"
        # Reserve a compact, complete evidence item for each requested facet
        # before spending the remaining time on details. This is a word-cost
        # heuristic, not a claim of historical importance or literary quality.
        # The later rendering loop still uses the original narrative order.
        by_facet={}
        for i,row in enumerate(candidates):
            by_facet.setdefault((row["subject"],row["facet"]),[]).append(i)
        for facet,indices in by_facet.items():
            for i in sorted(indices,key=lambda n:(len(candidates[n]["sentence"].split()),n)):
                if facet in active_facets:
                    break
                admit(i)
        # Preserve the compact coverage anchors. In an explicitly vivid draft,
        # allocate remaining time by reviewed explanatory role and lexical
        # novelty, within each facet. Other modes retain the existing policy.
        if style=="VIVID":
            from guide_editorial_selection import ranked_details, POLICY, MAX_CANDIDATES_PER_FACET
            from collections import deque
            remaining={facet:[i for i in indices if i not in selected]
                       for facet,indices in by_facet.items()}
            large={facet:deque(sorted(remaining.pop(facet),
                        key=lambda i:(not bool(candidates[i]["trace"].get("reviewed_aspects")),i)))
                   for facet,indices in by_facet.items() if len(indices)>MAX_CANDIDATES_PER_FACET}
            while any(remaining.values()) or any(large.values()):
                for facet in by_facet:
                    if facet in large:
                        if large[facet]:
                            admit(large[facet].popleft())
                        continue
                    indices=remaining[facet]
                    if indices:
                        index=ranked_details(indices,candidates,selected,audience=audience)[0]
                        indices.remove(index)
                        admit(index)
            detail_policy=POLICY
            report["editorial_rank_fallback_facets"]=len(large)
        else:
            from itertools import zip_longest
            remaining=[sorted((i for i in indices if i not in selected),
                              key=lambda i:(not bool(candidates[i]["trace"].get("reviewed_aspects")),i))
                       for indices in by_facet.values()]
            for batch in zip_longest(*remaining):
                for i in batch:
                    if i is not None:
                        admit(i)
            detail_policy="FACET_ROUND_ROBIN"
        if short_spoken and len(by_facet) == 1 and used < 0.8 * budget:
            # A compact claim can leave room too small for a second one. In
            # a short, single-facet script, prefer a complete excerpt that
            # fits on its own when the compact selection leaves a gap.
            fitting = []
            for i, row in enumerate(candidates):
                total = opening_and_closing_units + narration_cost(row, first_facet=True, first_subject=True)
                if 0.8 * budget <= total <= budget:
                    fitting.append((i, total))
            if fitting:
                index, used = max(fitting, key=lambda entry: entry[1])
                selected = {index}
                seen = {candidates[index]["key"]}
                coverage_anchor_policy = "SHORT_SINGLE_FACET_DURATION_FIT"
    else:
        for i in range(len(candidates)):
            admit(i)
    delivery_order=list(range(len(candidates)))
    if style=="VIVID":
        planned,ordering=plan_reviewed_causal_order(candidates,selected)
        from guide_editorial_selection import plan_coherent_order
        planned,coherence=plan_coherent_order(candidates,planned)
        report["coherence_ordering"]=coherence
        # Keep unselected indices in their original slots for the existing
        # duration-omission accounting. Selected indices alone are reordered.
        for slot,i in zip(sorted(selected),planned):
            delivery_order[slot]=i
        report["causal_ordering"]=ordering
    if (five_minute_spoken or longform) and style=="VIVID" and not foreign:
        from guide_story_arc import order_time_mentions, choose_arc, connect_arc_consequence
        before=delivery_order
        delivery_order=order_time_mentions(candidates,delivery_order,selected)
        report["time_mention_reordered_claims"]=sum(a!=b for a,b in zip(before,delivery_order))
        prospective=choose_arc(candidates,delivery_order,selected,audience) if five_minute_spoken else None
        if prospective and len(grouped)==1:
            delivery_order=connect_arc_consequence(candidates,delivery_order,selected,prospective[0])
    if reserved_spoken:
        # Admission is deliberately conservative; use the actual selected
        # order to recompute mandatory text before spending on optional cues.
        used=opening_and_closing_units
        prior_subject=prior_facet=None
        for i in delivery_order:
            if i not in selected:
                continue
            row=candidates[i]
            subject,facet=row["subject"],row["facet"]
            if subject!=prior_subject:
                heading=subject_lines[subject]
                if heading and mode=="ON_ROUTE" and prior_subject is None:
                    heading=f"Câu chuyện bắt đầu với {subject[1]}."
                used+=len(heading.split())
                prior_facet=None
            transition=row["transition"] if facet!=prior_facet else (LEGEND_LABEL if row["trace"]["content_class"]=="FOLKLORE" else "")
            used+=len(row["sentence"].split())+len(transition.split())
            prior_subject,prior_facet=subject,facet
        report["duration_budget_policy"]="CONSERVATIVE_FACET_RESERVATION_ACTUAL_ORDER_V1"
    report["duration_selection_policy"]="FACET_COVERAGE_FIRST" if budget is not None else "ALL_DISTINCT_FACTS"
    report["coverage_anchor_policy"] = coverage_anchor_policy
    report["detail_allocation_policy"]=detail_policy if budget is not None else "ALL_DISTINCT_FACTS"
    # The theme comes from the *selected* facts in delivery order.
    # Use exact subject/facet identities so identical labels from different
    # destinations cannot silently merge. The preview is optional and
    # must not consume space reserved for evidence.
    selected_sequence=[]
    theme_seen=set()
    for i,row in enumerate(candidates):
        if i not in selected:
            continue
        key=(row["subject"][0],row["facet"])
        if key not in theme_seen:
            theme_seen.add(key)
            selected_sequence.append({"entity_id":key[0],"facet":key[1],"label":row["label"]})
    report["theme_sequence"]=selected_sequence
    report["story_opening_applied"]=False
    report["story_lens_included"]=False
    report["focused_opening_applied"]=False
    report["redundant_lead_transition_omitted"]=False
    arc = None
    if five_minute_spoken and style=="VIVID" and not foreign and len(grouped)==1 and closing:
        from guide_story_arc import choose_arc, OPERATION as ARC_OPERATION
        arc = choose_arc(candidates,delivery_order,selected,audience)
        if arc:
            arc_index,(arc_opener,arc_payoff)=arc
            delta = (len(arc_opener.split())-len(spoken[0].split())
                     +len(arc_payoff.split())-len(candidates[arc_index]["sentence"].split()))
            if used+delta<=budget:
                spoken[0]=arc_opener
                used+=delta
            else:
                arc=None
    if arc is None and not short_spoken and len({row["entity_id"] for row in selected_sequence})==1:
        # Name and rhetorical theme come from a selected claim, not a guessed
        # attraction, route, or unsupported facet. Do not displace facts.
        selected_name=next(row["subject"][1] for i,row in enumerate(candidates) if i in selected)
        focused=guide_focused_opening(selected_name,selected_sequence,mode=mode,
                         audience=audience,style=style,output_format=output_format)
        natural=focused or guide_story_opening(selected_name,selected_sequence,mode=mode,
                         audience=audience,style=style,output_format=output_format)
        delta=len(natural.split())-len(spoken[0].split())
        if natural and len(grouped)==1 and (budget is None or used+delta<=budget):
            spoken[0]=natural
            used+=delta
            report["story_opening_applied"]=True
            report["focused_opening_applied"]=bool(focused)
            report["theme_opening_included"]=True
        else:
            preview=guide_theme_opening([row["label"] for row in selected_sequence],
                                        audience=audience,output_format=output_format)
            if preview and (budget is None or used+len(preview.split())<=budget):
                spoken[0]+=" "+preview
                used+=len(preview.split())
                report["theme_opening_included"]=True
        lens=guide_story_lens(selected_sequence[0]["facet"],audience=audience,style=style,output_format=output_format)
        if lens and not report["focused_opening_applied"] and (budget is None or used+len(lens.split())<=budget):
            spoken[0]+=" "+lens
            used+=len(lens.split())
            report["story_lens_included"]=True
    spoken_facets=set()
    report["context_bridge_count"]=0
    report["vivid_compiled_bridge_count"]=0
    report["reflection_prompt_included"]=False
    last_subject=last_facet=None
    last_label=None
    last_year=None
    last_rendered_row=None
    historical_name_rows=[]
    used_cues=set()
    for i in delivery_order:
        row=candidates[i]
        if i not in selected:
            if budget is not None and row["key"] not in seen:
                report["omitted_for_duration"]+=1
                report["omitted_claims"].append(row["trace"])
            continue
        subject=row["subject"]
        facet=row["facet"]
        if subject!=last_subject:
            heading = subject_lines[subject]
            if heading and mode == "ON_ROUTE" and output_format == "SPOKEN" and not short_spoken and last_subject is None:
                heading = f"Câu chuyện bắt đầu với {subject[1]}."
            if heading:
                spoken.append(heading)
            last_subject=subject
            last_facet=None
            last_year=None
            last_rendered_row=None
        transition=row["transition"] if facet!=last_facet else ""
        if facet == last_facet and row["trace"]["content_class"] == "FOLKLORE":
            transition = LEGEND_LABEL
        # The focused hook already introduces history. Avoid saying it again
        # in the first paragraph, while preserving folklore labels and claims.
        if (transition and report["focused_opening_applied"] and not report["fact_count"]
                and row["trace"]["content_class"]!="FOLKLORE"):
            used-=len(transition.split())
            transition=""
            report["redundant_lead_transition_omitted"]=True
        bridge_applied=False
        if transition:
            bridge=guide_context_bridge(last_facet,facet,audience=audience,style=style,
                                        output_format=output_format)
            if bridge:
                extra=len(bridge.split())-len(transition.split())
                if budget is None or used+extra<=budget:
                    transition=bridge
                    used+=extra
                    report["context_bridge_count"]+=1
                    bridge_applied=True
        # A reviewed role can guide the listener from facts toward their
        # interpretation. Preserve the original paragraph text and budget.
        roles=row["trace"].get("reviewed_aspects",[])
        cue_key=(subject,facet,tuple(roles))
        cue = "" if row["trace"].get("composition_operation") else guide_interpretive_cue(
            facet, roles, audience=audience, style=style, output_format=output_format)
        if cue_key in used_cues or (budget is not None and used+len(cue.split())>budget):
            cue=""
        if cue:
            used+=len(cue.split())
            used_cues.add(cue_key)
            report["interpretive_cue_count"]+=1
            if (style=="VIVID" and transition and output_format=="SPOKEN"
                    and row["trace"]["content_class"]!="FOLKLORE"):
                used-=len(transition.split())
                transition=""
                if bridge_applied:
                    report["context_bridge_count"]-=1
        # Compiled claims used to suppress every transition so the audit
        # could compare a bare sentence. A bounded rhetorical bridge is
        # now reconstructed from the preceding *rendered* topic, not data
        # guessed about the site. It has its own duration and trace.
        vivid_bridge=None
        historical_bridge=None
        chained=None
        is_payoff=arc is not None and i==arc_index
        if (not is_payoff and style=="VIVID" and last_rendered_row is not None and not transition and not cue
                and row["trace"].get("composition_operation") in {"VIVID_REVIEWED_CAUSE_QA","VIVID_REVIEWED_CAUSE_ARTICLE"}):
            chained=render_linked_cause(last_rendered_row["key"][1],row["key"][1],
                    previous_trace=last_rendered_row["trace"],current_trace=row["trace"],output_format=output_format)
            if chained:
                delta=len(chained[1].split())-len(row["sentence"].split())
                if budget is None or used+delta<=budget:
                    used+=delta
                else:
                    chained=None
        if (not is_payoff and not chained and not short_spoken and not foreign and not transition and not cue
                and row["trace"].get("composition_operation")=="VIVID_TANGIBLE_HERITAGE_STORY"):
            from guide_narrative_scene import historical_object_bridge
            matches=[(prior,historical_object_bridge(prior["key"][1],row["key"][1],
                           earlier_trace=prior["trace"],current_trace=row["trace"],output_format=output_format))
                     for prior in historical_name_rows]
            matches=[(prior,bridge) for prior,bridge in matches if bridge]
            if len(matches)==1:
                prior,bridge=matches[0]
                if budget is None or used+len(bridge.split())<=budget:
                    transition=bridge
                    historical_bridge={"from":prior["trace"]["value_sha256"],"text":bridge}
                    used+=len(bridge.split())
        if (not is_payoff and not chained and style=="VIVID" and not short_spoken and not transition and not cue
                and row["trace"].get("composition_operation","").startswith("VIVID_")
                and facet!=last_facet):
            candidate_bridge=guide_context_bridge(last_facet,facet,audience=audience,
                                      style=style,output_format=output_format)
            if candidate_bridge and (budget is None or used+len(candidate_bridge.split())<=budget):
                vivid_bridge=candidate_bridge
                transition=vivid_bridge
                used+=len(vivid_bridge.split())
                report["vivid_compiled_bridge_count"]+=1
                report["context_bridge_count"]+=1
        sentence=arc_payoff if is_payoff else chained[1] if chained else row["sentence"]
        editorial_variant=None
        if longform and not foreign and not is_payoff and not chained and not row["trace"].get("valid_from"):
            from guide_voice_editor import refine_scene, VARIANT
            recent=[spoken[t["answer_line_index"]//2-1] for t in report["rendered_claims"][-2:]]
            refined=refine_scene(row["key"][1],facet,audience,
                                  (row["trace"].get("composition_operation"),sentence),recent,
                                  longform=longform,output_format=output_format)
            if refined:
                delta=len(refined[1].split())-len(sentence.split())
                if budget is None or used+delta<=budget:
                    sentence=refined[1];used+=delta;editorial_variant=VARIANT

        chronological_from=None
        year=row["trace"].get("event_year")
        prefix=guide_chronology_prefix(facet,last_year,year,output_format=output_format)
        plain=f"Năm {year}: "
        # Only replace our own generated date prefix, never source wording.
        if (facet==last_facet and not transition and not cue and prefix
                and sentence.startswith(plain)
                and row.get("generated_year_prefix") is True
                and (budget is None or used+len(prefix.split())-len(plain.split())<=budget)):
            sentence=prefix+" "+sentence[len(plain):]
            chronological_from=last_year
            used+=len(prefix.split())-len(plain.split())
            report["chronology_link_count"]+=1
        paragraph=(transition+" " if transition else "")+(cue+" " if cue else "")+sentence
        # The generated answer starts with its title and a blank line,
        # followed by one paragraph and a blank line per spoken element.
        trace={**row["trace"],"answer_line_index":2+2*len(spoken),
               **({"composition_operation":ARC_OPERATION} if is_payoff else {}),
               **({"composition_operation":chained[0],"causal_chain_from":last_rendered_row["trace"]["value_sha256"]} if chained else {}),
               **({"interpretive_cue":cue} if cue else {}),
               **({"vivid_context_bridge":vivid_bridge} if vivid_bridge else {}),
               **({"historical_object_bridge":historical_bridge} if historical_bridge else {}),
               **({"voice_editorial_variant":editorial_variant} if editorial_variant else {}),
               **({"chronology_link_from":chronological_from} if chronological_from is not None else {}),
               "paragraph_sha256":sha256(paragraph.encode("utf-8")).hexdigest()}
        spoken.append(paragraph)
        last_rendered_row=row
        if trace.get("composition_operation")=="VIVID_HISTORICAL_NAME_STORY":
            historical_name_rows.append(row)
        last_facet=facet
        last_year=year
        last_label=row["label"]
        report["fact_count"]+=1
        report["rendered_claims"].append(trace)
        if trace.get("composition_operation"):
            report["synthesized_claim_count"] += 1
        if trace.get("reviewed_aspects"):
            report["rendered_interpretive_fact_count"]+=1
        spoken_facets.add((subject[0],facet))
    if not report["fact_count"]:
        if mixed_requested:
            report["synthesis_state"]="NO_EVIDENCE"
        return [language_notice+"Chưa đủ dữ kiện phù hợp với thời lượng yêu cầu để viết lời thuyết minh."],report
    if mixed_requested:
        n=report["synthesized_claim_count"]
        synthesis_state=("SOURCE_EXCERPT" if not n else
                         "CONTROLLED_NARRATIVE" if n==report["fact_count"] else "MIXED_EVIDENCE_DRAFT")
        report["synthesis_state"]=synthesis_state
    prompt=guide_reflection_prompt(last_label,audience=audience,style=style,output_format=output_format) if last_label and not short_spoken and arc is None else None
    if prompt and (budget is None or used+len(prompt.split())<=budget):
        spoken.append(prompt)
        report["reflection_prompt_included"]=True
    if closing:
        spoken.append(closing)
    if arc is not None:
        from guide_story_arc import arc_profile
        report["story_arc"]=arc_profile(spoken,report["rendered_claims"])
    if plan.get("reading_anchors"):
        from guide_editorial_notes import weave
        spoken = weave(plan["reading_anchors"], report, spoken, budget, bool(plan.get("historical_context")))
    # Connect the existing reviewed narrative with speech preparation.
    # Store aggregate readiness only, never duplicate the generated text
    # or expose SSML as if audio had actually been generated.
    if output_format=="SPOKEN" and not foreign:
        from guide_structure import speech_segment_drafts
        try:
            draft=speech_segment_drafts(spoken)
            report["speech_preparation"]={"state":draft["state"],
                "segment_count":len(draft["segments"]),
                "audio_generated":False,"playback_authorized":False}
        except ValueError:
            report["speech_preparation"]={"state":"EDITORIAL_SEGMENTATION_REQUIRED",
                "segment_count":0,"audio_generated":False,"playback_authorized":False}
    if synthesis_state == "CONTROLLED_NARRATIVE":
        report["narrative"] = spoken
        report["quick_notes"] = [spoken[row["answer_line_index"] // 2 - 1]
                                 for row in report["rendered_claims"]]
    if longform and not foreign:
        from guide_voice_editor import voice_plan
        try:
            voice=voice_plan(spoken,audience=audience,include_segments=True)
            segments=voice.pop("segments")
            voice["segment_count"]=len(segments)
            voice["refined_claim_count"]=sum(bool(t.get("voice_editorial_variant")) for t in report["rendered_claims"])
            # Expose only metrics and digest until a provider is approved.
            report["voice_editorial_review"]=voice
        except ValueError:
            report["voice_editorial_review"]={"state":"EDITORIAL_REVIEW_REQUIRED","audio_generated":False,"playback_authorized":False}
    report["discourse_profile"]=discourse_profile(report["rendered_claims"])
    report["spoken_facets"]=len(spoken_facets)
    report["coverage_ratio"]=round(len(spoken_facets)/max(1,len(requested)),4)
    from language_core import guide_editorial_profile
    report["body_editorial"]=guide_editorial_profile(spoken)
    report["spoken_units"]=report["body_editorial"]["spoken_units"]
    if longform:
        report["historical_chapters"]=chapter_profile(spoken,report["rendered_claims"],requested_facets=[facet for _,facet in requested],target_seconds=target_seconds)
    report["estimated_minutes"]=round(report["spoken_units"]/GUIDE_UNITS_PER_MINUTE,2)
    if budget is not None:
        if output_format == "SPOKEN":
            report["duration_target"] = guide_duration_target(target_seconds,report["spoken_units"])
            report["duration_fit"] = report["duration_target"]["state"] == "FIT_ESTIMATE"
        else:
            report["duration_fit"]=0.8*budget<=report["spoken_units"]<=budget
    if synthesis_state == "SOURCE_EXCERPT":
        heading_note = " — trích dữ kiện tiếng Việt để chuẩn bị" if foreign else " — trích dữ kiện để chuẩn bị"
    elif synthesis_state == "MIXED_EVIDENCE_DRAFT":
        heading_note = " — bản nháp kết hợp lời dẫn và dữ kiện nguồn, cần biên tập"
    else:
        heading_note = " — bản nháp tiếng Việt theo dữ kiện hiện có" if foreign else " — bản nháp theo dữ kiện hiện có"
    lines = [language_notice + title + heading_note, ""]
    if report.get("editorial_reading"):
        lines[0] = "Bản nháp thuyết minh · Hội An, từ bến nước đến nhà phố"
    for paragraph in spoken: lines.extend([paragraph,""])
    if mode in {"ON_COACH", "ON_ROUTE"}:
        lines.append("Chưa xác minh thứ tự tuyến hoặc các địa phương đi qua; lời dẫn không khẳng định vị trí hiện tại của đoàn.")
    if mode == "ON_ROUTE":
        lines.append("Bản nháp chỉ gồm các địa danh đã xác định và có tư liệu phù hợp.")
    if budget is not None:
        timer_label = "Thời lượng đọc tư liệu ước tính" if synthesis_state == "SOURCE_EXCERPT" and not report.get("editorial_reading") else "Thời lượng ước tính"
        if seconds:
            estimated_seconds = round(report["spoken_units"] * 60 / GUIDE_UNITS_PER_MINUTE)
            lines.append(f"{timer_label} khoảng {estimated_seconds} giây. Cần đọc thử để xác nhận.")
        else:
            lines.append(f"{timer_label} khoảng {report['estimated_minutes']:.1f} phút. Cần đọc thử để xác nhận.")
    target = report.get("duration_target")
    if target and target["state"] == "BELOW_TARGET":
        lines.append(f"Chưa đạt thời lượng mục tiêu: còn thiếu khoảng {target['missing_units']} đơn vị lời dẫn theo tốc độ đọc ước tính; cần thêm nội dung có chứng cứ hoặc biên tập lại, không lặp dữ kiện để kéo dài.")
    if target and target["state"] == "OVER_BUDGET":
        lines.append("Bản nháp dài hơn thời lượng ước tính mục tiêu; cần biên tập hoặc đọc thử trước khi sử dụng.")
    if report["omitted_for_duration"]:
        lines.append("Một số dữ kiện được lược bỏ để phù hợp giới hạn thời lượng.")
    reference_rows=source_references
    if mixed_requested:
        rendered={(row["entity_id"],row["facet"],row["value_sha256"],tuple(sorted(set(row["claim_ids"]))))
                  for row in report["rendered_claims"]}
        reference_rows=[item for item in source_references if
            (item[0]["entity_id"],item[0]["facet"],item[0]["value_sha256"],tuple(sorted(set(item[0]["claim_ids"])))) not in rendered]
    if reference_rows and generated:
        from guide_composition import EVIDENCE_LIMIT
        lines.append("Tư liệu đối chiếu nằm ngoài phần lời dẫn và thời lượng ước tính.")
        # Keep requested folkloric material visible as reference and never
        # reclassify it as history. Bound the number of displayed source rows.
        prioritized = sorted(reference_rows, key=lambda item: guide_content_class(item[0]["facet"]) != "FOLKLORE")
        for ref, name, label, raw in prioritized[:12]:
            if guide_content_class(ref["facet"]) == "FOLKLORE":
                label = "Truyền thuyết hoặc giai thoại"
            excerpt = " ".join(raw[:EVIDENCE_LIMIT].split())
            paragraph = f"{name}. {label}. {excerpt}"
            report["source_reference_trace"].append({**ref, "answer_line_index": len(lines),
                "paragraph_sha256": sha256(paragraph.encode("utf-8")).hexdigest()})
            lines.append(paragraph)
        if len(prioritized) > 12:
            lines.append("Các tư liệu đối chiếu còn lại được liệt kê ở phần nguồn.")
    if report.get("editorial_reading"):
        lines.append("Phần kể do HDVIA biên soạn từ tư liệu của Trung tâm Bảo tồn Di sản Văn hóa Thế giới Hội An, Cục Di sản văn hóa và UNESCO. Các tình huống tưởng tượng dùng để gợi mở khi thuyết minh.")
    elif synthesis_state == "MIXED_EVIDENCE_DRAFT":
        lines.append("Bản nháp giữ nguyên các dữ kiện chưa chuyển thành văn kể; cần biên tập và thẩm định trước khi sử dụng.")
    elif unparsed and not generated:
        lines.append("Phần trên là tư liệu trích để chuẩn bị. Lời thuyết minh còn cần bước biên soạn và thẩm định.")
    # This is a preparation note, not part of the spoken script or its time.
    pending=[section["subject"]+" — "+section["label"] for section in sections
             if (section["entity_id"],section["facet"]) not in spoken_facets]
    if pending:
        lines.append("Phần cần chuẩn bị thêm: "+"; ".join(dict.fromkeys(pending))+".")
    update_facet_gaps(spoken_facets)
    if delivery.get("duration_state")=="REVIEW_REQUIRED":
        lines.append("Cần xác nhận một thời lượng cụ thể; bản nháp chưa được phân bổ theo thời lượng.")
    if delivery.get("audience_state")=="REVIEW_REQUIRED":
        lines.append("Cần xác nhận nhóm khách chính hoặc tách lời dẫn theo từng nhóm; bản nháp dùng cách xưng hô chung.")
    if delivery.get("style_state")=="REVIEW_REQUIRED":
        lines.append("Cần xác nhận phong cách kể chuyện chính; bản nháp dùng lối trình bày trung tính.")
    if foreign:
        lines.append("Đây là bản nháp theo dữ kiện nguồn, chưa có bản dịch ngoại ngữ được kiểm chứng.")
    if style=="HUMOR":
        lines.append("Chưa có giai thoại hài hước được kiểm chứng; không tự tạo câu chuyện.")
    from guide_paragraph_layout import pack_layout
    return pack_layout(lines,report)

def render_guide_narrative(plan, sections):
    return build_guide_narrative(plan,sections)[0]

def _confirm_selected_rows(rows, claim_ids, consumer):
    """Recheck the exact snapshot rows selected by a non-facet synthesizer."""
    import os
    if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") == "file":
        return True
    from knowledge_sync_engine import confirm_cognition_selection
    from knowledge_ledger import LedgerUnavailable
    wanted=set(claim_ids)
    selected=[row for row in rows if row.get("knowledge_id") in wanted]
    if not wanted or {row.get("knowledge_id") for row in selected}!=wanted:
        return False
    try:
        for row in selected:
            kid=row["knowledge_id"]
            if not confirm_cognition_selection(row["entity_id"],row["topic_id"],
                    {"claim_ids":[kid],"claim_revisions":[{"knowledge_id":kid,"revision":row.get("revision")}]},
                    consumer=consumer):
                return False
    except (LedgerUnavailable,ValueError,OSError):
        return False
    return True


def _synthesize_pair(plan, index=None):
    a,b=plan["pair_subjects"]
    ids={a["entity_id"]:a["name"],b["entity_id"]:b["name"]}
    if index is None:
        _,index=_typed_index()
    rows=_typed_subject_rows(index, ids)
    links,conflicts=([],0) if plan.get("multiple_years") else reviewed_pair_links(
        rows,a["entity_id"],b["entity_id"],plan.get("year"))
    kind = plan.get("relation_kind")
    if kind:
        # This specific grammar is ordered: the first subject bears the
        # relationship to the second. Reverse edges do not answer it.
        from knowledge_synthesis import direct_relation_assertion
        links = [link for link in links if link["relation_type"] == kind
                 and link["entity_id"] == a["entity_id"]
                 and direct_relation_assertion(link["fact"], kind, a, b)]
    selected_count=len(links)
    links=[link for link in links if _confirm_selected_rows(rows,link["claim_ids"],"COGNITION_RELATION")]
    rejected_count=selected_count-len(links)
    indirect_paths=[]
    if not links and not conflicts and not rejected_count and not plan.get("multiple_years"):
        graph_rows=index.relation_rows_for(ids) if isinstance(index,_ClaimPairIndex) else rows
        indirect_paths=[p for p in reviewed_two_hop_paths(graph_rows,a["entity_id"],b["entity_id"],plan.get("year"))
                        if _confirm_selected_rows(graph_rows,p["claim_ids"],"COGNITION_RELATION")]
    # Expose only aggregate diagnostic scope, not indirect facts or a
    # claim that the requested relationship has been established.
    temporal_counts={}
    for path in indirect_paths:
        state=path["temporal_state"]
        temporal_counts[state]=temporal_counts.get(state,0)+1
    evidence=[]; lines=[]
    for link in links:
        subject=ids[link["entity_id"]]
        excerpt=scoped_excerpt_text(link)
        lines.append(subject+": "+excerpt.rstrip(".")+".")
        evidence.append({**link,"subject":subject,"claim_key":link["topic_id"],
                         "source":"HDVIA Verified Knowledge Warehouse","confidence":"MEDIUM",
                         "claim_slot":link["relation_type"],"status":"VERIFIED"})
    if not links or conflicts or rejected_count:
        lines.append("Hiện chưa có đủ dữ kiện đã kiểm chứng về mối liên hệ trực tiếp được hỏi.")
    if conflicts:
        lines.append("Các nguồn về mối liên hệ chưa thống nhất.")
    if rejected_count:
        lines.append("Một phần dữ kiện chưa được xác nhận." if evidence else "Dữ kiện chưa được xác nhận.")
    complete = bool(kind and evidence and not conflicts and not rejected_count)
    return {"answer":"\n".join(lines),"confidence":"MEDIUM" if evidence else "LOW",
            "data_status":"VERIFIED" if complete else "PARTIAL" if evidence else "UNKNOWN","knowledge_evidence":evidence,
            "sources":list(dict.fromkeys(x["source"] for x in evidence)),
            "cognition":{"version":VERSION,"action":"RELATION","guide_quality":None,"guide_mode":None,
                         "topics":[],"excluded_topics":[],"scope_mode":"PAIR","duration_minutes":None,
                         "fulfilled":int(bool(evidence) and not conflicts and not rejected_count),"total":1,"complete":complete,
                         "coverage":[{"entity_id":a["entity_id"],"related_entity_id":b["entity_id"],
                                      "subject":a["name"],"topic_id":"relation","label":"Mối liên hệ",
                                      "status":"PARTIAL" if evidence else "MISSING","fact_count":len(evidence),
                                      "conflict_count":conflicts,"unconfirmed_fact_count":rejected_count}],
                         "synthesis":{"version":SYNTHESIS_VERSION,"facts":len(evidence),"conflicts":conflicts,"layout":"PAIR",
                                       "indirect_evidence_review_count":len(indirect_paths),
                                       "indirect_temporal_review_counts":temporal_counts,
                                       "indirect_causal_relation_verified":False,
                                       "indirect_evidence_publication_authorized":False}}}

def _synthesize_explanation(plan, index=None):
    subject=plan["explain_subject"]
    eid=subject["entity_id"]
    if index is None:
        _,index=_typed_index()
    rows=_typed_subject_rows(index, (eid,))
    # This pilot does not claim period-specific explanations.
    facts,conflicts=([],0) if plan.get("year") or plan.get("time_unresolved") else collect_explanation(rows,eid,plan["analysis_key"])
    selected_count=len(facts)
    facts=[fact for fact in facts if _confirm_selected_rows(rows,fact["claim_ids"],"COGNITION_EXPLANATION")]
    rejected_count=selected_count-len(facts)
    required=requested_explanation_aspect(plan["analysis_key"])
    requested_aspect_present=any(f["claim_slot"]==required for f in facts) if required else None
    # A failed revision confirmation cannot turn the remaining background
    # aspects into an answer to the requested interpretive question.
    if required and not requested_aspect_present:
        facts=[]
    lines=[subject["name"]+": "+f["label"]+" — "+scoped_excerpt_text(f) for f in facts]
    evidence=[{**f,"subject":subject["name"],"source":"HDVIA Verified Knowledge Warehouse",
               "confidence":"MEDIUM","status":"VERIFIED"} for f in facts]
    if evidence:
        lines.append("Đây là nhận định có căn cứ trong hồ sơ hiện có; chưa phải giải thích đầy đủ mọi yếu tố.")
    elif required:
        aspect = {"SIGNIFICANCE": "ý nghĩa và giá trị", "PROCESS": "quá trình phát triển",
                  "CAUSE": "nguyên nhân"}[required]
        lines.append(f"{subject['name']} — Chưa đủ căn cứ đã xác nhận về {aspect}.")
        if required == "CAUSE":
            lines.append("Cần tư liệu nêu rõ yếu tố nào dẫn đến sự việc và căn cứ của nhận định đó.")
    else:
        lines.append(subject["name"]+": chưa đủ dữ kiện đã kiểm chứng để giải thích đúng nội dung được hỏi.")
    if conflicts:
        lines.append("Các căn cứ giải thích chưa thống nhất; chưa thể đưa ra kết luận.")
    if rejected_count:
        lines.append("Một phần dữ kiện chưa được xác nhận." if evidence else "Dữ kiện chưa được xác nhận.")
    return {"answer":"\n".join(lines),"confidence":"MEDIUM" if evidence else "LOW",
            "data_status":"PARTIAL" if evidence else "CONFLICT" if conflicts else "UNKNOWN","knowledge_evidence":evidence,
            "sources":list(dict.fromkeys(x["source"] for x in evidence)),
            "cognition":{"version":VERSION,"action":"EXPLAIN","guide_quality":None,"guide_mode":None,
                         "topics":[],"excluded_topics":[],"scope_mode":"SINGLE_EXPLANATION","duration_minutes":None,
                         "requested_explanation_aspect":required,"requested_explanation_aspect_present":requested_aspect_present,
                         "fulfilled":int(bool(evidence) and not conflicts and not rejected_count),"total":1,"complete":False,
                         "coverage":[{"entity_id":eid,"subject":subject["name"],"topic_id":"explanation",
                                      "label":"Giải thích","status":"PARTIAL" if evidence else "CONFLICT" if conflicts else "MISSING",
                                      "fact_count":len(evidence),"conflict_count":conflicts,"unconfirmed_fact_count":rejected_count}],
                         "synthesis":{"version":SYNTHESIS_VERSION,"facts":len(evidence),
                                      "conflicts":conflicts,"layout":"EXPLANATION"}}}

@timed_phase("synthesis_ms")
def synthesize(plan):
    """Use the existing authoritative request snapshot by default."""
    if plan["action"]=="RELATION": return _synthesize_pair(plan)
    if plan["action"]=="EXPLAIN": return _synthesize_explanation(plan)
    _,claim_index=_typed_index()
    shared = shared_knowledge_authority()
    if shared and any(job.get("broad_history") for job in plan.get("jobs", ())):
        from historical_context_links import contextual_plan
        if expanded := contextual_plan(plan, claim_index, BY_ID):
            enriched = _synthesize_facets(expanded, claim_index, allow_catalog=False)
            details = enriched["cognition"]
            if details["fulfilled"] == details["total"]:
                # Optional background never earns coverage for a requested topic.
                extra = details["coverage"][:-1]
                details["coverage"] = details["coverage"][-1:]
                details["additional_context_topics"] = [row["topic_id"] for row in extra]
                details["fulfilled"] = details["total"] = len(details["coverage"])
                return enriched
    result = _synthesize_facets(plan, claim_index, allow_catalog=not shared)
    if (shared and result.get("data_status") == "UNKNOWN" and len(plan["jobs"]) == 1
            and any(plan["jobs"][0].get(k) for k in ("local_culture_examples", "guide_faq"))):
        from local_evidence_examples import supplement_lookup
        return supplement_lookup(plan, result, claim_index, _synthesize_facets, BY_ID)
    if (shared and result.get("data_status") == "VERIFIED" and len(plan["jobs"]) == 1
            and plan["jobs"][0].get("local_cuisine_examples")):
        from local_evidence_examples import enrich_cuisine
        return enrich_cuisine(plan, result, claim_index, _synthesize_facets, BY_ID)
    if shared and plan.get("rich_overview"):
        from reviewed_overview import enrich_overview
        return enrich_overview(plan, result, claim_index, _synthesize_facets, BY_ID)
    return result


def synthesize_scoped_qa(plan, *, limit=2000, expected_version=None):
    """Exercise the same consumers on a bounded isolated QA snapshot.

    Explicit facet, subject and reviewed graph scopes. No live request
    substitution, implicit full-read fallback or authority change.
    """
    from knowledge_layer import load_scoped_qa_claims, load_scoped_qa_subjects, scoped_qa_version
    from knowledge_ledger import LedgerUnavailable
    action=plan.get("action")
    pairs=[]
    if action=="RELATION":
        subjects=[e["entity_id"] for e in plan["pair_subjects"]]
        version,rows=load_scoped_qa_subjects(subjects,incoming=True,limit=limit)
        mode="REVIEWED_GRAPH"
    elif action=="EXPLAIN":
        subjects=[plan["explain_subject"]["entity_id"]]
        version,rows=load_scoped_qa_subjects(subjects,limit=limit)
        mode="EXACT_SUBJECT"
    elif action in {"LOOKUP","GUIDE_SCRIPT","COMPARE"}:
        pairs=list(dict.fromkeys((j["entity"]["entity_id"],j["facet"]) for j in plan["jobs"]))
        version,rows=load_scoped_qa_claims(pairs,limit=limit)
        mode="EXACT_FACET"
    else:
        raise ValueError("Unsupported scoped trial action")
    if expected_version is not None and version!=expected_version:
        raise LedgerUnavailable("Knowledge changed between planning and synthesis")
    by_pair=defaultdict(list)
    for row in rows:
        by_pair[(row["entity_id"],row["topic_id"])].append(row)
    index=_ClaimPairIndex({k:tuple(v) for k,v in by_pair.items()})
    if action=="RELATION":
        result=_synthesize_pair(plan,index)
    elif action=="EXPLAIN":
        result=_synthesize_explanation(plan,index)
    else:
        result=_synthesize_facets(plan,index,allow_catalog=False)
    if scoped_qa_version()!=version:
        raise LedgerUnavailable("Knowledge changed during scoped synthesis")
    result["scoped_read_trial"]={"state":"ISOLATED_QA_ONLY","mode":mode,"epoch":str(version[0]),
                                 "generation":version[1],"pair_count":len(pairs),
                                 "public_row_count":len(rows),"production_authorized":False}
    return result


def answer_scoped_qa(query, recognition, primary, *, limit=2000):
    """Isolated end-to-end cognition trial: exact recognition -> plan -> answer.

    Pin the ledger generation across bounded reads; discard on concurrent
    changes rather than returning mixed evidence or falling back to files.
    Does not replace the live conversation engine or operational specialists.
    """
    from knowledge_layer import load_scoped_qa_subjects, scoped_qa_version
    from knowledge_ledger import LedgerUnavailable
    if (primary in OPERATIONAL or recognition.get("ambiguities")
            or recognition.get("unresolved_specific")):
        return None
    subjects=recognition.get("entities") or []
    if not subjects or any(e.get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION"
                           for e in subjects):
        return None
    ids=list(dict.fromkeys(e["entity_id"] for e in subjects))
    version,rows=load_scoped_qa_subjects(ids,limit=limit)
    groups=defaultdict(list)
    for row in rows:
        groups[(row["entity_id"],row["topic_id"])].append(row)
    view=(frozenset(row["entity_id"] for row in rows),
          _ClaimPairIndex({k:tuple(v) for k,v in groups.items()}))
    plan=plan_query(query,recognition,primary,typed_view=view)
    if plan is None:
        if scoped_qa_version()!=version:
            raise LedgerUnavailable("Knowledge changed during scoped planning")
        return None
    result=synthesize_scoped_qa(plan,limit=limit,expected_version=version)
    result["scoped_read_trial"]["planning_public_rows"]=len(rows)
    result["scoped_read_trial"]["planning_and_synthesis_same_generation"]=True
    return result


def _synthesize_facets(plan, claim_index, *, allow_catalog):
    """Shared rendering and verification; scoped QA adds no new claims."""
    from hashlib import sha256
    sections=[]
    evidence=[];coverage=[];missing=[];fulfilled=0;conflict_count=0
    detail_gaps=[]
    faq_basis = None
    calculations=[]
    for job in plan["jobs"]:
        entity=job["entity"];facet=job["facet"];label=job["label"]
        year = job.get("year", plan.get("year"))
        rows = claim_index.get((entity["entity_id"], facet), ())
        if job.get("adaptive_rank"):
            from adaptive_cognition import ranked_official_rows
            rows = ranked_official_rows(rows, job)
        if job.get("local_detail"):
            from local_detail_scope import unique_question
            if not unique_question(rows, job):
                rows = ()
        if job.get("site_detail"):
            from site_event_detail import unique_site_question
            if not unique_site_question(rows, job):
                rows = ()
            elif job["site_detail"]["kind"] == "RANKED_LOCAL_FIELD":
                from ranked_local_fields import ranked_candidates
                rows = ranked_candidates(rows, job)
        if plan.get("time_unresolved") or job.get("hold"):
            facts, conflicts = [], []
        elif job.get("history_field") == "unesco":
            fact = inscription_fact(job, rows)
            facts, conflicts = ([fact] if fact else []), []
        else:
            facts, conflicts = collect_facet(
                rows, lambda row: _facet_value(row, job, year, for_guide=plan["action"] == "GUIDE_SCRIPT"), facet)
            # Different claim slots cannot break a tie about a single field.
            if job.get("history_field") and len(facts) > 1:
                facts, conflicts = [], [job["history_field"]]
        if preference := job.get("visit_preference"):
            # Resolve conflicts before narrowing the set of reviewed facts.
            facts = [fact for fact in facts if _visit_matches(fact["value"], preference)]
        incomplete_scope = ARCHITECTURE_SCOPE_INCOMPLETE in conflicts
        if incomplete_scope:
            conflicts.remove(ARCHITECTURE_SCOPE_INCOMPLETE)
        if (allow_catalog and not facts and not conflicts and not incomplete_scope and not job["strict"]
                and not plan.get("year") and not plan.get("time_unresolved")
                and plan["action"]!="GUIDE_SCRIPT"):
            cat=entity.get("catalog") or {}
            raw=cat.get(BY_ID[facet][3]);value=""
            if isinstance(raw,str) and raw.strip(): value=raw.strip()
            elif BY_ID[facet][3]=="highlights" and isinstance(raw,list):
                value="; ".join(x.strip() for x in raw if isinstance(x,str) and x.strip())
            if value:
                facts=[{"slot":"catalog","value":value,"event_year":None,"claim_ids":[],"source_urls":[],"source":"HDVIA Destination Catalog"}]
        if plan["action"]=="GUIDE_SCRIPT":
            facts=[fact for fact in facts if _guide_fact(fact)]
        # In isolated shared mode, check the exact version selected for
        # synthesis. An unavailable audit store must not leak a stale claim.
        from knowledge_sync_engine import confirm_cognition_selection
        from knowledge_ledger import LedgerUnavailable
        retained=[]
        for fact in facts:
            try:
                if confirm_cognition_selection(entity["entity_id"],facet,fact):
                    retained.append(fact)
            except (LedgerUnavailable, ValueError, OSError):
                continue
        rejected_count=len(facts)-len(retained)
        facts=retained
        if job.get("guide_faq"):
            kept = {(v["knowledge_id"], v["revision"]) for fact in facts for v in fact["claim_revisions"]}
            selected = [r for r in rows if (r.get("knowledge_id"), r.get("revision")) in kept]
            if any(_attributed_faq(r) for r in selected):
                faq_basis = "DATED_SOURCE_OBSERVATION"
            elif selected and all(_reviewed_guide_examples(r) for r in selected):
                faq_basis = "REVIEWED_EXAMPLES_ONLY"
        if job.get("history_field") == "duration" and facts:
            calculations.append(elapsed_years(facts[0]["value"], entity))
        supported = bool(facts) and all(fact["source_urls"] and fact["claim_ids"] for fact in facts)
        if supported and job.get("local_detail"):
            label = BY_ID[facet][1]
        missing_roles = [name for name, pattern in job.get("required_roles", ())
                         if not any(re.search(pattern, normalize(fact["value"], fold=True)) for fact in facts)]
        detail_gaps.extend(missing_roles)
        if conflicts:
            state = "PARTIAL_CONFLICT" if facts else "CONFLICT"
        elif rejected_count or incomplete_scope or missing_roles:
            state = "PARTIAL" if facts else "MISSING"
        elif supported:
            state = "AVAILABLE"
        elif any(fact["source_urls"] for fact in facts):
            state = "PARTIAL"
        else:
            state = "REFERENCE" if facts else "MISSING"
        conflict_count+=len(conflicts)
        coverage.append({"entity_id":entity["entity_id"],"subject":entity["name"],"topic_id":facet,"label":label,"status":state,
                         **({"reviewed_scope_incomplete":True} if incomplete_scope else {}),
                         "fact_count":len(facts),"conflict_count":len(conflicts),
                         "unconfirmed_fact_count":rejected_count})
        display_facts = facts
        if facet == "topic:27":
            available_spans = {(fact["slot"], fact["value"]) for fact in facts}
            display_facts = [fact for fact in facts if not any(
                (fact["slot"], span) in available_spans for span in fact.get("display_covered_by", ()))]
        sections.append({"entity_id":entity["entity_id"],"subject":entity["name"],"label":label,"facet":facet,
                         "facts":display_facts})
        if supported and not conflicts and not rejected_count and not incomplete_scope and not missing_roles: fulfilled+=1
        for fact in facts:
            evidence.append({"entity_id":entity["entity_id"],"subject":fact.get("subject", entity["name"]),"claim_key":facet,"source":fact["source"],
                             "fact":fact["value"][:1200],"confidence":"MEDIUM","claim_slot":fact["slot"],
                             **({"guide_facet_label": label,
                                 "value_sha256":sha256(" ".join(fact["value"].split()).encode("utf-8")).hexdigest()}
                                if plan["action"]=="GUIDE_SCRIPT" else {}),
                             "claim_ids":fact["claim_ids"],"claim_revisions":fact.get("claim_revisions",[]),
                             **({"reviewed_aspects":fact["reviewed_aspects"]}
                                if plan["action"]=="GUIDE_SCRIPT" and fact.get("reviewed_aspects") else {}),
                             "source_urls":fact["source_urls"],"event_year":fact["event_year"],
                             **({"valid_from": fact["valid_from"]} if "valid_from" in fact else {}),
                             "status":"VERIFIED" if fact["source_urls"] and fact["claim_ids"] else "REFERENCE"})
        if not supported or conflicts or rejected_count or incomplete_scope or missing_roles:
            reason=(" (dữ liệu chưa thống nhất)" if conflicts else "")
            if facts and not supported:
                reason+=" (mới có thông tin tham khảo)"
            if rejected_count:
                reason+=" (một phần dữ kiện chưa được xác nhận)" if facts else " (dữ kiện chưa được xác nhận)"
            if incomplete_scope:
                reason+=" (một phần mệnh đề kiến trúc chưa được xác nhận phạm vi và nguồn)"
            missing.extend((entity["entity_id"], entity["name"], missing_label+reason)
                           for missing_label in (missing_roles or [label]))
    comparison=None
    if plan["action"]=="COMPARE":
        comparison={"state":"UNRESOLVED_TIME","text":""} if plan.get("time_unresolved") else compare_approved_population(
            plan["jobs"],claim_index,plan.get("year"),_typed_value,
            confirm_rows=lambda rows:_confirm_selected_rows(rows,[r["knowledge_id"] for r in rows],"COGNITION_COMPARISON"))
    guide_report=None
    if plan["action"]=="GUIDE_SCRIPT":
        if (not allow_catalog and not conflict_count and not any(x["unconfirmed_fact_count"] for x in coverage)
                and not any(x["status"] == "CONFLICT" for x in coverage)):
            from guide_editorial_notes import reading_scope
            if anchors := reading_scope(plan, claim_index, evidence):
                plan = {**plan, "reading_anchors": anchors}
        lines,guide_report=build_guide_narrative(plan,sections)
    elif ((plan.get("visit_preference") or plan.get("subject_profile")) and not missing
          and len(sections) == 1 and len(sections[0]["facts"]) == 1
          and len(evidence) == 1 and evidence[0]["fact"] == sections[0]["facts"][0]["value"]):
        # A single self-contained recommendation already names its destination.
        # Avoid adding a second heading or an unrelated generic travel tip.
        subject, text = evidence[0]["subject"], evidence[0]["fact"]
        lines = [text if normalize(subject) in normalize(text) else f"{subject}: {text}"]
    elif plan.get("historical_context"):
        lines = ["\n\n".join(f["value"] for s in sections for f in s["facts"])]
    else:
        lines=render_sections(plan,sections if plan["action"]=="COMPARE" else [s for s in sections if s["facts"]])
    lines.extend(x for x in calculations if x)
    if comparison and comparison["state"]!="NOT_APPLICABLE":
        if comparison["text"]:
            lines.append(comparison["text"])
        elif comparison["state"]!="UNRESOLVED_TIME":
            lines.append("Chưa đủ căn cứ cùng mốc, đơn vị và phạm vi đã duyệt để kết luận mức chênh lệch dân số.")
    if plan["action"]=="COMPARE" and any(e["status"]=="REFERENCE" for e in evidence):
        lines.append("Một phần thông tin đối chiếu mới ở mức tham khảo, chưa đủ căn cứ để kết luận đầy đủ.")
    if missing:
        if plan.get("year"):
            lines.append(f"Chưa đủ dữ kiện phù hợp với mốc năm {plan['year']} được hỏi.")
        if plan.get("time_unresolved"): lines.append("Chưa có đủ dữ kiện được phân tách theo từng mốc hoặc giai đoạn thời gian được hỏi.")
        if not evidence: lines.append("Hiện chưa có đủ thông tin đã kiểm chứng để trả lời chi tiết về đúng đối tượng.")
        grouped_missing={}
        for eid,name,label in missing:
            group=grouped_missing.setdefault(eid,{"name":name,"labels":[]})
            if label not in group["labels"]:
                group["labels"].append(label)
        for group in grouped_missing.values():
            name,labels=group["name"],group["labels"]
            if plan.get("rich_overview") and evidence:
                lines.append("")
                lines.append(f"Về {name}, chưa đủ thông tin để trình bày sâu hơn về: "+", ".join(labels)+".")
            else:
                lines.append(f"{name} — chưa đủ thông tin về: "+", ".join(labels)+".")
    script=plan["action"]=="GUIDE_SCRIPT"
    if script:
        minutes=plan.get("duration_minutes")
        seconds=(plan.get("guide_delivery_request") or {}).get("duration_seconds")
        if plan.get("guide_format")=="ARTICLE": lines.append("Đây là bản nháp bài viết theo dữ kiện hiện có, chưa phải bài thuyết minh hoàn chỉnh.")
        elif seconds: lines.append(f"Bản nháp lời dẫn cho yêu cầu {seconds} giây. Cần duyệt nội dung và đọc thử trước khi sử dụng.")
        elif minutes:
            if (guide_report.get("duration_fit") is True
                    and (guide_report.get("synthesis_state") == "CONTROLLED_NARRATIVE" or guide_report.get("editorial_reading"))):
                lines.append("Cần duyệt bản nháp trước khi sử dụng.")
            else:
                lines.append(f"Đây là bản nháp lời dẫn, chưa phải bài thuyết minh đầy đủ {minutes} phút.")
        else: lines.append("Đây là bản nháp theo dữ kiện hiện có, chưa phải bài thuyết minh hoàn chỉnh.")
    focus_gap=plan.get("response_focus_gap") if plan["action"]=="LOOKUP" else None
    if focus_gap:
        lines.append(focus_gap_notice(focus_gap) if evidence else "Chưa đủ căn cứ để giải thích cụ thể "+focus_gap+".")
    scope_gaps=[focus_gap] if focus_gap else []
    if plan.get("visit_preference") and (not evidence or fulfilled != len(plan["jobs"])):
        scope_gaps.append("điểm tham quan và lý do phù hợp")
        lines.append("Chưa đủ căn cứ để đề xuất điểm tham quan kèm trải nghiệm phù hợp với yêu cầu.")
    if (plan.get("action") == "LOOKUP" and len(plan["jobs"]) == 1
            and plan["jobs"][0].get("guide_faq")):
        # A site explanation or a historical mention cannot establish how
        # often visitors ask a question today.
        if not faq_basis:
            scope_gaps.append("tần suất câu hỏi của du khách")
        if faq_basis != "REVIEWED_EXAMPLES_ONLY":
            lines.append("Chưa có dữ liệu xác nhận tần suất khách hỏi hiện nay.")
    if plan.get("local_relationship_scope") or plan.get("qualified_geographic_scope"):
        scope_gaps.extend(entry["label"].lower() for entry in coverage if entry["status"] != "AVAILABLE")
    if plan.get("specialist_detail_scope"):
        scope_gaps.extend(dict.fromkeys([*detail_gaps, *(entry[2] for entry in missing)]))
    if plan["action"]=="LOOKUP" and plan.get("causal_scope_gap"):
        scope_gaps.append(CAUSAL_GAP)
        lines.insert(0,CAUSAL_BACKGROUND_NOTICE if evidence else "Chưa đủ căn cứ để giải thích trực tiếp nguyên nhân được hỏi.")
    response_editorial=editorial_review(lines,plan) if plan.get("response_structure") else None
    total=len(plan["jobs"])
    complete=fulfilled==total and total>0 and not script and not scope_gaps
    if comparison and comparison["state"] not in {"NOT_APPLICABLE","COMPARABLE"}:
        complete=False
    if complete:
        data_status = "VERIFIED"
    elif any(item["status"] == "VERIFIED" for item in evidence):
        data_status = "PARTIAL"
    else:
        data_status = "REFERENCE" if evidence else "UNKNOWN"
    result = {"answer":"\n".join(lines),"confidence":"MEDIUM" if evidence else "LOW",
            "data_status":data_status,
            "knowledge_evidence":evidence,"sources":list(dict.fromkeys(x["source"] for x in evidence)),
            **({"answer_scope_gaps":scope_gaps} if scope_gaps else {}),
            "cognition":{"version":VERSION,"action":plan["action"],"response_structure":plan.get("response_structure"),"response_editorial":response_editorial,**({"faq_basis":faq_basis} if faq_basis else {}),"guide_quality":guide_report,"guide_mode":plan.get("guide_mode"),"topics":plan["topics"],"excluded_topics":plan.get("excluded_topics",[]),"scope_mode":plan["scope_mode"],"duration_minutes":plan["duration_minutes"],"requested_year":plan.get("year"),"time_scope_unresolved":bool(plan.get("time_unresolved")),"causal_scope_unresolved":bool(plan.get("causal_scope_gap")),"fulfilled":fulfilled,"total":total,"coverage":coverage,"complete":complete,
                         **({"alternative_scope":{"operator":"ANY","requested_topics":["topic:12","topic:15"],
                             "selected_topic":"topic:12","policy":"HISTORY_EVENT_SCOPE"}} if plan.get("historical_choice_scope") else {}),
                         "synthesis":{"version":SYNTHESIS_VERSION,"facts":len(evidence),"conflicts":conflict_count,"layout":"TOPIC" if plan["action"]=="COMPARE" else "SUBJECT",
                                      "answer_depth":plan.get("answer_depth","SCOPED"),
                                      **({"comparison_state":comparison["state"]} if comparison else {})}}}
    if required := plan.get("food_requirements"):
        entities = {job["entity"]["entity_id"]:job["entity"] for job in plan["jobs"]
                    if job["facet"].split("/")[0] == "topic:26"}
        if complete and len(plan["jobs"]) == 1 and plan["jobs"][0].get("local_food_question"):
            question = plan["jobs"][0]["local_food_question"]
            roles = _selected_food_roles(rows, facts, question, result["answer"])
            if roles:
                result["cognition"]["food_roles"] = roles
        mark_food_requirements(result, required, entities.values())
    return result

