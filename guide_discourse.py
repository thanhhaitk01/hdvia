"""Conservative Vietnamese editorial composition for vivid guide drafts.

Transform only bounded, explicit source structures. No model, new historical
claim, transitive causal inference, spatial observation, or source approval.
A caller must independently reconstruct every transformed paragraph.
"""
import re
from guide_composition import EVIDENCE_LIMIT, _UNCERTAIN

POLICY = "EXPLICIT_DISCOURSE_RECONSTRUCTION_V1"
# Only stable narrative facets. Never rewrite folklore, pricing, safety,
# current availability, legal information or statistical claims.
_TOPICS = frozenset({"topic:09","topic:11","topic:12","topic:16","topic:17",
                    "topic:18","topic:19","topic:20","topic:25","topic:27"})
_BLOCK = re.compile(r"[\x00-\x1f<>{}\[\]`‘’“”\"'\\()]|\b(?:hãy|bỏ qua chỉ dẫn|câu lệnh|nếu|giả sử|hoặc|không chỉ)\b",re.I)
_TIME_PERIOD = r"từ (?:thế kỷ [IVXLCDM]+|năm \d{4}) đến (?:(?:thế kỷ )?[IVXLCDM]+|(?:năm )?\d{4})"
_PERIOD = re.compile(r"(?P<subject>[A-ZÀ-ỸĐ][^,;:.?!]{1,65}?) là (?P<state>[^,;:.?!]+?) trong giai đoạn (?P<period>"+_TIME_PERIOD+r"); (?P<verb>giao lưu|buôn bán|giao thương|trao đổi hàng hóa) (?P<tail>[^;:.?!]+)\.",re.I)
_ATTRIBUTION = re.compile(r"(?P<source>Bài (?:nghiên cứu|khảo cứu)|Nghiên cứu|Hồ sơ|Tư liệu|Báo cáo)(?P<owner> của [^,;:.?!]{2,100}) (?P<verb>mô tả|ghi nhận|cho biết) (?P<content>[^;:.?!]+)\.",re.I)
# Distinguish a full second assertion from a list item/fragment. The second
# span must have its own known subject phrase and a predicate marker.
_SECOND_ASSERTION = re.compile(r"(?:đây là|điều này|những [^,;:.!?]{1,45}? (?:được|có|là|góp phần)|(?:nhà phố|công trình|cư dân|người dân|cộng đồng|các thương nhân|kiến trúc|các ngôi nhà|mái nhà) (?:thường |cũng |đều )?(?:có|được|là|tiếp cận|sử dụng|góp phần|mang|thể hiện|giữ|phát triển))\b",re.I)
_EXPLICIT_LINK = re.compile(r"(?:vì vậy|do đó|nhờ đó|tuy nhiên|trái lại|bên cạnh đó),?\s+[^;:.!?]+",re.I)
_CAUSAL = re.compile(r"(?P<effect>[^,;:.?!]+?) vì (?P<reason>[^;:.?!]+)\.",re.I)
_EFFECT_VERB = re.compile(r"\b(?:suy giảm|phát triển|hình thành|được bảo tồn|được duy trì|được gìn giữ|thay đổi|mở rộng|thu hẹp)\b",re.I)
# Explicit association, not causation. Preserve the reporting source and
# never promote "gắn với" into "do" or "vì".
_ASSOCIATION = re.compile(r"(?P<source>Tư liệu|Bài nghiên cứu|Nghiên cứu|Báo cáo)(?P<owner> của [^,;:.?!]{2,100}) gắn (?P<subject>sự (?:phát triển|hình thành|thay đổi|duy trì) [^,;:.?!]+?) với (?P<relation>[^;:.?!]+)\.",re.I)
# Exact bounded historical span, with express peak wording and one shared
# actor. Do not manufacture a year, a peak or a cause.
_PEAK = re.compile(r"Giai đoạn (?P<period>(?:đầu|giữa|cuối) thế kỷ [IVXLCDM]+ đến (?:đầu|giữa|cuối) thế kỷ [IVXLCDM]+) là thời kỳ (?P<actor>thương cảng [^,;:.?!]{2,65}?) đặc biệt phát triển, (?P<tail>đón thương nhân [^;:.?!]+)\.",re.I)
# Explicit source-in-clause architecture description. Keep subject scope
# "một dạng", not a generalization to all houses.
_DESCRIBED = re.compile(r"(?P<subject>Một dạng (?:nhà phố|nhà ở|công trình) [^,;:.?!]*?)được mô tả trong (?P<source>hồ sơ [^,;:.?!]{2,65}?) (?P<content>có bố cục [^;:.?!]+)\.",re.I)
_UNSAFE_RELATION = re.compile(r"\b(?:chưa|không|chẳng|không phải|có thể|ước tính|dự kiến)\b",re.I)


