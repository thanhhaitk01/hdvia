"""Isolated narration contracts using only synthetic places and claims."""
import unittest
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch

from conversation_engine import ConversationIntelligenceEngine
from guide_structure import guide_delivery_review, guide_request_profile
from intelligence_orchestrator import request_route
from knowledge_cognition import plan_query, synthesize


def subject(key, name):
    return {"entity_id": f"qa:{key}", "entity_type": "DESTINATION", "name": name,
            "is_geographic": True, "recognition_status": "CATALOG"}


def claim(entity, key, facet, text, **changes):
    url = f"https://example.invalid/{key}"
    return {"knowledge_id": f"qa:{key}", "entity_id": entity["entity_id"],
            "entity": entity["name"], "topic_id": facet, "value": text, "revision": 1,
            "status": "VERIFIED", "publication_status": "APPROVED_FOR_PUBLICATION",
            "provenance": [{"source": "Tư liệu giả lập", "url": url, "locator": "P1"}],
            "sources": [url], **changes}


def answer(query, entities, claims, *, via_conversation=False):
    recognition = {"purpose": "GUIDE_SCRIPT", "entities": entities,
                   "mention_spans": [], "ambiguities": [], "unresolved_specific": []}
    rows = {}
    for row in claims:
        rows.setdefault((row["entity_id"], row["topic_id"]), []).append(row)
    with patch("knowledge_cognition._typed_index", return_value=({e["entity_id"] for e in entities}, rows)), \
         patch("knowledge_cognition.shared_knowledge_authority", return_value=False), \
         patch("knowledge_sync_engine.confirm_cognition_selection", return_value=True):
        if via_conversation:
            engine = ConversationIntelligenceEngine()
            with patch.object(engine, "recognition", return_value=recognition), \
                 patch.object(engine, "resolve_places", return_value=entities), \
                 patch("conversation_engine._published_cognition_enabled", return_value=True):
                result = engine.answer(query, allow_inline_research=False)
        else:
            result = synthesize(plan_query(query, recognition, "GUIDE_SCRIPT"))
    return result, result["cognition"]["guide_quality"]


