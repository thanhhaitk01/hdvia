"""Offline, evidence-bound Language Core candidate.

No model calls, persistent conversation memory, or publication. The overview
renderer is deterministic; model-authored paraphrases need semantic review.
"""
from collections import defaultdict
import re
import unicodedata
from answer_focus import question_focus, request_phrase

LABELS = {"overview":"", "topic:09":"Về lịch sử", "topic:18":"Bản sắc văn hóa",
          "topic:27":"Nét kiến trúc", "topic:26":"Về ẩm thực, có thể kể đến",
          "topic:36":"Những điểm bạn có thể tìm hiểu thêm", "topic:01":"Vị trí địa lý",
          "topic:02":"Đặc điểm địa hình", "topic:08":"Thiên nhiên", "topic:16":"Di tích và di sản",
          "topic:25":"Làng nghề", "topic:40":"Trải nghiệm và tuyến du lịch"}

def words(value):
    return re.findall(r'[^\W_]+', unicodedata.normalize('NFC', str(value or '')).casefold())

def response_plan(question, intent):
    """Advisory plan only: never override the upstream intent or evidence gate."""
    causal = request_phrase(question, "vì sao", "tại sao", "nguyên nhân")
    explicit_detail = request_phrase(question, "chi tiết", "chuyên sâu", "phân tích", "giải thích", "quá trình", "các mốc")
    brief = request_phrase(question, "ngắn gọn", "tóm tắt", "trả lời nhanh")
    if intent in {'GUIDE_SCRIPT','ITINERARY','COMPARE','PLAN_B'}:
        style = {'GUIDE_SCRIPT':'NARRATIVE','ITINERARY':'ACTION_PLAN','COMPARE':'COMPARISON','PLAN_B':'ACTION_PLAN'}[intent]
    elif causal: style = 'EXPLANATION'
    elif intent == 'HISTORY' and explicit_detail: style = 'CHRONOLOGY'
    elif brief: style = 'DIRECT'
    elif intent in {'ROUTE','WEATHER','RISK','CURRENT_STATUS','SERVICE'}: style = 'ACTIONABLE_FACTS'
    elif explicit_detail: style = 'DETAILED'
    elif request_phrase(question, 'những', 'như thế nào', 'đặc điểm', 'điểm nào', 'giá trị', 'vai trò'): style = 'TOPIC_OVERVIEW'
    else: style = 'DIRECT_FIRST'
    return {'style':style, 'depth':'BRIEF' if brief else ('DEEP' if explicit_detail or causal or intent=='GUIDE_SCRIPT' else 'STANDARD'),
            'needs_reviewed_causal_link':causal, 'intent':intent,
            'question_focus':question_focus(question,intent), 'publication_authorized':False}

def resolve_followup(question, recognition, previous, *, current_session_id):
    """Advisory handoff; previous must be trusted server-side conversation state.

    Caller must authenticate the session, and validate ID/scope before retrieval.
    Never borrow facts, carry an ambiguous entity, or persist question text.
    """
    if not isinstance(recognition, dict) or not isinstance(previous, dict): return None
    if not current_session_id or previous.get('session_id') != current_session_id: return None
    if recognition.get('status') != 'UNRESOLVED' or recognition.get('entities') or recognition.get('ambiguities') or recognition.get('unresolved_specific'): return None
    if previous.get('status') != 'RECOGNIZED': return None
    ids = previous.get('entity_ids')
    if not isinstance(ids, list) or len(ids)!=1 or not isinstance(ids[0],str) or not ids[0].strip(): return None
    q = ' '.join(words(question))
    # Only very explicit reference to the previously mentioned subject.
    if not re.search(r'^(?:còn|vậy) (?:nơi đó|địa điểm đó|điểm này|nhân vật đó|món đó)(?: |$)', q): return None
    # Refuse an embedded new explicit destination cue, even if unrecognized.
    if re.search(r'\b(?:ở|tại|đến|sang|so với|thay bằng)\b', q): return None
    return {'entity_id':ids[0], 'policy':'RECHECK_SCOPE_BEFORE_RETRIEVAL'}

def collect_display_facts(sections):
    """Deduplicate exact repeated display facts by subject, slot and time.
    Do not merge similar sentences or independently scoped claims.
    """
    groups = {}
    seen = set()
    for sec in sections:
        for fact in sec['facts']:
            value = ' '.join(fact['value'].split())
            year = fact.get('event_year')
            # Same scope including semantic slot and exact text. Preserve distinct facts.
            # Display deduplication only: coverage and evidence remain in the
            # original synthesis sections, including independently selected facets.
            key = (sec['entity_id'],fact.get('slot'),year,value)
            if not value or key in seen: continue
            seen.add(key)
            subject, facets = groups.setdefault(sec['entity_id'], (sec['subject'],{}))
            label, facts = facets.setdefault(sec['facet'], (LABELS.get(sec['facet'],sec['label']),[]))
            facts.append((year,value))
    return groups

