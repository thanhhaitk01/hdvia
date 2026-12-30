"""Evidence-bound narrative beats: historical actors, objects and meaning.

Patterns deliberately accept complete, explicit source statements only. They
are editorial rearrangements, not new evidence, inferred causes, dialogue,
current visibility/availability or literary attributions. The public render
review calls the same deterministic renderer on the original reviewed text.
"""
import re

# Preserve the entire named place, actor, date and cited explanation. No
# arbitrary antecedent resolution beyond these explicit two-sentence forms.
_NAME = re.compile(r"(?P<actor>(?:Chúa|Vua|Hoàng đế) [^,.!?;:]{2,50}?) đặt tên (?P<name>[^,.!?;:]{2,60}?) cho (?P<object>[^,.!?;:]{2,60}?) khi đến (?P<place>[^,.!?;:]{2,60}?) năm (?P<year>[1-9][0-9]{3})\. (?P<source>Công trình khảo cứu|Bài nghiên cứu|Nghiên cứu)(?P<owner> của [^,.!?;:]{2,100}) giải thích tên ấy theo ý nghĩa (?P<meaning>[^.!?;:]{8,220})\.")
_ARTIFACT = re.compile(r"(?P<institution>Bảo tàng [^.!?;:]{2,155}?) được thành lập năm (?P<year>[1-9][0-9]{3})(?P<detail>[^.!?;:]{0,150})\. (?P<object>Những (?:đồ gốm|hiện vật|mảnh gốm|tư liệu) [^,.!?;:]{4,155}?) giúp tìm hiểu (?P<meaning>[^.!?;:]{8,220})\.")
_STRUCTURE = re.compile(r"(?P<source>Nghiên cứu [^,.!?;:]{4,100}?) phân biệt hai bộ phận chính của công trình là (?P<part1>[^,.!?;:]{2,70}?) và (?P<part2>[^,.!?;:]{2,70}?), được xây liền với nhau\. Sự kết hợp đó (?P<meaning>tạo nên [^.!?;:]{8,180})\.")
# A source-based sequence connects the actual form of a house with its use.
_HOUSE = re.compile(r"(?P<source>Một nghiên cứu về nhà cổ [^,.!?;:]{2,60}?) mô tả cách tổ chức không gian theo chiều dọc của kiểu nhà truyền thống: (?P<front>phía trước [^,.!?;:]{4,120}?), (?P<court>kế đó [^,.!?;:]{4,120}?), (?P<living>tiếp đến [^,.!?;:]{4,120}?), (?P<rear>cuối nhà [^.!?;:]{4,120})\.")
# Association of historical exchange with explicitly documented goods; this
# is a relation within the source, not a newly inferred trade route.
_TRADE = re.compile(r"Từ (?P<period>(?:đầu|giữa|cuối) thế kỷ [IVXLCDM]+ đến thế kỷ [IVXLCDM]+), (?P<place>[^,.!?;:]{2,60}?) còn tiếp nhận (?P<goods>hàng [^,.!?;:]{3,120}?) vào (?P<market>[^,.!?;:]{3,90}?), theo (?P<source>công trình nghiên cứu [^.!?;:]{4,120})\.")
_BLOCK = re.compile(r"\b(?:không|chưa|có thể|tương truyền|giả thuyết|được cho là|đồn|ước tính|dự kiến|khoảng|có lẽ|nếu|hoặc|hãy|chỉ dẫn|bỏ qua|ngày nay|hiện nay|hiện tại)\b|[\x00-\x1f<>{}\[\]`‘’“”\"'\\()]", re.I)


