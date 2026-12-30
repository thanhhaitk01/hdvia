"""A bounded question–context–answer story arc for long spoken drafts.

The opening question and the later payoff reconstruct the SAME reviewed
causal source. The five phases describe actual body segments, not an
assertion of literary quality or measured speaking time.
"""
from guide_discourse import render_vivid_clause, _CHAIN_VAGUE

POLICY = "EVIDENCE_QUESTION_PAYOFF_ARC_V1"
OPERATION = "VIVID_REVIEWED_CAUSE_PAYOFF"

def render_arc_pair(raw, trace, audience):
    if (not isinstance(raw,str) or not isinstance(trace,dict) or trace.get("valid_from")
            or _CHAIN_VAGUE.search(raw)):
        return None
    compiled=render_vivid_clause(raw,trace.get("facet"),trace.get("event_year"),
                                output_format="SPOKEN",reviewed_aspects=trace.get("reviewed_aspects",[]))
    if not compiled or compiled[0]!="VIVID_REVIEWED_CAUSE_QA":
        return None
    question, separator, reason=compiled[1].partition("? Vì ")
    if not separator or not question.startswith("Vì sao ") or not reason.endswith("."):
        return None
    greetings={"FAMILY":"Cả gia đình thử nghĩ xem, ","STUDENTS":"Các em thử nghĩ xem, ",
               "SPECIALIST":"Xin bắt đầu bằng một câu hỏi: "}
    greeting=greetings.get(audience,"Thưa quý khách, ")
    question=question if audience=="SPECIALIST" else question[0].lower()+question[1:]
    return greeting+question+"?", "Trở lại câu hỏi ban đầu: "+" ".join(raw.split())

def choose_arc(candidates, delivery_order, selected, audience):
    order=[i for i in delivery_order if i in selected]
    if len(order)<6 or len({candidates[i]["subject"] for i in order})!=1:
        return None
    # Keep at least two preceding and two following selected claims, and
    # prefer the first eligible history cause near the opening half.
    for pos in range(2,min(len(order)-2,(len(order)+1)//2+1)):
        i=order[pos]; row=candidates[i]
        if row["trace"].get("composition_operation")!="VIVID_REVIEWED_CAUSE_QA":
            continue
        pair=render_arc_pair(row["key"][1],row["trace"],audience)
        if pair:
            return i,pair
    return None

def arc_profile(body, traces):
    """Derive actual five-phase word budgets from one traced payoff."""
    targets=[i for i,t in enumerate(traces) if t.get("composition_operation")==OPERATION]
    if len(targets)!=1 or not 2<=targets[0]<len(traces)-2:
        return None
    # Single subject, no headings or extra reflective filler in arc mode.
    if len(body)!=len(traces)+2 or len({t.get("entity_id") for t in traces})!=1:
        return None
    i=targets[0]+1
    end=i+1
    if (targets[0]+1<len(traces) and traces[targets[0]+1].get("composition_operation")=="VIVID_REVIEWED_CAUSE_CHAIN"
            and traces[targets[0]+1].get("causal_chain_from")==traces[targets[0]].get("value_sha256")):
        end+=1
    # Treat the final preserved claim and thanks as the closing beat, so
    # the conclusion includes a substantive source rather than only thanks.
    phase_parts=[body[:1],body[1:i],body[i:end],body[end:-2],body[-2:]]
    if not phase_parts[3]:
        phase_parts=[body[:1],body[1:i],body[i:end],body[end:-1],body[-1:]]
    units=[sum(len(p.split()) for p in phase) for phase in phase_parts]
    if any(not n for n in units):
        return None
    tr=traces[targets[0]]
    return {"policy":POLICY,"target_digest":tr["value_sha256"],"claim_ids":tr["claim_ids"],
            "phases":[{"role":role,"units":n} for role,n in zip(
                ("OPEN_QUESTION","BACKGROUND","PAYOFF","DETAIL_AND_VALUE","CLOSING"),units)],
            "actual_speaking_time_verified":False,"editorial_quality_verified":False}

def order_time_mentions(candidates, delivery_order, selected):
    """Reorder only anchored slots within each historical/heritage facet.

    The first explicit time expression is an editorial key, NOT an
    event-year assertion. Unanchored and event-year rows stay in place.
    """
    import re
    from guide_discourse import _CENTURY_ANCHOR, _CENTURIES, _UNCERTAIN, _UNSUPPORTED_ERA, _BLOCK
    year_re=re.compile(r"\bnăm\s+(\d{4})\b",re.I)
    def anchor(row):
        text=row["key"][1]; trace=row["trace"]
        if (row["facet"] not in {"topic:09","topic:11","topic:12","topic:16"}
                or trace.get("event_year") is not None or trace.get("valid_from")
                or _UNCERTAIN.search(text) or _UNSUPPORTED_ERA.search(text) or _BLOCK.search(text)):
            return None
        century=_CENTURY_ANCHOR.search(text)
        year=year_re.search(text)
        if year and (not century or year.start()<century.start()):
            y=int(year[1])
            if not 1000<=y<=2099 or re.search(r"\b(?:công bố|xuất bản)\s*$",text[:year.start()],re.I):
                return None
            return y
        if century:
            phase,token=century.groups()
            number=int(token) if token.isascii() and token.isdecimal() else _CENTURIES.get(token.upper())
            if number is not None and 1<=number<=21:
                return (number-1)*100+1+{"đầu":0,"giữa":33,"cuối":66}.get((phase or "").casefold(),0)
        return None
    result=list(delivery_order)
    scopes={}
    for slot,i in enumerate(result):
        if i in selected:
            row=candidates[i]
            key=anchor(row)
            if key is not None:
                scopes.setdefault((row["subject"],row["facet"]),[]).append((slot,key,i))
    for slots in scopes.values():
        for (slot,_,_),(_,_,i) in zip(slots,sorted(slots,key=lambda x:(x[1],x[0]))):
            result[slot]=i
    return result

def connect_arc_consequence(candidates, delivery_order, selected, target):
    """Bring a unique exact linked consequence to the start of its facet.

    No crossing of intervening unrelated facets or subjects, no new causal
    assertion. Only move it inside its existing immediately following facet.
    """
    from guide_discourse import render_linked_cause
    slots=[pos for pos,i in enumerate(delivery_order) if i in selected]
    order=[delivery_order[pos] for pos in slots]
    if target not in order:
        return delivery_order
    pos=order.index(target)
    if pos+1>=len(order):
        return delivery_order
    source=candidates[target]; following=candidates[order[pos+1]]
    if (source["subject"]!=following["subject"] or source["facet"]==following["facet"]):
        return delivery_order
    compatible=[]
    for j in range(pos+1,len(order)):
        row=candidates[order[j]]
        if (row["subject"],row["facet"])!=(following["subject"],following["facet"]):
            break
        if render_linked_cause(source["key"][1],row["key"][1],
                previous_trace=source["trace"],current_trace=row["trace"],output_format="SPOKEN"):
            compatible.append(j)
    if len(compatible)!=1:
        return delivery_order
    order.insert(pos+1,order.pop(compatible[0]))
    result=list(delivery_order)
    for slot,i in zip(slots,order):
        result[slot]=i
    return result