def compose_overview(sections):
    """Controlled natural language composition; no unsupported paraphrasing."""
    blocks=[]
    for subject,facets in collect_display_facts(sections).values():
        paragraphs=[subject+':']
        for facet in sorted(facets,key=lambda f:f!='overview'):
            label,facts=facets[facet]
            timeline=facet=='topic:09' and len(facts)>1 and all(type(y) is int and 1<=y<=9999 for y,_ in facts)
            if timeline: facts=sorted(facts,key=lambda p:p[0])
            values=[]
            for year,value in facts:
                if year is not None and not re.match(r'^(?:năm\s+)?'+re.escape(str(year))+r'\b',value,re.I):
                    value=str(year)+': '+value
                values.append(value if value.endswith(('.','!','?','…')) else value+'.')
            if timeline:
                paragraphs.append((label+':\n' if label else '')+'\n'.join('• '+v for v in values))
            else:
                chunks=[' '.join(values[i:i+2]) for i in range(0,len(values),2)]
                paragraphs.append((label+': ' if label else '')+'\n\n'.join(chunks))
        blocks.append('\n\n'.join(paragraphs))
    return '\n\n'.join(blocks).split('\n') if blocks else []


# These are literal comparison signals only. Equivalent representations can
# differ, and unchanged markers do not establish semantic equivalence.
_NUMBER_MARKER = r"(?<!\w)[+\-−]?\d+(?:[.,:/–-]\d+)*"
_NUMBER_UNIT = re.compile(
    r"(" + _NUMBER_MARKER + r")\s*(km²|km2|m²|m2|km/h|km|ha|mm|cm|m|kg|%|°c|vnd|đồng|người|năm|tháng|ngày|giờ|phút)(?!\w)")
_POLARITY = re.compile(r"\b(?:không|chưa|chẳng|không phải|không có)\b")
_UNCERTAINTY = re.compile(r"\b(?:có thể|ước tính|khoảng|dự kiến|chưa rõ|theo truyền thuyết|tương truyền|giai thoại)\b")


def draft_fidelity_flags(text, canonical):
    """Detect lexical drift within one claim, never certify a paraphrase."""
    from collections import Counter
    left=unicodedata.normalize("NFC",canonical).casefold()
    right=unicodedata.normalize("NFC",text).casefold()
    flags=[]
    if Counter(re.findall(_NUMBER_MARKER,left))!=Counter(re.findall(_NUMBER_MARKER,right)):
        flags.append("REVIEW_NUMBER_OR_DATE_CHANGE")
    if Counter(_NUMBER_UNIT.findall(left))!=Counter(_NUMBER_UNIT.findall(right)):
        flags.append("REVIEW_QUANTITY_UNIT_CHANGE")
    if Counter(_POLARITY.findall(left))!=Counter(_POLARITY.findall(right)):
        flags.append("REVIEW_POLARITY_CHANGE")
    if Counter(_UNCERTAINTY.findall(left))!=Counter(_UNCERTAINTY.findall(right)):
        flags.append("REVIEW_UNCERTAINTY_OR_LEGEND_CHANGE")
    return flags


def review_generated(candidate, reviewed):
    """Strict boundary for an OPTIONAL future text generator.

    Candidate must be a list of {id,text}. Reviewed is a trusted map of IDs to
    canonical fact statements. Exact matching checks fidelity only, not truth.
    Changed wording requires independent semantic validation; it is never auto-approved.
    No input authorizes publication. No generator is connected here.
    """
    if not isinstance(candidate,list) or not candidate or not isinstance(reviewed,dict) or not reviewed:
        return {'state':'REJECT_INVALID','publication_authorized':False}
    seen=set(); changed=False; findings=[]
    for row in candidate:
        if not isinstance(row,dict) or set(row)!={'id','text'} or not isinstance(row['id'],str) or not isinstance(row['text'],str):
            return {'state':'REJECT_INVALID','publication_authorized':False}
        cid=row['id']; value=row['text']
        if cid not in reviewed or cid in seen or not value.strip() or not isinstance(reviewed[cid],str):
            return {'state':'REJECT_UNKNOWN_OR_DUPLICATE','publication_authorized':False}
        seen.add(cid)
        differs = ' '.join(value.split()) != ' '.join(reviewed[cid].split())
        changed |= differs
        if differs:
            findings.append({'id':cid, 'flags':draft_fidelity_flags(value,reviewed[cid]),
                             'semantic_review_required':True})
    if seen!=set(reviewed): state='REJECT_MISSING_FACT'
    elif changed: state='HOLD_SEMANTIC_REVIEW'
    else: state='EXACT_FACTS_ONLY'
    return {'state':state,'publication_authorized':False,
            'semantic_verified':False,'review_findings':findings}

