"""Bounded, evidence-preserving editorial ranking (not fact verification).

Rank whole, already admitted source claims for a limited-duration script.
Lexical overlap is only a redundancy signal, never equivalence or negation
detection. It never deletes claims or changes their text or provenance.
"""
import re
import unicodedata

_ROLES = frozenset({"CAUSE", "PROCESS", "SIGNIFICANCE"})
_ROLE_WEIGHTS = {
    "STUDENTS": {"CAUSE": 3, "PROCESS": 4, "SIGNIFICANCE": 2},
    "FAMILY": {"CAUSE": 2, "PROCESS": 4, "SIGNIFICANCE": 3},
    "SPECIALIST": {"CAUSE": 4, "PROCESS": 3, "SIGNIFICANCE": 4},
    "INTERNATIONAL": {"CAUSE": 3, "PROCESS": 3, "SIGNIFICANCE": 4},
}
POLICY = "REVIEWED_ROLE_LINK_AND_NOVELTY_V2"
# Bound pairwise editorial work; larger pools keep existing round-robin.
MAX_CANDIDATES_PER_FACET = 64
MAX_PROFILE_CHARS = 2400


def lexical_profile(text):
    # Preserve Vietnamese accents and numbers; no synonym or factual inference.
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text[:MAX_PROFILE_CHARS]).casefold())
    return frozenset(zip(words, words[1:]))