class Phase2NarrationTests(unittest.TestCase):
    def setUp(self):
        self.start = subject("start", "Bến Mẫu")
        self.stop = subject("stop", "Đồi Mẫu")

    def test_route_keeps_mentioned_subjects_separate_without_confirming_crossings(self):
        query = "Soạn thuyết minh lịch sử theo tuyến từ Bến Mẫu đến Đồi Mẫu"
        a = claim(self.start, "a", "topic:09", "Bản vẽ mẫu ghi lại vị trí của bến.")
        b = claim(self.stop, "b", "topic:09", "Nhật ký mẫu mô tả buổi khảo sát trên đồi.")
        unrelated = claim(subject("elsewhere", "Nơi khác"), "c", "topic:09", "Tư liệu ngoài phạm vi.")
        result, report = answer(query, [self.start, self.stop], [b, unrelated, a], via_conversation=True)
        self.assertEqual(result["intent"], "GUIDE_SCRIPT")
        self.assertTrue(request_route(result["intent"], result["intents"])["stable_fast_path"])
        self.assertEqual(report["mode"], "ON_ROUTE")
        self.assertFalse(report["route_verified"])
        self.assertEqual([r["entity_id"] for r in report["rendered_claims"]], ["qa:start", "qa:stop"])
        self.assertNotIn(unrelated["value"], result["answer"])
        self.assertIn("Chưa xác minh thứ tự tuyến", result["answer"])
        self.assertIn("Câu chuyện bắt đầu với Bến Mẫu.", result["answer"])
        self.assertIn("Tiếp theo là câu chuyện về Đồi Mẫu.", result["answer"])
        self.assertEqual(guide_delivery_review(query, ["script"], result)["expected_mode"], "ON_ROUTE")

    def test_route_and_itinerary_intents_stay_on_their_specialists(self):
        engine = ConversationIntelligenceEngine()
        for query, intent in (
            ("Đi theo tuyến từ Bến Mẫu đến Đồi Mẫu bao xa?", "ROUTE"),
            ("Lập hành trình theo tuyến từ Bến Mẫu đến Đồi Mẫu", "ITINERARY"),
        ):
            with self.subTest(query=query), patch.object(engine, "resolve_places", return_value=[self.start, self.stop]):
                self.assertEqual(engine._primary_intent(query, engine.detect_intents(query)), intent)

        with patch.object(engine, "resolve_places", return_value=[self.start, self.stop]):
            intents = engine.detect_intents("Soạn thuyết minh theo tuyến từ Bến Mẫu đến Đồi Mẫu và hỏi khoảng cách")
        self.assertIn("ROUTE", intents)

    def test_short_family_script_uses_seconds_and_whole_claims(self):
        query = "Soạn thuyết minh tại điểm 10 giây về lịch sử Bến Mẫu cho gia đình"
        brief = claim(self.start, "brief", "topic:09", "Tư liệu mẫu ghi lại hình dáng bến.", claim_slot="summary")
        long = claim(self.start, "long", "topic:09", " ".join(["Chi tiết giả lập"] * 30) + ".",
                     claim_slot="extended")
        result, report = answer(query, [self.start], [long, brief])
        self.assertEqual(report["delivery_request"]["duration_seconds"], 10)
        self.assertEqual(report["audience"], "FAMILY")
        self.assertGreater(report["spoken_units"], 0)
        self.assertLessEqual(report["spoken_units"], 30)
        self.assertIn("cả gia đình", result["answer"])
        self.assertIn(brief["value"], result["answer"])
        self.assertNotIn(long["value"], result["answer"])
        self.assertEqual(report["omitted_for_duration"], 1)
        self.assertFalse(report["speech_preparation"]["audio_generated"])

    def test_short_single_topic_can_choose_one_fuller_reviewed_excerpt_to_fit(self):
        query = "Soạn thuyết minh tại điểm 15 giây về lịch sử Bến Mẫu cho gia đình"
        small = claim(self.start, "small", "topic:09", "Biên bản mẫu ghi lại một bến gỗ.", claim_slot="first")
        fuller = claim(self.start, "fuller", "topic:09",
                       "Nhật ký người giữ bến chép rằng lối đi ban đầu vòng qua sân chung. Vào ngày có phiên, thuyền chở hàng dừng lâu hơn và người qua sông lên bờ ở khoảng đất riêng.",
                       claim_slot="second")
        result, report = answer(query, [self.start], [small, fuller])
        self.assertTrue(report["duration_fit"])
        self.assertLessEqual(report["spoken_units"], 45)
        self.assertEqual([row["claim_ids"] for row in report["rendered_claims"]], [[fuller["knowledge_id"]]])
        self.assertEqual(report["omitted_for_duration"], 1)
        self.assertIn(fuller["value"], result["answer"])
        self.assertNotIn(small["value"], result["answer"])

    def test_ambiguous_and_composite_duration_require_review(self):
        for duration in ("10–15 giây", "1 phút 30 giây", "2,5 giây", "0 giây", "10 giây hoặc 12 giây", "-10 giây"):
            with self.subTest(duration=duration):
                self.assertEqual(guide_request_profile(f"Thuyết minh {duration}")["duration_state"],
                                 "REVIEW_REQUIRED")
        self.assertEqual(guide_request_profile("Thuyết minh 3 phút")["duration_minutes"], 3)

    def test_each_folklore_paragraph_is_marked_and_candidate_is_held(self):
        query = "Soạn thuyết minh tại điểm về lịch sử và truyền thuyết Bến Mẫu"
        rows = [claim(self.start, "history", "topic:09", "Biên bản mẫu mô tả bến cũ.", event_year=1950),
                claim(self.start, "legend1", "topic:24", "Lời kể thứ nhất nhắc tới chiếc đèn.", claim_slot="first"),
                claim(self.start, "legend2", "topic:24", "Lời kể thứ hai nhắc tới con chim.", claim_slot="second", event_year=1909),
                claim(self.start, "held", "topic:24", "Chuyện ứng viên không được kể.",
                      status="CANDIDATE", publication_status="REVIEW_REQUIRED")]
        for form in (query, "Soạn bài viết " + query):
            with self.subTest(form=form):
                result, report = answer(form, [self.start], rows)
                lines = result["answer"].splitlines()
                folklore = [t for t in report["rendered_claims"] if t["content_class"] == "FOLKLORE"]
                self.assertEqual(len(folklore), 2)
                for trace in folklore:
                    self.assertIn("truyền thuyết hoặc giai thoại", lines[trace["answer_line_index"]])
                self.assertIn("Năm 1950", result["answer"])
                self.assertNotIn("Năm 1909", result["answer"])
                self.assertNotIn(rows[-1]["value"], result["answer"])
                self.assertNotIn("FOLKLORE_LABEL_MISMATCH", guide_delivery_review(form, ["script"], result)["gaps"])
                trace = folklore[-1]
                idx = trace["answer_line_index"]
                lines[idx] = rows[2]["value"]
                trace["paragraph_sha256"] = sha256(lines[idx].encode()).hexdigest()
                result["answer"] = "\n".join(lines)
                self.assertIn("FOLKLORE_LABEL_MISMATCH", guide_delivery_review(form, ["script"], result)["gaps"])