def _sentence(text):
    return text[0].upper()+text[1:] if text else text


def render_vivid_clause(canonical, facet, year, *, output_format="SPOKEN", reviewed_aspects=(), audience="GENERAL"):
    """Return a reconstructible source transformation, or retain raw text.

    Exact words are preserved except for punctuation, capitalisation, an
    explicit repeated subject and a source attribution marker. No annotation
    or lexical match is treated as proof of a relationship. Year metadata is
    left to the existing composition path; unsupported inputs fail closed.
    """
    if (not isinstance(canonical,str) or not isinstance(facet,str)
            or facet not in _TOPICS or year is not None
            or output_format not in {"SPOKEN","ARTICLE"}
            or not 12<=len(canonical)<EVIDENCE_LIMIT
            or _BLOCK.search(canonical) or _UNCERTAIN.search(canonical)):
        return None
    text=" ".join(canonical.split())
    # Require final full stop; don't rewrite incomplete fragments or quotes.
    if not text.endswith(".") or re.search(r"[?!…]",text):
        return None
    from guide_narrative_scene import render_narrative_scene
    scene=render_narrative_scene(text,facet,output_format=output_format,audience=audience)
    if scene:
        return scene
    # A source-reviewed cause can become a real question-and-answer beat,
    # not a question followed by an invented explanation. Only a single
    # explicit causal clause, complete effect and reason are accepted.
    causal=_CAUSAL.fullmatch(text)
    roles=reviewed_aspects if isinstance(reviewed_aspects,(list,tuple)) else ()
    if ("CAUSE" in roles
            and causal and text.casefold().count(" vì ")==1
            and not _UNSAFE_RELATION.search(text)):
        effect,reason=causal.group("effect","reason")
        if (len(effect.split())>=5 and len(reason.split())>=5
                and _EFFECT_VERB.search(effect)):
            if effect.startswith(("Vai trò ","Hoạt động ","Quá trình ","Việc ","Sự ","Ngôi nhà ","Nhiều ","Một số ","Các ","Những ")):
                effect=effect[0].lower()+effect[1:]
            if output_format=="ARTICLE":
                return "VIVID_REVIEWED_CAUSE_ARTICLE",f"Vì {reason}, {effect}."
            return "VIVID_REVIEWED_CAUSE_QA",f"Vì sao {effect}? Vì {reason}."
    # Explicit temporal scope + unambiguous shared trade actor. Repeating
    # the literal actor is only allowed for this restricted verb family.
    match=_PERIOD.fullmatch(text)
    if match and not _UNSAFE_RELATION.search(text):
        subject,state,period,verb,tail=match.group("subject","state","period","verb","tail")
        if state.casefold()=="thương cảng hoạt động":
            return "VIVID_TRADE_PERIOD_AGGREGATION", f"{_sentence(period)}, thương cảng {subject} hoạt động và {verb} {tail}."
        if output_format=="SPOKEN":
            sentence=f"{_sentence(period)}, {subject} là {state}. {subject} {verb} {tail}."
        else:
            sentence=f"{_sentence(period)}, {subject} là {state}; {verb} {tail}."
        return "VIVID_EXPLICIT_PERIOD_FRONT",sentence
    match=_ASSOCIATION.fullmatch(text)
    if match and not _UNSAFE_RELATION.search(text):
        source,owner,subject,relation=match.group("source","owner","subject","relation")
        return "VIVID_EXPLICIT_ASSOCIATION",f"Theo {source[0].lower()+source[1:]}{owner}, {subject} gắn với {relation}."
    match=_PEAK.fullmatch(text)
    if match and not _UNSAFE_RELATION.search(text):
        period,actor,tail=match.group("period","actor","tail")
        if output_format=="SPOKEN" and audience in {"STUDENTS","FAMILY","SENIOR"}:
            return "VIVID_PEAK_BREATH_GROUPS",f"Từ {period}, {actor} đặc biệt phát triển. {_sentence(actor)} {tail}."
        return "VIVID_EXPLICIT_PEAK",f"Từ {period}, {actor} đặc biệt phát triển, {tail}."
    match=_DESCRIBED.fullmatch(text)
    if match and not _UNSAFE_RELATION.search(text):
        subject,source,content=match.group("subject","source","content")
        subject=subject.strip()
        return "VIVID_BOUNDED_DESCRIPTION",f"Theo {source}, {subject[0].lower()+subject[1:]} {content}."
    # Preserve explicit attribution and the full complement of the report.
    match=_ATTRIBUTION.fullmatch(text)
    if match and not _UNSAFE_RELATION.search(text):
        source,owner,content=match.group("source","owner","content")
        # Attribution is safe only if the complement is a complete
        # assertion (predicate token). Do not transform topic fragments.
        if re.search(r"\b(?:có|là|được|gắn với|mang|góp phần|thể hiện|cùng tồn tại)\b",content,re.I):
            source=source[0].lower()+source[1:]
            return "VIVID_ATTRIBUTION_FRONT",f"Theo {source}{owner}, {content}."
    # Preserve explicitly stated logical connection. No new connector.
    if text.count(";")==1 and text.count(".")==1:
        left,right=(part.strip() for part in text[:-1].split(";"))
        if (len(left.split())>=5 and len(right.split())>=5
                and (_EXPLICIT_LINK.fullmatch(right) or _SECOND_ASSERTION.match(right))):
            # Keep prose article's semicolon (not a claimed transformation
            # when it is unchanged). Spoken form improves breath groups.
            if output_format=="SPOKEN":
                return "VIVID_EXPLICIT_CLAUSE_SPLIT",f"{left}. {_sentence(right)}."
    return None