def _overlap(a, b):
    union = a | b
    return (100 * len(a & b) // len(union)) if union else 0


def ranked_details(indices, candidates, selected, *, audience="GENERAL"):
    """Return candidate indices, highest marginal editorial priority first.

    Coverage anchors are selected upstream. Rank within the same subject/facet
    only. Recalculate each round from claims actually admitted by the caller.
    New reviewed explanation roles matter more than lexical variety. Preserve
    original order as final tie-breaker and do not infer a new explanatory role.
    """
    indices = list(indices)
    if not indices:
        return []
    scope = (candidates[indices[0]]["subject"], candidates[indices[0]]["facet"])
    if any((candidates[i]["subject"], candidates[i]["facet"]) != scope for i in indices):
        raise ValueError("Editorial ranking requires one subject and facet")
    admitted = [i for i in selected if (candidates[i]["subject"], candidates[i]["facet"]) == scope]
    if len(indices) + len(admitted) > MAX_CANDIDATES_PER_FACET:
        return sorted(indices, key=lambda i: (not bool(candidates[i]["trace"].get("reviewed_aspects")), i))
    weights = _ROLE_WEIGHTS.get(audience, {})
    def roles(i):
        return _ROLES.intersection(candidates[i]["trace"].get("reviewed_aspects") or [])
    represented = set().union(*(roles(i) for i in admitted))
    references = [lexical_profile(candidates[i]["key"][1]) for i in admitted]
    # Retain coverage/role novelty first, then favor a genuinely compatible
    # reviewed cause link over unrelated detail. Search only the already
    # approved candidate pool; never retrieve or approve outside records.
    from guide_discourse import render_linked_cause, _causal_parts
    from collections import defaultdict
    prior_effects=defaultdict(list); prior_reasons=defaultdict(list)
    normal=lambda text:text[0].casefold()+text[1:]
    def parts(row):
        tr=row["trace"]
        return _causal_parts(row["key"][1],tr.get("facet"),tr.get("event_year"),tr.get("reviewed_aspects",[]))
    for i in admitted:
        row=candidates[i]
        pair=parts(row) if "CAUSE" in roles(i) else None
        if pair:
            prior_effects[normal(pair[0])].append(row)
            prior_reasons[normal(pair[1])].append(row)
    def link_priority(row):
        if "CAUSE" not in (row["trace"].get("reviewed_aspects") or []) or not (prior_effects or prior_reasons):
            return 0
        pair=parts(row)
        if not pair:
            return 0
        effect,reason=map(normal,pair)
        return int(any(render_linked_cause(a["key"][1],row["key"][1],
                            previous_trace=a["trace"],current_trace=row["trace"])
                       for a in prior_effects.get(reason,[]))
                   or any(render_linked_cause(row["key"][1],a["key"][1],
                            previous_trace=row["trace"],current_trace=a["trace"])
                       for a in prior_reasons.get(effect,[])))

    def score(i):
        row = candidates[i]
        role_set = roles(i)
        depth = sum(weights.get(role, 3) for role in role_set - represented)
        profile = lexical_profile(row["key"][1])
        redundancy = max((_overlap(profile, ref) for ref in references), default=0)
        return (-depth, -int(bool(role_set)), -link_priority(row), redundancy, len(row["sentence"].split()), i)

    return sorted(indices, key=score)

# Light-weight lexical continuity, inspired by entity-oriented coherence.
# This is NOT an entity-grid model: no syntactic parser/coreference or
# semantic inference. Reorder whole claims only when a bounded plan improves
# an explicit diagnostic objective; do not edit or add any claim.
COHERENCE_POLICY="EXACT_PHRASE_AND_REVIEWED_ROLE_ORDER_V1"
MAX_COHERENCE_RUN=8
_COHERENCE_BARRIER=re.compile(r"\b(?:này|đó|kia|ấy|đây|trước|sau|tiếp theo|trong đó|đồng thời|"
                              r"cũng|tuy nhiên|do đó|vì|bởi|nhờ|khi|lần lượt|không|chưa|"
                              r"có thể|tương truyền|thế kỷ|triều đại|dưới thời|năm\s+\d+)\b|\b\d{3,4}\b",re.I)
_STOP_WORDS=frozenset({"các","những","một","là","có","và","ở","tại","của","được","cho","về",
                       "theo","tư","liệu","ghi","nhận","mô","tả","nêu","bài","nghiên","cứu",
                       "hồ","sơ","cơ","quan","bảo","tồn","trong","với","từ","đến","nhiều","phần"})

def coherence_anchors(text, subject_name=""):
    # Exact adjacent content tokens, no accent folding or guessed referents.
    # The common destination name is excluded so it cannot create a false
    # impression that every paragraph within a destination is cohesive.
    name_words=set(re.findall(r"[^\W_]+",unicodedata.normalize("NFC",subject_name).casefold()))
    return frozenset((a,b) for a,b in lexical_profile(text)
                     if a not in _STOP_WORDS|name_words and b not in _STOP_WORDS|name_words
                     and a.isalpha() and b.isalpha())

def plan_coherent_order(candidates, delivery_order):
    """Exact bounded dynamic programming over safe undated local runs.

    First selected claim of each run stays fixed. Causal/dated/qualified/
    anaphoric/potentially uncertain claims are barriers, as are entity and
    facet changes. Reviewed PROCESS -> SIGNIFICANCE is an editorial ordering
    preference, never a new relation. Equal score keeps original order.
    """
    from guide_discourse import _TOPICS,_PLAN_TIME,_BLOCK,_UNCERTAIN
    metrics={"policy":COHERENCE_POLICY,"reordered_runs":0,"moved_claims":0,
             "score_before":0,"score_after":0,"bounded_fallback_runs":0,
             "semantic_quality_verified":False}
    def eligible(index):
        row=candidates[index]; tr=row["trace"]; value=row["key"][1]
        return (row["facet"] in _TOPICS and tr.get("event_year") is None
                and not tr.get("valid_from") and "CAUSE" not in (tr.get("reviewed_aspects") or [])
                and len(value)<=MAX_PROFILE_CHARS and not _COHERENCE_BARRIER.search(value)
                and not _PLAN_TIME.search(value) and not _BLOCK.search(value) and not _UNCERTAIN.search(value))

    def optimize(run):
        n=len(run)
        if n<3:
            return run
        if n>MAX_COHERENCE_RUN:
            metrics["bounded_fallback_runs"]+=1;return run
        profiles=[coherence_anchors(candidates[i]["key"][1],candidates[i]["subject"][1]) for i in run]
        roles=[set(candidates[i]["trace"].get("reviewed_aspects") or []) for i in run]
        def edge(a,b):
            lexical=min(3,len(profiles[a]&profiles[b]))
            editorial=int("PROCESS" in roles[a] and "SIGNIFICANCE" in roles[b])-int("SIGNIFICANCE" in roles[a] and "PROCESS" in roles[b])
            return lexical+editorial
        weights=[[edge(a,b) for b in range(n)] for a in range(n)]
        original=tuple(range(n)); initial=sum(weights[a][b] for a,b in zip(original,original[1:]))
        # DP: (visited mask, final index) -> score, original-index tuple.
        # Lexicographic tie-breaker preserves stable source order.
        states={(1,0):(0,(0,))}
        for mask in range(1,1<<n):
            for last in range(n):
                if (mask,last) not in states:
                    continue
                score,path=states[mask,last]
                for nxt in range(1,n):
                    if mask & (1<<nxt):
                        continue
                    key=(mask | (1<<nxt),nxt)
                    candidate=(score+weights[last][nxt],path+(nxt,))
                    prev=states.get(key)
                    if prev is None or candidate[0]>prev[0] or (candidate[0]==prev[0] and candidate[1]<prev[1]):
                        states[key]=candidate
        best=min((v for (mask,_),v in states.items() if mask==(1<<n)-1),key=lambda v:(-v[0],v[1]))
        metrics["score_before"]+=initial
        metrics["score_after"]+=max(initial,best[0])
        if best[0]<=initial:
            return run
        result=[run[j] for j in best[1]]
        metrics["reordered_runs"]+=1
        metrics["moved_claims"]+=sum(a!=b for a,b in zip(run,result))
        return result
    result=[]; run=[]; scope=None
    for i in delivery_order:
        row=candidates[i]; current=(row["subject"],row["facet"])
        allowed=eligible(i)
        if not allowed or current!=scope:
            result.extend(optimize(run));run=[]
        if allowed:
            run.append(i);scope=current
        else:
            result.append(i);scope=None
    result.extend(optimize(run))
    return result,metrics