def test_article_headings_keep_names_and_compound_topics_readable():
    location = subject("editorial", "Bãi Thử")
    query = "Soạn bài viết thuyết minh về lịch sử và truyền thuyết Bãi Thử"
    rows = [
        claim(location, "paper", "topic:09", "Giấy vẽ mẫu ghi một bến nhỏ."),
        claim(location, "story", "topic:24", "Một giai thoại về chiếc giỏ mẫu."),
    ]
    result, _ = answer(query, [location], rows)
    text = result["answer"]
    assert text.count(location["name"]) == 1
    assert f"{location['name']}. Bài viết" in text
    assert "lịch sử, truyền thuyết và giai thoại" in text
    assert all(row["value"] in text for row in rows)
    assert "phân biệt với sự kiện lịch sử" in text


def test_narration_reconstructs_reviewed_time_and_purpose_with_source_trace():
    location = subject("compose", "Bến Lưới Mẫu")
    query = "Soạn lời thuyết minh tại điểm về lịch sử và truyền thuyết Bến Lưới Mẫu"
    temporal = claim(location, "time_clause", "topic:09",
                     "Nhật ký bến ghi rằng người coi bến không buộc thuyền vào năm 1902.",
                     claim_slot="first", event_year=1902)
    purpose = claim(location, "purpose_clause", "topic:09",
                    "Biên bản đội bến nêu rằng người trông sân dựng cột gỗ để đánh dấu lối lên.",
                    claim_slot="second")
    lore = claim(location, "story_clause", "topic:24", "Tương truyền có thuyền giấy vượt qua màn sương.")
    result, report = answer(query, [location], [temporal, purpose, lore])
    assert report["synthesis_state"] == "CONTROLLED_NARRATIVE"
    assert report["synthesized_claim_count"] == 2
    assert [r["composition_operation"] for r in report["rendered_claims"]] == ["FRONT_EXPLICIT_TIME", "FRONT_EXPLICIT_PURPOSE"]
    assert "Theo nhật ký bến, vào năm 1902, người coi bến không buộc thuyền." in result["answer"]
    assert "Theo biên bản đội bến, để đánh dấu lối lên, người trông sân dựng cột gỗ." in result["answer"]
    assert temporal["value"] not in result["answer"] and purpose["value"] not in result["answer"]
    ref, = report["source_reference_trace"]
    assert ref["claim_ids"] == [lore["knowledge_id"]]
    assert ref["source_urls"] == lore["sources"]
    lines = result["answer"].splitlines()
    assert lines[ref["answer_line_index"]] == f"{location['name']}. Truyền thuyết hoặc giai thoại. {lore['value']}"
    assert ref["answer_line_index"] >= 2 + 2 * report["body_editorial"]["paragraph_count"]
    assert not any("SYNTHESIS" in gap or "REFERENCE" in gap for gap in guide_delivery_review(query, ["script"], result)["gaps"])

    changed_reference = deepcopy(result)
    changed_receipt = changed_reference["cognition"]["guide_quality"]["source_reference_trace"][0]
    ref_idx = changed_receipt["answer_line_index"]
    reference_lines = lines.copy()
    reference_lines[ref_idx] = reference_lines[ref_idx].replace(location["name"], "Bến khác")
    changed_receipt["paragraph_sha256"] = sha256(reference_lines[ref_idx].encode()).hexdigest()
    changed_reference["answer"] = "\n".join(reference_lines)
    assert "SOURCE_REFERENCE_MISMATCH" in guide_delivery_review(query, ["script"], changed_reference)["gaps"]

    trace = report["rendered_claims"][0]
    idx = trace["answer_line_index"]
    lines[idx] = lines[idx].replace("1902", "1903")
    trace["paragraph_sha256"] = sha256(lines[idx].encode()).hexdigest()
    result["answer"] = "\n".join(lines)
    assert "SYNTHESIS_RECONSTRUCTION_MISMATCH" in guide_delivery_review(query, ["script"], result)["gaps"]


def test_narration_excerpts_uncertain_or_ambiguous_scope_without_synthesis():
    location = subject("inconclusive", "Nơi Đèn Mẫu")
    query = "Soạn bài viết thuyết minh về lịch sử Nơi Đèn Mẫu"
    values = ["Sổ làng ghi rằng người gác bến có thể đã kéo cửa khi trời tối.",
              "Bản ghi nêu rằng giả thuyết người coi bến rời đi vào năm 1902 chưa được xác minh.",
              "Nhật ký đồi chép rằng tương truyền người coi bến rời đi khi trời tối.",
              "Nhật ký đội bến ghi rằng người coi sân đưa hàng vào kho.",
              "Tư liệu mẫu ghi rằng người coi bến không dựng cột gỗ để đánh dấu lối lên."]
    rows = [claim(location, f"held:{i}", "topic:09", value, claim_slot=f"slot:{i}")
            for i, value in enumerate(values)]
    result, report = answer(query, [location], rows)
    assert report["synthesis_state"] == "SOURCE_EXCERPT"
    assert report["synthesized_claim_count"] == 0 and not report["accepted"]
    assert "trích dữ kiện để chuẩn bị" in result["answer"]
    assert all(value in result["answer"] for value in values)