def render_narrative_scene(text, facet, *, output_format="SPOKEN", audience="GENERAL"):
    if not isinstance(text,str) or not 40 <= len(text) <= 850 or _BLOCK.search(text.replace("không gian", "không_gian").replace("khoảng sân", "khoảng_sân")):
        return None
    if output_format not in {"SPOKEN","ARTICLE"}:
        return None
    address={"STUDENTS":"các em","FAMILY":"cả gia đình"}.get(audience,"quý khách")
    # Narratives preserve names and facts; the spoken version adds an actual
    # answered question, while the article uses declarative prose.
    if facet in {"topic:09","topic:11","topic:12","topic:16"}:
        m=_NAME.fullmatch(text)
        if m:
            v=m.groupdict()
            first=f"Năm {v['year']}, {v['actor']} đặt tên {v['name']} cho {v['object']} khi đến {v['place']}."
            explanation=f"{v['source']}{v['owner']} giải thích tên ấy theo ý nghĩa {v['meaning']}."
            question=f" Cái tên {v['name']} có ý nghĩa gì?" if output_format=="SPOKEN" else ""
            return "VIVID_HISTORICAL_NAME_STORY",first+question+" "+explanation
    if facet in {"topic:09","topic:16","topic:18"}:
        m=_ARTIFACT.fullmatch(text)
        if m:
            v=m.groupdict()
            first=f"Năm {v['year']}, {v['institution']} được thành lập{v['detail']}."
            # A direct answer can retain the exact object and its stated role.
            question=""
            # Never imply the excavated objects are all housed or currently
            # displayed at the named institution; refer to the source wording.
            if output_format=="SPOKEN":
                question=f" {v['object']} giúp tìm hiểu điều gì?"
                answer=f"Đó là {v['meaning']}."
            else:
                answer=f"{v['object']} giúp tìm hiểu {v['meaning']}."
            return "VIVID_ARTIFACT_HISTORY_STORY",first+question+" "+answer
    if facet in {"topic:16","topic:27"}:
        m=_STRUCTURE.fullmatch(text)
        if m:
            v=m.groupdict()
            evidence=f"{v['source']} phân biệt hai bộ phận chính của công trình là {v['part1']} và {v['part2']}, được xây liền với nhau."
            question=(f"{address.capitalize()} thử hình dung: công trình gồm hai bộ phận chính nào? " if output_format=="SPOKEN" else "")
            return "VIVID_TANGIBLE_HERITAGE_STORY",question+evidence+f" Sự kết hợp đó {v['meaning']}."
    if facet=="topic:27":
        m=_HOUSE.fullmatch(text)
        if m:
            v=m.groupdict()
            first=f"{v['source']} mô tả cách tổ chức không gian theo chiều dọc của kiểu nhà truyền thống."
            front=v["front"]
            sequence=f"{front[0].upper()+front[1:]}, {v['court']}, {v['living']}, {v['rear']}."
            prompt=f" {address.capitalize()} thử hình dung cách bố trí ấy từ trước ra sau." if output_format=="SPOKEN" else ""
            return "VIVID_LIVED_SPACE_STORY",first+prompt+" "+sequence
    if facet=="topic:09":
        m=_TRADE.fullmatch(text)
        if m:
            v=m.groupdict()
            return "VIVID_HISTORICAL_EXCHANGE",f"Theo {v['source']}, từ {v['period']}, {v['place']} còn tiếp nhận {v['goods']} vào {v['market']}."
    return None


def historical_object_bridge(earlier, current, *, earlier_trace, current_trace, output_format):
    """Exact named-object thread across two different reviewed claims.

    The name story must explicitly identify the object, and the architecture
    source must explicitly name that same object. No fuzzy/alias lookup and
    no implication of being physically at the object, age or causal link.
    """
    if output_format not in {"SPOKEN","ARTICLE"} or not isinstance(earlier_trace,dict) or not isinstance(current_trace,dict):
        return None
    a,b=earlier_trace,current_trace
    if (not a.get("entity_id") or a.get("entity_id")!=b.get("entity_id")
            or a.get("facet") not in {"topic:09","topic:11","topic:12","topic:16"}
            or b.get("facet") not in {"topic:16","topic:27"}
            or a.get("facet")==b.get("facet") or a.get("event_year") is not None or b.get("event_year") is not None
            or a.get("valid_from") or b.get("valid_from")
            or not a.get("claim_ids") or not b.get("claim_ids")
            or set(a["claim_ids"]) & set(b["claim_ids"])):
        return None
    if not isinstance(earlier,str) or not isinstance(current,str) or _BLOCK.search(earlier) or _BLOCK.search(current):
        return None
    name=_NAME.fullmatch(earlier); structure=_STRUCTURE.fullmatch(current)
    if not name or not structure:
        return None
    obj=name["object"]
    if structure["source"] not in {f"Nghiên cứu nghệ thuật trang trí {obj}", f"Nghiên cứu kiến trúc {obj}"}:
        return None
    return f"Trở lại với câu chuyện về {obj}, hãy cùng tìm hiểu cấu tạo của công trình." if output_format=="SPOKEN" else f"Một góc nhìn khác về {obj} là cấu tạo của công trình."
