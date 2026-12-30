"""Review the image delivery against the current authorized local inventory."""
from knowledge_recognition import recognize
from media_warehouse import inventory_subject, is_inventory_request, read_inventory_audit
from media_warehouse import render_stored_images, verified_images_for_entity


def assess_media(query, result, instant=None):
    from conversation_engine import _image_recency_request, _norm, _stored_image_request

    if result.get("media_review_sha256"):
        from qa.media_review_scope import reviewed_media_answer

        expected = reviewed_media_answer(query, instant=instant)
        if not expected or any(result.get(key) != value for key, value in expected.items()):
            return "media_independent_receipt_mismatch"
        return None
    entity = inventory_subject(recognize(query))
    if not entity:
        return "media_subject_unresolved"
    name, eid = entity["name"], entity["entity_id"]
    subjects = result.get("subjects") or result.get("places") or []
    if [(s.get("entity_id"), s.get("name")) for s in subjects if isinstance(s, dict)] != [(eid, name)]:
        return "media_subject_mismatch"
    if is_inventory_request(query):
        _, audit = read_inventory_audit(name)
        if audit is None or {**audit, "entity_id": eid} != result.get("media_inventory_audit"):
            return "media_inventory_mismatch"
        # A local index establishes stored-label counts. It cannot identify a
        # mislabeled photo or grant rights on the basis of a count.
        return "media_inventory_requires_independent_pixel_review"
    request = _norm(query)
    images_allowed, video_required = _stored_image_request(request)
    if not images_allowed or video_required:
        return "media_format_coverage_incomplete"
    if _image_recency_request(request) or result.get("media_freshness_verified") is not False:
        return "media_capture_time_or_comparison_unconfirmed"
    if (result.get("data_status") != "VERIFIED" or result.get("answer_scope_gaps")
            or result.get("sources") != ["HDVIA verified media warehouse"]):
        return "media_rights_or_delivery_unconfirmed"
    approved = verified_images_for_entity(eid, name)
    if (not approved or not approved["images"] or approved["images"] != result.get("media_evidence")
            or approved["inventory_sha256"] != result.get("media_inventory_sha256")):
        return "media_snapshot_mismatch"
    expected_rows = [{"entity_id": eid, "subject": name, "claim_key": "STORED_VERIFIED_IMAGE",
                      "status": "VERIFIED", "fact": row["title"] or "Ảnh đã lưu",
                      "source": "HDVIA verified media warehouse", "source_urls": [row["source_url"]],
                      "media_id": row["media_id"]} for row in approved["images"]]
    if result.get("knowledge_evidence") != expected_rows:
        return "media_identity_or_source_mismatch"
    if result.get("answer") != "\n".join(render_stored_images(name, approved["images"])):
        return "answer_not_bound_to_evidence"
    return None
