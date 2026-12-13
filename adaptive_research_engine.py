"""BETA 2.1.x adaptive research depth and follow-up question generation."""
from __future__ import annotations
from typing import Any, Dict, List
from question_brain import qid
from knowledge_claims import requires_curator_review

MAX_ADAPTIVE_GENERATION = 2


def adaptive_generation(task):
    """Separate retry lineage from thematic depth_level."""
    value = task.get("adaptive_generation")
    if type(value) is int and value >= 0:
        return value
    if value is not None:
        return MAX_ADAPTIVE_GENERATION
    # Older adaptive children did not carry an explicit counter.
    reason = str(task.get("followup_reason") or task.get("reason") or "")
    return int(bool(task.get("parent_task_id") and
                    (reason.startswith("VALIDATION_") or reason == "ADAPTIVE_RESEARCH_DEPTH")))


class AdaptiveResearchEngine:
    VERSION="2.4.2.3"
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
        domain=str(task.get("domain") or "GENERAL").upper(); out=[]
        base_reason=str(validation.get("status") or "").upper()
        generation = adaptive_generation(task)
        if generation >= MAX_ADAPTIVE_GENERATION or max_questions <= 0:
            return out
        current = " ".join(str(task.get("question") or "").casefold().split())
        qs = [q for q in self.DOMAIN_QUESTIONS.get(domain,self.DOMAIN_QUESTIONS["GENERAL"])
              if " ".join(q.casefold().split()) != current]
        if base_reason in {"UNVERIFIED","CANDIDATE","STRONG_CANDIDATE","CONFLICT"}:
            parent_id = task.get("task_id")
            lineage = {"adaptive_generation": generation + 1}
            if parent_id:
                lineage["parent_task_id"] = parent_id
                if task.get("question_id"):
                    lineage["parent_question_id"] = task["question_id"]
            for key in ("topic_id", "related_entity_id", "depth_level", "entity_type",
                        "candidate_id", "candidate_status", "identity_resolution_status"):
                if task.get(key) is not None:
                    lineage[key] = task[key]
            from research_brain import requested_claim_scopes
            scopes = requested_claim_scopes(task)
            if scopes:
                lineage.update(required_claim_scopes=scopes, publication_policy="REVIEW_REQUIRED",
                               curator_approved_for_publication=False)
            for key in ("execution_authorized", "source_read_authorized"):
                if task.get(key) is False:
                    lineage[key] = False
            if task.get("review_only") is True:
                lineage["review_only"] = True
            # A child of a held national scope must never acquire execution
            # authority merely by getting a new question ID.
            scope_id = task.get("national_scope_id") or (
                task.get("question_id") if str(task.get("question_id") or "").startswith("national:") else None)
            if scope_id:
                lineage.update(national_scope_id=scope_id, review_only=True,
                               execution_authorized=False, source_read_authorized=False,
                               publication_policy="REVIEW_REQUIRED",
                               curator_approved_for_publication=False)
            # A new question is not a previously approved claim. Never drop a
            # parent's review hold or copy its approval to a new child.
            if requires_curator_review(task) or task.get("curator_approved_for_publication") is True:
                lineage["publication_policy"] = "REVIEW_REQUIRED"
                lineage["curator_approved_for_publication"] = False
            for i,q in enumerate(qs[:max_questions]):
                followup = {"question": q, "domain": domain, "entity": task.get("entity"),
                            "entity_id": task.get("entity_id"), **lineage,
                            "reason": "ADAPTIVE_RESEARCH_DEPTH" if i else f"VALIDATION_{base_reason}"}
                if parent_id:
                    followup["question_id"] = qid(parent_id, domain, q)
                out.append(followup)
        return out
