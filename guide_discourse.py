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
_ATTRIBUTION = re.compile(r"(?P<source>Bài (?:nghiên cứu|khảo cứu)|Hồ sơ|Tư liệu|Báo cáo)(?P<owner> của [^,;:.?!]{2,100}) (?P<verb>mô tả|ghi nhận|cho biết) (?P<content>[^;:.?!]+)\.",re.I)
# Distinguish a full second assertion from a list item/fragment. The second
# span must have its own known subject phrase and a predicate marker.
_SECOND_ASSERTION = re.compile(r"(?:đây là|điều này|những [^,;:.!?]{1,45}? (?:được|có|là|góp phần)|(?:nhà phố|công trình|cư dân|người dân|cộng đồng|các thương nhân|kiến trúc|các ngôi nhà|mái nhà) (?:thường |cũng |đều )?(?:có|được|là|tiếp cận|sử dụng|góp phần|mang|thể hiện|giữ|phát triển))\b",re.I)
_EXPLICIT_LINK = re.compile(r"(?:vì vậy|do đó|nhờ đó|tuy nhiên|trái lại|bên cạnh đó),?\s+[^;:.!?]+",re.I)
_CAUSAL = re.compile(r"(?P<effect>[^,;:.?!]+?) vì (?P<reason>[^;:.?!]+)\.",re.I)
_EFFECT_VERB = re.compile(r"\b(?:suy giảm|phát triển|hình thành|được bảo tồn|được duy trì|được gìn giữ|thay đổi|mở rộng|thu hẹp)\b",re.I)
_UNSAFE_RELATION = re.compile(r"\b(?:chưa|không|chẳng|không phải|có thể|ước tính|dự kiến)\b",re.I)


def _sentence(text):
    return text[0].upper()+text[1:] if text else text


def render_vivid_clause(canonical, facet, year, *, output_format="SPOKEN", reviewed_aspects=()):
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
    # A source-reviewed cause can become a real question-and-answer beat,
    # not a question followed by an invented explanation. Only a single
    # explicit causal clause, complete effect and reason are accepted.
    causal=_CAUSAL.fullmatch(text)
    roles=reviewed_aspects if isinstance(reviewed_aspects,(list,tuple)) else ()
    if (output_format=="SPOKEN" and "CAUSE" in roles
            and causal and text.casefold().count(" vì ")==1
            and not _UNSAFE_RELATION.search(text)):
        effect,reason=causal.group("effect","reason")
        if (len(effect.split())>=5 and len(reason.split())>=5
                and _EFFECT_VERB.search(effect)):
            if effect.startswith(("Vai trò ","Hoạt động ","Quá trình ","Việc ","Sự ","Ngôi nhà ")):
                effect=effect[0].lower()+effect[1:]
            return "VIVID_REVIEWED_CAUSE_QA",f"Vì sao {effect}? Vì {reason}."
    # Explicit temporal scope + unambiguous shared trade actor. Repeating
    # the literal actor is only allowed for this restricted verb family.
    match=_PERIOD.fullmatch(text)
    if match and not _UNSAFE_RELATION.search(text):
        subject,state,period,verb,tail=match.group("subject","state","period","verb","tail")
        if output_format=="SPOKEN":
            sentence=f"{_sentence(period)}, {subject} là {state}. {subject} {verb} {tail}."
        else:
            sentence=f"{_sentence(period)}, {subject} là {state}; {verb} {tail}."
        return "VIVID_EXPLICIT_PERIOD_FRONT",sentence
    # Preserve explicit attribution and the full complement of the report.
    match=_ATTRIBUTION.fullmatch(text)
    if match and not _UNSAFE_RELATION.search(text):
        source,owner,content=match.group("source","owner","content")
        # Attribution is safe only if the complement is a complete
        # assertion (predicate token). Do not transform topic fragments.
        if re.search(r"\b(?:có|là|được|gắn với|mang|góp phần|thể hiện)\b",content,re.I):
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
            "unrepresented_reviewed_roles":[role for role,count in roles.items() if not count],
            "semantic_quality_verified":False,"human_review_required":True}