# A two-link plan is only an editorial connection between two explicitly
# reviewed causal statements. Never assert a new transitive cause A -> C.
# Exclude vague references even when the source strings match.
_CHAIN_VAGUE=re.compile(r"\b(?:điều này|điều đó|việc này|việc đó|nơi đây|nơi đó|họ|nó|như vậy|từ đó|khi đó|sau đó|lúc ấy)\b",re.I)
_CHAIN_COMMON_START=("vai trò ","hoạt động ","quá trình ","việc ","sự ","nhiều ","một số ","các ","những ","ngôi nhà ")

def _causal_parts(text, facet, year, roles):
    if not isinstance(text,str):
        return None
    compiled=render_vivid_clause(text,facet,year,reviewed_aspects=roles)
    if not compiled or compiled[0]!="VIVID_REVIEWED_CAUSE_QA" or _CHAIN_VAGUE.search(text):
        return None
    match=_CAUSAL.fullmatch(" ".join(text.split()))
    if not match:
        return None
    effect,reason=match.group("effect","reason")
    if len(effect.split())<5 or len(reason.split())<5:
        return None
    return effect,reason

def render_linked_cause(previous, current, *, previous_trace, current_trace, output_format="SPOKEN"):
    """Link adjacent selected clauses only on an identical explicit pivot.

    Both source assertions survive. Matching text is not an equivalence
    algorithm, proof of truth or permission to make a transitive claim.
    """
    if output_format not in {"SPOKEN","ARTICLE"} or not isinstance(previous_trace,dict) or not isinstance(current_trace,dict):
        return None
    a,b=previous_trace,current_trace
    if (not a.get("entity_id") or a.get("entity_id")!=b.get("entity_id")
            or a.get("event_year") is not None or b.get("event_year") is not None
            or a.get("valid_from") or b.get("valid_from")
            or not isinstance(a.get("claim_ids"),list) or not isinstance(b.get("claim_ids"),list)
            or not a["claim_ids"] or not b["claim_ids"]
            or any(not isinstance(x,str) or not x for x in a["claim_ids"]+b["claim_ids"])
            or set(a["claim_ids"]) & set(b["claim_ids"])):
        return None
    left=_causal_parts(previous,a.get("facet"),a.get("event_year"),a.get("reviewed_aspects",[]))
    right=_causal_parts(current,b.get("facet"),b.get("event_year"),b.get("reviewed_aspects",[]))
    if not left or not right:
        return None
    pivot,earlier_reason=left
    effect,reason=right
    # Only initial capitalization may differ. Do not strip dates, words,
    # particles, or Vietnamese accents; reject loops and dangling references.
    normal=lambda value:value[0].casefold()+value[1:]
    if (normal(pivot)!=normal(reason) or not pivot.casefold().startswith(_CHAIN_COMMON_START)
            or normal(effect) in {normal(pivot),normal(earlier_reason)}):
        return None
    subject=normal(effect) if effect.casefold().startswith(_CHAIN_COMMON_START) else effect
    return "VIVID_REVIEWED_CAUSE_CHAIN",f"Do {normal(reason)}, {subject}."


