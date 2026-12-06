"""Evidence-bound synthesis for HDVIA 3.0.

Multiple independently keyed facts are not automatically contradictions.
An unkeyed legacy claim stays conservative. Counts cannot use arbitrary
claim keys to bypass conflicts. No causal relationships are inferred.
"""
from __future__ import annotations
from collections import defaultdict
import re
from knowledge_recognition import normalize

VERSION="3.0-synthesis-1"
# Only reviewed atomic facts with explicit semantic keys may compose.
# No free-text similarity is used to infer two facts are compatible.

def collect_facet(rows, value_for_row, facet):
    slots=defaultdict(list)
    for row in rows:
        value=value_for_row(row)
        if not value: continue
        raw=row.get("claim_slot")
        slot=raw if isinstance(raw,str) and re.fullmatch(r"[a-z][a-z0-9_:-]{0,79}",raw) else "__legacy__"
        # Numeric/demographic claims refer to the same requested measure.
        # Different values must not escape conflict checking via a new slot.
        if facet=="topic:31" or facet.startswith("topic:31/"):
            slot="__measure__"
        slots[slot].append((value,row))
    facts=[];conflicts=[]
    # Mixing unstructured facet-level prose with keyed claims has not been
    # reconciled. Keep a conservative conflict boundary rather than claiming
    # compatibility merely because the rows have different storage keys.
    if "__legacy__" in slots and len(slots)>1:
        values={normalize(v) for items in slots.values() for v,_ in items}
        if len(values)>1:
            return [],["__unreconciled__"]
    for slot,items in slots.items():
        unique={}
        for value,row in items:
            # Exact text comparison (with whitespace normalization only)
            # preserves distinctions such as dates, units and punctuation.
            key=" ".join(value.split())
            if facet=="topic:31/population_total" and type(row.get("value")) is int:
                key=(key,row["value"])  # rounded presentation must not hide numeric conflicts
            if key not in unique: unique[key]=[value,[]]
            unique[key][1].append(row)
        if len(unique)!=1:
            conflicts.append(slot)
            continue
        value,records=next(iter(unique.values()))
        years={r.get("event_year") for r in records if type(r.get("event_year")) is int and 1<=r["event_year"]<=9999}
        event_year=next(iter(years)) if len(years)==1 else None
        facts.append({"slot":slot,"value":value,"event_year":event_year,
                      "claim_ids":list(dict.fromkeys(r["knowledge_id"] for r in records if r.get("knowledge_id"))),
                      "source_urls":list(dict.fromkeys(s for r in records for s in (r.get("sources") or []) if isinstance(s,str) and s.startswith("https://"))),
                      "source":"HDVIA Verified Knowledge Warehouse"})
    # Chronology is based only on explicitly reviewed event years, not
    # guessed from years appearing inside unrelated prose.
    facts.sort(key=lambda x:(x["event_year"] is None,x["event_year"] or 0,x["slot"]))
    return facts,conflicts

def render_sections(plan, sections):
    """Arrange by subject, or by comparable topic for comparison.
    Exact repeated text is shown once per entity, without losing coverage."""
    lines=[]
    script=plan["action"]=="GUIDE_SCRIPT"
    compare=plan["action"]=="COMPARE"
    if script: lines.append("Dàn ý thuyết minh theo thông tin hiện có:")
    elif compare: lines.append("Đối chiếu theo cùng các chủ đề:")
    seen={}
    grouped=defaultdict(list)
    for sec in sections:
        grouped[sec["label"] if compare else sec["entity_id"]].append(sec)
    for key,items in grouped.items():
        lines.append((key if compare else items[0]["subject"])+":")
        for sec in items:
            values=[]
            label=sec["subject"] if compare else sec["label"]
            for fact in sec["facts"]:
                norm=" ".join(fact["value"].split())
                k=(sec["entity_id"],norm)
                if k in seen:
                    ref=seen[k]
                    if ref!=sec["label"]: values.append("Nội dung đã trình bày ở mục "+ref+".")
                    continue
                seen[k]=sec["label"]
                prefix=str(fact["event_year"])+": " if fact.get("event_year") is not None else ""
                values.append(prefix+fact["value"])
            if values: lines.append("• "+label+": "+"\n  ".join(dict.fromkeys(values)))
            if not values and not sec["facts"] and compare:
                lines.append("• "+label+": Chưa đủ dữ liệu để đối chiếu.")
    return lines