def repetition_flags(answer):
    """Lexical approximation, not semantic proof. Never delete near matches."""
    lines=[]
    for line in str(answer or '').splitlines():
        # Exclude known presentation heading, not arbitrary factual text.
        body=line.split(':',1)[1] if line.startswith('• ') and ': ' in line else line
        w=words(body)
        if len(w)>=8: lines.append((line,w))
    matches=[]
    for i,(_,a) in enumerate(lines):
        aa=set(zip(a,a[1:],a[2:]))
        for j,(_,b) in enumerate(lines[:i]):
            bb=set(zip(b,b[1:],b[2:]))
            if not aa or not bb: continue
            overlap=len(aa & bb)/min(len(aa),len(bb))
            if len(aa & bb)>=4 and overlap>=0.35: matches.append({'left':j,'right':i,'overlap':round(overlap,3)})
    return matches

def review_answer(row):
    text=str(row.get('answer') or '')
    plan=response_plan(row.get('question'),row.get('intent'))
    flags=[]
    if not text.strip(): flags.append('EMPTY')
    if repetition_flags(text): flags.append('REVIEW_NEAR_REPETITION')
    if plan['depth']=='DEEP' and len(words(text))<40: flags.append('REVIEW_DEPTH')
    if plan['needs_reviewed_causal_link']: flags.append('REVIEW_CAUSAL_SUPPORT')
    if row.get('data_status') in {'PARTIAL','UNKNOWN','REFERENCE','ESTIMATE'}: flags.append('REVIEW_SCOPE_AND_LIMITATIONS')
    return {'plan':plan,'flags':flags,'publication_authorized':False}


def response_editorial_contract(text, question, intent, status):
    """Cheap per-answer editorial signals, independent of factual acceptance.

    No character or word ceiling, no fixed format and no truncation. A long
    paragraph or repetition is a review lead, not automatic evidence failure.
    """
    from collections import Counter
    plan=response_plan(question,intent)
    body=[line for line in str(text or "").splitlines() if line.strip()
          and not line.rstrip().endswith(":")]
    tokens=[words(line) for line in body]
    exact=Counter(tuple(row) for row in tokens if len(row)>=8)
    flags=[]
    if not body:
        flags.append("REVIEW_EMPTY_BODY")
    if any(count>1 for count in exact.values()):
        flags.append("REVIEW_EXACT_REPETITION")
    if any(len(row)>120 for row in tokens):
        flags.append("REVIEW_PARAGRAPH_READABILITY")
    if plan["needs_reviewed_causal_link"]:
        flags.append("REVIEW_CAUSAL_SUPPORT")
    if status in {"PARTIAL","UNKNOWN","REFERENCE","ESTIMATE","CANDIDATE","UNAVAILABLE","CONFLICT"}:
        flags.append("REVIEW_SCOPE_AND_LIMITATIONS")
    return {"version":"1.0-unified-editorial", "style":plan["style"],
            "depth":plan["depth"],"focus":plan["question_focus"]["focus"],
            "length_policy":"SCOPE_DRIVEN_NO_FIXED_CEILING",
            "paragraph_count":len(body),"flags":flags,
            "grammar_verified":False,"semantic_verified":False,
            "publication_authorized":False}



def guide_editorial_profile(paragraphs):
    """Observable presentation signals, not grammar, semantics or human scores.

    Use the actual spoken/article body only, excluding preparation warnings.
    Preserve evidence; never delete or rewrite a sentence based on these flags.
    """
    from collections import Counter
    if not isinstance(paragraphs,list) or any(not isinstance(p,str) or not p.strip() for p in paragraphs):
        raise ValueError("Invalid guide body")
    tokens=[words(p) for p in paragraphs]
    exact=Counter(tuple(p) for p in tokens if len(p)>=5)
    lengths=[len(p) for p in tokens]
    long_count=sum(n>120 for n in lengths)
    repeats=sum(n-1 for n in exact.values() if n>1)
    # Adjacent repeated openings are an editorial lead, not duplication of facts.
    repeated_openings=sum(len(a)>=6 and len(b)>=6 and a[:6]==b[:6]
                          for a,b in zip(tokens,tokens[1:]))
    flags=[]
    if not tokens: flags.append("REVIEW_EMPTY_BODY")
    if long_count: flags.append("REVIEW_LONG_PARAGRAPHS")
    if repeats: flags.append("REVIEW_EXACT_REPETITION")
    if repeated_openings: flags.append("REVIEW_REPEATED_OPENINGS")
    return {"policy":"GUIDE_BODY_EDITORIAL_V1","paragraph_count":len(paragraphs),
            "spoken_units":sum(len(p.split()) for p in paragraphs),
            "max_paragraph_words":max(lengths,default=0),
            "long_paragraph_count":long_count,"repeated_paragraph_count":repeats,
            "repeated_opening_count":repeated_openings,"flags":flags,
            "grammar_verified":False,"semantic_verified":False,
            "human_review_required":True,"publication_authorized":False}