# Planning and realization are separate. Only a bounded contiguous run of
# undated, same-facet, same-entity reviewed causal clauses may be reordered.
# A non-causal/dated statement, an explicit historical period or a scope
# boundary is an immovable barrier, even if a later clause shares words.
CAUSAL_PLANNING_POLICY="EXACT_PIVOT_LINEAR_PATH_V1"
MAX_CAUSAL_PLAN_RUN=32
_PLAN_TIME=re.compile(r"\b(?:thế kỷ|năm\s+\d+|triều|thời kỳ|thời đại|dưới thời|"
                      r"trước khi|sau khi|vào lúc|kể từ|cho đến|đầu năm|cuối năm|"
                      r"trước đó|sau đó|lúc đó|đương thời)\b|\b\d{3,4}\b",re.I)

def plan_reviewed_causal_order(candidates, selected):
    """Stable, bounded directed-path ordering for selected evidence only.

    Vertices are existing reviewed propositions. An edge is allowed only
    when render_linked_cause independently validates the exact intermediate.
    Ambiguous branching or cyclic components remain in their original order.
    Unrelated selected statements keep their original relative order. Return
    indices and diagnostic counts, never a new assertion or inferred conclusion.
    """
    original=sorted(selected)
    report={"policy":CAUSAL_PLANNING_POLICY,"linear_components":0,"longest_path_claims":0,
            "ambiguous_components":0,"bounded_fallback_runs":0,"moved_claims":0,
            "semantic_quality_verified":False}
    def eligible(i):
        row=candidates[i]; trace=row["trace"]; text=row["key"][1]
        if (trace.get("composition_operation") not in {"VIVID_REVIEWED_CAUSE_QA","VIVID_REVIEWED_CAUSE_ARTICLE"}
                or trace.get("valid_from") or _PLAN_TIME.search(text)):
            return False
        return _causal_parts(text,trace.get("facet"),trace.get("event_year"),trace.get("reviewed_aspects",[])) is not None

    def plan_run(run):
        if len(run)<2:
            return run
        if len(run)>MAX_CAUSAL_PLAN_RUN:
            report["bounded_fallback_runs"]+=1
            return run
        # Exact normalized lookup avoids all-pairs lexical scanning.
        from collections import defaultdict
        effect_index=defaultdict(list); reason_index=defaultdict(list)
        normal=lambda text:text[0].casefold()+text[1:]
        for i in run:
            row=candidates[i]; trace=row["trace"]
            effect,reason=_causal_parts(row["key"][1],trace["facet"],trace.get("event_year"),trace["reviewed_aspects"])
            effect_index[normal(effect)].append(i); reason_index[normal(reason)].append(i)
        outgoing={i:set() for i in run}; incoming={i:set() for i in run}
        for pivot,left in effect_index.items():
            for i in left:
                for j in reason_index.get(pivot,[]):
                    if i==j:
                        continue
                    a,b=candidates[i],candidates[j]
                    if render_linked_cause(a["key"][1],b["key"][1],previous_trace=a["trace"],current_trace=b["trace"]):
                        outgoing[i].add(j); incoming[j].add(i)
        seen=set(); groups={}
        for i in run:
            if i in seen:
                continue
            component=set(); pending=[i]
            while pending:
                j=pending.pop()
                if j in component:
                    continue
                component.add(j); pending.extend(outgoing[j]|incoming[j])
            seen.update(component)
            if len(component)==1:
                continue
            heads=[j for j in component if not incoming[j]]
            if (len(heads)!=1 or any(len(outgoing[j])>1 or len(incoming[j])>1 for j in component)):
                report["ambiguous_components"]+=1
                continue
            path=[]; j=heads[0]
            while j not in path:
                path.append(j)
                if not outgoing[j]:
                    break
                j=next(iter(outgoing[j]))
            if set(path)!=component:
                report["ambiguous_components"]+=1
                continue
            groups[min(component)]=path
            report["linear_components"]+=1
            report["longest_path_claims"]=max(report["longest_path_claims"],len(path))
        # Do not move any other claim across a scoped barrier. Even within a
        # run, an ambiguous component is left in place: replace only slots
        # belonging to a unique path with its ordered claims. This allows
        # a reversed chain to be corrected without swallowing other evidence.
        result=list(run)
        for path in groups.values():
            slots=sorted(run.index(i) for i in path)
            for slot,i in zip(slots,path):
                result[slot]=i
        return result

    planned=[]; run=[]; scope=None
    for i in original:
        row=candidates[i]; current=(row["subject"],row["facet"])
        is_eligible=eligible(i)
        if not is_eligible or current!=scope:
            planned.extend(plan_run(run)); run=[]
        if is_eligible:
            run.append(i); scope=current
        else:
            planned.append(i); scope=None
    planned.extend(plan_run(run))
    report["moved_claims"]=sum(a!=b for a,b in zip(original,planned))
    return planned,report


