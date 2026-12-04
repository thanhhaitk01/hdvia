"""BETA 2.1.x adaptive research depth and follow-up question generation."""
from __future__ import annotations
from typing import Any, Dict, List

class AdaptiveResearchEngine:
    VERSION="2.4.2.4"
    DOMAIN_QUESTIONS={
      "HISTORY":["mốc thời gian nào xác nhận thông tin này?","có nguồn chính thức hoặc nguồn độc lập xác nhận không?","có tên cũ hoặc tên khác cần đối chiếu không?"],
      "CULTURE":["nguồn gốc và ý nghĩa cụ thể là gì?","thông tin này có thay đổi theo địa phương/thời gian không?","có nguồn địa phương hoặc chính thức xác nhận không?"],
      "TOURISM":["địa điểm này còn hoạt động và có thông tin cập nhật không?","có điểm liên quan gần đó cần bổ sung không?","có thông tin dịch vụ hoặc điều kiện tham quan mới không?"],
      "FOOD":["món này gắn với địa phương nào và nguồn gốc ra sao?","có tên gọi địa phương hoặc biến thể cần đối chiếu không?","có nguồn địa phương/chính thức xác nhận không?"],
      "FESTIVAL":["thời gian tổ chức gần nhất là khi nào?","địa điểm tổ chức và quy mô có được nguồn chính thức xác nhận không?","lịch có thay đổi theo năm không?"],
      "GEOGRAPHY":["tọa độ và đơn vị hành chính nào xác nhận?","có tên gọi/địa danh thay thế cần đối chiếu không?","các nguồn địa lý có thống nhất không?"],
      "WEATHER":["dữ liệu dự báo được cập nhật lúc nào?","có nguồn thời tiết thứ hai để đối chiếu không?","có cảnh báo ảnh hưởng trực tiếp đến hành trình không?"],
      "MEDIA":["ảnh này có đúng entity/POI không?","giấy phép và nguồn ảnh là gì?","có ảnh đại diện tốt hơn từ nguồn độc lập không?"],
      "SAFETY":["có cảnh báo hoặc nguồn chính thức mới hơn không?","điều kiện này ảnh hưởng khu vực nào và thời gian nào?","có phương án thay thế an toàn không?"],
      "GENERAL":["có nguồn độc lập nào xác nhận không?","có mốc thời gian hoặc địa điểm cụ thể cần xác minh không?","còn dữ kiện quan trọng nào đang thiếu không?"]}
    def followups(self, task: Dict[str,Any], validation: Dict[str,Any], *, max_questions:int=3) -> List[Dict[str,Any]]:
        domain=str(task.get("domain") or "GENERAL").upper()
        out=[]
        base_reason=str(validation.get("status") or "").upper()
        qs=self.DOMAIN_QUESTIONS.get(domain,self.DOMAIN_QUESTIONS["GENERAL"])
        if base_reason not in {"UNVERIFIED","CANDIDATE","STRONG_CANDIDATE","CONFLICT"}:
            return out
        evidence=validation.get("evidence") or []
        observed_sources=sorted({
            str(x.get("source")).strip()
            for x in evidence
            if isinstance(x, dict) and str(x.get("source") or "").strip()
        })
        observed_families=sorted({
            str(x).strip()
            for x in (validation.get("source_family_names") or [])
            if str(x).strip()
        })
        observed_sources_lower={x.lower() for x in observed_sources}
        observed_families_lower={x.lower() for x in observed_families}
        # Make the first follow-up source-aware: target the missing evidence
        # dimension instead of repeating a generic validation question.
        source_aware_questions = {
            "GEOGRAPHY": (
                "OSM" if observed_families_lower & {"wikimedia"} else
                "WIKIMEDIA" if observed_families_lower & {"osm"} else
                "DEFAULT"
            ),
            "HISTORY": (
                "WIKIDATA" if observed_families_lower & {"wikimedia"} else "DEFAULT"
            ),
            "CULTURE": (
                "OSM" if observed_families_lower & {"wikimedia"} else "DEFAULT"
            ),
            "FOOD": (
                "WIKIPEDIA" if observed_families_lower & {"osm"} else "DEFAULT"
            ),
        }
        # Select a provider-family target that the current registry can actually
        # execute. The follow-up question should describe the claim, while this
        # metadata gives SourceResearchEngine a deterministic routing target.
        provider_targets = {
            "GEOGRAPHY": {
                "OSM": ("openstreetmap", "osm"),
                "WIKIMEDIA": ("wikipedia", "wikimedia"),
                "DEFAULT": ("open_meteo_geocoding", "open_meteo"),
            },
            "HISTORY": {
                "WIKIDATA": ("wikidata", "wikimedia"),
                "DEFAULT": ("wikipedia", "wikimedia"),
            },
            "CULTURE": {
                "OSM": ("openstreetmap", "osm"),
                "DEFAULT": ("wikipedia", "wikimedia"),
            },
            "FOOD": {
                "WIKIPEDIA": ("wikipedia", "wikimedia"),
                "DEFAULT": ("wikivoyage", "wikimedia"),
            },
        }
        # Depth follows validation state instead of generating three follow-ups blindly.
        if base_reason == "CONFLICT":
            target_count=1
        elif base_reason == "UNVERIFIED":
            # Once evidence exists, spend one round on independent corroboration
            # instead of generating several generic detail questions.
            target_count=1
        elif base_reason in {"CANDIDATE","STRONG_CANDIDATE"}:
            target_count=min(2, max_questions)
        else:
            target_count=max_questions
        target_count=max(1, min(int(max_questions), target_count))
        original_question = str(
            task.get("root_question")
            or task.get("original_question")
            or task.get("question")
            or task.get("entity")
            or ""
        ).strip()
        # Follow-up tasks may themselves contain the previous contextual suffix.
        # Keep one stable root question so adaptive rounds do not recursively
        # append "— có nguồn..." to the same query.
        if " — " in original_question:
            original_question = original_question.split(" — ", 1)[0].strip()
        entity = str(task.get("entity") or "").strip()

        # If evidence already reports a concrete field conflict, research that
        # field instead of asking another generic question. When several
        # independent families already disagree, do not exclude every observed
        # family: a bounded re-check of the strongest provider is more useful
        # than a follow-up that has no executable source left.
        conflict_details = validation.get("conflict_details") or []
        conflict_fields = []
        preferred_claim_fields = set()
        conflict_source_hint = None
        if base_reason == "CONFLICT":
            for detail in conflict_details:
                field = str(detail.get("claim_field") or "").strip().lower()
                if field and field not in conflict_fields:
                    conflict_fields.append(field)
        if conflict_fields:
            preferred_claim_fields = {conflict_fields[0]}
            if conflict_fields[0] == "coordinates":
                conflict_source_hint = "OSM" if "osm" in observed_families_lower else "DEFAULT"
            elif conflict_fields[0] == "admin_unit":
                conflict_source_hint = "OSM" if "osm" in observed_families_lower else "DEFAULT"
            else:
                conflict_source_hint = "WIKIMEDIA" if "wikimedia" in observed_families_lower else "DEFAULT"
            if len(observed_families_lower) >= 3:
                research_strategy = "CLAIM_DETAIL_CHECK"
                effective_excluded_sources = []
                effective_excluded_families = []
            else:
                research_strategy = "INDEPENDENT_SOURCE_REQUIRED"
                effective_excluded_sources = observed_sources
                effective_excluded_families = observed_families
        else:
            research_strategy = "INDEPENDENT_SOURCE_REQUIRED"
            effective_excluded_sources = observed_sources
            effective_excluded_families = observed_families

        # Wikidata and Wikipedia share the Wikimedia lineage. Wikidata may
        # enrich structured historical details, but it must never be presented
        # or counted as independent corroboration of Wikipedia evidence.
        if domain == "HISTORY" and "wikimedia" in observed_families_lower:
            research_strategy = "CLAIM_DETAIL_CHECK"
            effective_excluded_sources = observed_sources
            effective_excluded_families = []

        # Resolve the provider hint once. Conflict-aware routing must win over
        # the generic domain hint below; otherwise the loop silently overwrites
        # the field-specific target before provider metadata is generated.
        effective_source_hint = (
            conflict_source_hint
            if base_reason == "CONFLICT" and conflict_source_hint
            else source_aware_questions.get(domain, "DEFAULT")
        )
        for i,q in enumerate(qs[:target_count]):
            if i == 0:
                source_hint = effective_source_hint
                if source_hint == "OSM":
                    q = "hãy đối chiếu bằng OpenStreetMap về tên và vị trí của địa điểm này"
                elif source_hint == "WIKIMEDIA":
                    q = "hãy đối chiếu bằng nguồn địa lý độc lập về tên và vị trí của địa điểm này"
                elif source_hint == "WIKIDATA":
                    q = "hãy bổ sung dữ kiện có cấu trúc từ Wikidata về mốc thời gian hoặc nhân vật; nguồn này cùng họ Wikimedia, không tính là xác minh độc lập"
                elif source_hint == "WIKIPEDIA":
                    q = "hãy đối chiếu bằng nguồn bách khoa độc lập về địa phương và nguồn gốc của món này"
            contextual_question = q
            if original_question:
                contextual_question = f"{original_question} — {q}"
            out.append({
                "question":contextual_question,
                "domain":domain,
                "entity":task.get("entity"),
                "entity_id":task.get("entity_id"),
                "parent_task_id":task.get("task_id"),
                "root_question": original_question,
                "reason":"ADAPTIVE_RESEARCH_DEPTH" if i else f"VALIDATION_{base_reason}",
                "research_strategy":(
                    research_strategy if i == 0 else "CLAIM_DETAIL_CHECK"
                ),
                "followup_priority":1 if i == 0 else 2,
                "preferred_source": (
                    provider_targets.get(domain, {}).get(source_hint, (None, None))[0]
                    if i == 0 else None
                ),
                "preferred_source_family": (
                    provider_targets.get(domain, {}).get(source_hint, (None, None))[1]
                    if i == 0 else None
                ),
                "preferred_claim_fields": (
                    sorted(preferred_claim_fields) if i == 0 and preferred_claim_fields
                    else ({
                        "GEOGRAPHY": ["name"],
                        "HISTORY": ["name"],
                        "CULTURE": ["name"],
                        "FOOD": ["name"],
                    }.get(domain, ["name"]) if i == 0 else [])
                ),
                # Keep later follow-ups away from the same evidence families too;
                # otherwise a detail check can silently re-query the source that already
                # produced the candidate and add no independent evidence.
                "excluded_sources":(
                    effective_excluded_sources if i == 0 else observed_sources
                ),
                "excluded_source_families":(
                    effective_excluded_families if i == 0 else observed_families
                ),
            })
        return out