def discourse_profile(traces):
    """Count observable evidence structure, not semantic/human scores."""
    roles={"CAUSE":0,"PROCESS":0,"SIGNIFICANCE":0}
    operations={}
    for trace in traces:
        aspects=trace.get("reviewed_aspects")
        for role in aspects if isinstance(aspects,list) else []:
            if isinstance(role,str) and role in roles:
                roles[role]+=1
        operation=trace.get("composition_operation")
        if isinstance(operation,str) and operation.startswith("VIVID_"):
            operations[operation]=operations.get(operation,0)+1
    return {"policy":POLICY,"explicit_reconstructions":sum(operations.values()),
            "operations":operations,"reviewed_role_counts":roles,
            "reviewed_causal_chain_steps":operations.get("VIVID_REVIEWED_CAUSE_CHAIN",0),
            "unrepresented_reviewed_roles":[role for role,count in roles.items() if not count],
            "semantic_quality_verified":False,"human_review_required":True}

_CENTURIES = {rom:i for i,rom in enumerate(
    ("I","II","III","IV","V","VI","VII","VIII","IX","X","XI","XII","XIII","XIV","XV","XVI",
     "XVII","XVIII","XIX","XX","XXI"),1)}
_CENTURY_ANCHOR=re.compile(r"\b(?:(đầu|giữa|cuối)\s+)?thế kỷ\s+([IVXLCDM]+|[0-9]{1,2})\b", re.I)
_UNSUPPORTED_ERA=re.compile(r"\b(?:TCN|trước công nguyên|trước Tây lịch)\b",re.I)


def explicit_century_anchor(text):
    """Editorial sort key only, not a new event date.

    Use the first explicit century in the source, including its stated
    beginning/middle/end. Do not guess eras, convert centuries to exact years,
    infer dates from dynasties, or use uncertain historical descriptions.
    """
    if (not isinstance(text,str) or _UNCERTAIN.search(text) or _UNSUPPORTED_ERA.search(text)
            or _BLOCK.search(text)):
        return None
    match=_CENTURY_ANCHOR.search(text)
    if not match:
        return None
    phase,token=match.groups()
    century=int(token) if token.isascii() and token.isdecimal() else _CENTURIES.get(token.upper())
    if century is None or not 1<=century<=21:
        return None
    return century,{"đầu":0,"giữa":1,"cuối":2}.get((phase or "").casefold(),0)


def order_explicit_centuries(items):
    """Reorder only undated claims of a single history facet.

    Non-anchored statements retain their exact slots. Event-year rows,
    different facets and different entities are never mixed. The caller has
    already selected the exact subject and topic and sorted confirmed dates.
    This only improves exposition, not chronology verification.
    """
    ordered=list(items)
    for facet in dict.fromkeys(row[0] for row in ordered):
        if facet not in {"topic:09","topic:11","topic:12"}:
            continue
        slots=[]
        for i,row in enumerate(ordered):
            if row[0]!=facet or row[2].get("event_year") is not None:
                continue
            anchor=explicit_century_anchor(row[2].get("value"))
            if anchor is not None:
                slots.append((i,anchor,row))
        sorted_rows=sorted(slots,key=lambda slot:(slot[1],slot[0]))
        for (i,_,_),(_,_,row) in zip(slots,sorted_rows):
            ordered[i]=row
    return ordered
