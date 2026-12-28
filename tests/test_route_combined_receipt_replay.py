"""Replay an independently admitted combined route receipt using the existing rubric."""
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from knowledge_recognition import recognize
from qa.operational_evidence import assess_operation, provider_review_scope, scoped_provider_answer
from selfqa_catalog import fingerprint


WHEN = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
QUESTION = "Từ Huế đến Đà Nẵng bao xa và mất bao lâu?"
URL = "https://example.invalid/reviewed-operational-source"
COORDS = [[1.0, 2.0], [3.0, 4.0]]  # synthetic; no route or external provider


class CombinedRouteReceiptReplayTests(unittest.TestCase):
    def setUp(self):
        context = patch.dict(os.environ, {"VERCEL_ENV": "qa", "HDVIA_AUTOMATION_STOP": "1",
                                           "HDVIA_PRODUCTION_LEDGER_READ": "0"})
        context.start()
        self.addCleanup(context.stop)
        for key in ("VERCEL", "DATABASE_URL", "POSTGRES_URL", "HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"):
            os.environ.pop(key, None)
        coordinates = patch("qa.operational_evidence._coordinates", return_value=COORDS)
        coordinates.start()
        self.addCleanup(coordinates.stop)

    def receipt(self, **changes):
        row = dict(receipt_id="route-scope", domain="ROUTE", field="scope",
                   provider_revision="synthetic-1", status="AUTHORIZED", transport_status=200,
                   request_sha256=fingerprint(QUESTION),
                   subject_ids=[e["entity_id"] for e in recognize(QUESTION)["entities"]],
                   source_url=URL, coordinates=COORDS, fact="Tuyến mẫu dài 90 km, mất 2 giờ.",
                   observed_at="2026-12-26T15:50:00+00:00", valid_from="2026-12-26T15:00:00+00:00",
                   valid_to="2026-12-26T18:00:00+00:00")
        return dict(row, **changes)

    def answer(self, rows):
        return scoped_provider_answer(QUESTION, "ROUTE")

    def test_complete_combined_receipt_is_replayed_and_accepted_by_existing_assessor(self):
        row = self.receipt()
        with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
            result = self.answer([row])
            self.assertEqual(result["data_status"], "LIVE")
            self.assertEqual(result["operational_evidence"], [row])
            self.assertIsNone(assess_operation(QUESTION, "ROUTE", result, WHEN))

    def test_partial_combined_receipt_is_not_replayed(self):
        for fact in ("Tuyến mẫu dài 90 km.", "Thời gian mẫu 2 giờ."):
            with self.subTest(fact=fact):
                row = self.receipt(fact=fact)
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer([row])["data_status"], "UNKNOWN")

    def test_clock_speed_negation_and_uncertainty_do_not_establish_route_quantities(self):
        cases = (
            "Tuyến mẫu dài 90 km, khởi hành lúc 7 giờ.",
            "Quãng đường 90 km. Cập nhật lúc 8 giờ 30 phút.",
            "Thời gian đi 2 giờ, tốc độ tối đa 80 km/h.",
            "Tuyến mẫu dài 90 km/h, mất 2 giờ.",
            "Tuyến mẫu dài 90 km / h, mất 2 giờ.",
            "Quãng đường 90 km mỗi giờ, mất 2 giờ.",
            "Tuyến mẫu không dài 90 km, mất 2 giờ.",
            "Tuyến mẫu dài 90 km, chưa xác nhận mất 2 giờ.",
            "Quãng đường 90 km, thời gian đi 7 giờ sáng.",
            "Tuyến mẫu dài 90 km, mất 2 giờ hay 3 giờ?",
            "Tuyến mẫu dài 90 km, mất 2 giờ; chưa xác nhận.",
            "Tuyến mẫu dài 90 km; quãng đường 120 km; mất 2 giờ.",
            "Tuyến mẫu dài 90 km; mất 2 giờ; thời gian đi 3 giờ.",
            "Tuyến mẫu dài 90 km; mất 2 giờ/km.",
        )
        for fact in cases:
            with self.subTest(fact=fact):
                row = self.receipt(fact=fact)
                # Test both the serving path and an independently constructed
                # answer with the same alleged receipt.
                alleged = dict(data_status="LIVE", subjects=recognize(QUESTION)["entities"],
                               sources=[URL], operational_evidence=[row], answer=fact,
                               knowledge_evidence=[])
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer([row])["data_status"], "UNKNOWN")
                    self.assertEqual(assess_operation(QUESTION, "ROUTE", alleged, WHEN),
                                     "operational_coverage_incomplete")

    def test_explicit_distance_and_duration_with_decimal_and_minutes(self):
        fact = "Quãng đường: 90,5 km; thời gian di chuyển: 2 giờ 15 phút."
        row = self.receipt(fact=fact)
        with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
            result = self.answer([row])
            self.assertEqual(result["data_status"], "LIVE")
            self.assertIsNone(assess_operation(QUESTION, "ROUTE", result, WHEN))

    def test_whole_route_scope_grammar_and_independent_assessor(self):
        cases = (
            ("Tuyến mẫu dài 90 km. Làm thủ tục mất 2 giờ.", False),
            ("Tuyến mẫu dài 90 km. Chờ phà mất 30 phút.", False),
            ("Tuyến mẫu dài 90 km. Thời lượng tham quan 2 giờ.", False),
            ("Chiều dài tuyến 90 km, thời gian di chuyển 2 giờ.", True),
            ("Chiều dài 90 km và thời gian di chuyển 2 giờ.", True),
            ("Chiều dài 90 km, thời gian di chuyển 2 giờ.", True),
            ("Tuyến mẫu dài 90 km, mất 2 giờ. Không thu phí.", True),
            ("Tuyến mẫu dài 90 km, thời gian di chuyển 2 giờ.", True),
            ("Đường hầm dài 2 km. Thời gian di chuyển cả tuyến mất 2 giờ.", False),
            ("Tuyến mẫu dài 90 km. Ăn trưa mất 30 phút.", False),
            ("Tuyến mẫu dài 90 km. Đổi vé mất 30 phút.", False),
            ("Tuyến thử Huế đến Đà Nẵng dài 90 km, mất 2 giờ.", True),
            ("Tuyến thử Đà Nẵng đến Huế dài 90 km, mất 2 giờ.", False),
            ("Tuyến thử Huế đến Hà Nội dài 90 km, mất 2 giờ.", False),
            ("Quãng đường 90 km của đoạn đầu, thời gian di chuyển 2 giờ.", False),
            ("Quãng đường 90 km, mất 2 giờ cho đoạn đầu.", False),
            ("Chiều dài 90 km, thời gian di chuyển 2 giờ; số liệu chưa xác nhận.", False),
            ("Quãng đường 90 km và mất 2 giờ, không thu phí.", True),
            ("Quãng đường toàn tuyến 90 km, thời gian di chuyển cả tuyến mất 2 giờ.", True),
            ("Quãng đường 90 km, mất 2 giờ 15 phút/km.", False),
            ("Quãng đường 90 km, mất 2 giờ 30 phút sáng.", False),
            ("Tuyến mẫu dài 90 km, mất 2 giờ hoặc 3 giờ.", False),
            ("Tuyến mẫu dài 90 km, mất 2 giờ nhưng chỉ tính đoạn đầu.", False),
        )
        for fact, valid in cases:
            with self.subTest(fact=fact):
                row = self.receipt(fact=fact)
                alleged = dict(data_status="LIVE", subjects=recognize(QUESTION)["entities"],
                               sources=[URL], operational_evidence=[row], answer=fact,
                               knowledge_evidence=[])
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer([row])["data_status"], "LIVE" if valid else "UNKNOWN")
                    self.assertEqual(assess_operation(QUESTION, "ROUTE", alleged, WHEN),
                                     None if valid else "operational_coverage_incomplete")

    def test_legacy_route_quantity_mutation_matrix(self):
        valid = "Quãng đường toàn tuyến 90 km; thời gian di chuyển cả tuyến 2 giờ."
        invalid = (
            valid.replace("Quãng đường toàn tuyến", "Đoạn đường hầm có chiều dài"),
            valid.replace("Quãng đường toàn tuyến", "Quãng đường đi bộ đến bến xe"),
            valid.replace("90 km", "90 km/h"),
            valid.replace("90 km", "90 km cho mỗi chặng"),
            valid.replace("90 km", "90 km hoặc 100 km"),
            valid.replace("90 km", "90 km chưa xác nhận"),
            valid.replace("thời gian di chuyển cả tuyến", "thời gian chờ xe"),
            valid.replace("thời gian di chuyển cả tuyến", "thời gian tham quan"),
            valid.replace("2 giờ", "2 giờ sáng"),
            valid.replace("2 giờ", "2 giờ mỗi ngày"),
            valid.replace("2 giờ", "2 giờ 15 phút/km"),
            valid.replace("2 giờ", "2 giờ cho đoạn cuối"),
            valid + " Số đo chỉ là ví dụ không có căn cứ.",
            valid + " Thời gian di chuyển 3 giờ.",
            valid + " Chiều dài 120 km.",
            "Tuyến mẫu dài 90 km, mất 2 giờ. Tuy nhiên chỉ tính đoạn đi bộ.",
            "Quãng đường 90 km, thời gian đi 2 giờ. Không phải toàn tuyến.",
        )
        for fact in invalid:
            with self.subTest(fact=fact):
                row = self.receipt(fact=fact)
                alleged = dict(data_status="LIVE", subjects=recognize(QUESTION)["entities"],
                               sources=[URL], operational_evidence=[row], answer=fact,
                               knowledge_evidence=[])
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer([row])["data_status"], "UNKNOWN")
                    self.assertEqual(assess_operation(QUESTION, "ROUTE", alleged, WHEN),
                                     "operational_coverage_incomplete")
        row = self.receipt(fact=valid)
        with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
            result = self.answer([row])
            self.assertEqual(result["data_status"], "LIVE")
            self.assertIsNone(assess_operation(QUESTION, "ROUTE", result, WHEN))

    def test_assessor_cannot_select_scope_from_conflicting_or_mixed_receipts(self):
        complete = self.receipt()
        conflicting = self.receipt(receipt_id="other", fact="Tuyến mẫu dài 100 km, mất 3 giờ.")
        partial = self.receipt(receipt_id="distance", field="distance", fact="Tuyến mẫu dài 100 km.")
        alleged = dict(data_status="LIVE", subjects=recognize(QUESTION)["entities"],
                       sources=[URL], operational_evidence=[complete], answer=complete["fact"],
                       knowledge_evidence=[])
        for rows in ([complete, conflicting], [complete, partial]):
            with self.subTest(rows=[r["receipt_id"] for r in rows]):
                with provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer(rows)["data_status"], "UNKNOWN")
                    self.assertEqual(assess_operation(QUESTION, "ROUTE", alleged, WHEN),
                                     "operational_conflict")

    def test_coordinates_are_still_required_in_order(self):
        for coords in (None, COORDS[::-1], [[0, 0], [0, 0]]):
            with self.subTest(coords=coords):
                row = self.receipt(coordinates=coords)
                if coords is None:
                    row.pop("coordinates")
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer([row])["data_status"], "UNKNOWN")
                    alleged = dict(data_status="LIVE", subjects=recognize(QUESTION)["entities"],
                                   sources=[URL], operational_evidence=[row], answer=row["fact"])
                    self.assertEqual(assess_operation(QUESTION, "ROUTE", alleged, WHEN),
                                     "operational_snapshot_mismatch")

    def test_no_conflicting_or_mixed_partial_receipts(self):
        complete = self.receipt()
        other = self.receipt(receipt_id="other", fact="Tuyến mẫu dài 100 km, mất 3 giờ.")
        distance = self.receipt(receipt_id="distance", field="distance", fact="Tuyến mẫu dài 90 km.")
        for rows in ([complete, other], [complete, distance]):
            with self.subTest(rows=[r["receipt_id"] for r in rows]):
                with provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer(rows)["data_status"], "UNKNOWN")

    def test_unit_requests_cover_exactly_the_requested_quantities(self):
        from qa.operational_evidence import _required_fields

        facts = (
            ("Quãng đường 90 km.", {"distance"}),
            ("Mất 2 giờ.", {"duration"}),
            ("Tuyến từ Huế đến Đà Nẵng dài 90 km, mất 2 giờ.", {"distance", "duration"}),
            ("Tuyến từ Đà Nẵng đến Huế dài 90 km, mất 2 giờ.", set()),
            ("Khởi hành lúc 7 giờ.", set()),
        )
        for request, fields in (
                ("bao nhiêu km", {"distance"}), ("mấy cây số", {"distance"}),
                ("khoảng bao nhiêu ki-lô-mét", {"distance"}),
                ("mất bao nhiêu phút", {"duration"}), ("đi mấy tiếng", {"duration"}),
                ("mất bao nhiêu giờ", {"duration"}), ("mất mấy giờ", {"duration"}),
                ("bao xa và mất bao lâu", {"distance", "duration"}),
                ("bao xa và mất bao nhiêu phút", {"distance", "duration"}),
                ("bao nhiêu km và mất bao lâu", {"distance", "duration"}),
                ("bao nhiêu km và mất bao nhiêu phút", {"distance", "duration"}),
                ("may km va mat may tieng", {"distance", "duration"}),
                ("mất mấy tiếng và dài bao nhiêu cây số", {"distance", "duration"})):
            q = f"Từ Huế đến Đà Nẵng {request}?"
            for fact, available in facts:
                with self.subTest(request=request, fact=fact):
                    self.assertEqual(_required_fields(q, "ROUTE"), fields)
                    row = self.receipt(request_sha256=fingerprint(q), fact=fact)
                    alleged = dict(data_status="LIVE", subjects=recognize(q)["entities"],
                                   sources=[URL], operational_evidence=[row], answer=fact,
                                   knowledge_evidence=[])
                    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                        result = scoped_provider_answer(q, "ROUTE")
                        valid = fields <= available
                        self.assertEqual(result["data_status"], "LIVE" if valid else "UNKNOWN")
                        self.assertEqual(assess_operation(q, "ROUTE", alleged, WHEN) is None, valid)

    def test_all_nonempty_route_request_and_evidence_combinations(self):
        from itertools import combinations
        from qa.operational_evidence import _required_fields, _covered_fields

        prompts = {
            "distance": ("bao nhiêu km", "Quãng đường 90 km"),
            "duration": ("mất bao nhiêu phút", "Mất 2 giờ"),
            "departure": ("khởi hành lúc mấy giờ", "Khởi hành lúc 7 giờ"),
            "arrival": ("đến nơi lúc mấy giờ", "Đến nơi lúc 9 giờ"),
            "alternative": ("có tuyến thay thế nào", "Có tuyến thay thế qua điểm trung chuyển"),
        }
        subsets = [items for size in range(1, len(prompts) + 1)
                   for items in combinations(prompts, size)]
        entities = recognize(QUESTION)["entities"]
        for requested in subsets:
            query = "Từ Huế đến Đà Nẵng " + " và ".join(prompts[f][0] for f in requested) + "?"
            required = _required_fields(query, "ROUTE")
            self.assertEqual(required, set(requested))
            for supplied in subsets:
                fact = "; ".join(prompts[f][1] for f in supplied) + "."
                fields = _covered_fields({"scope": {"fact": fact}}, required, entities)
                self.assertEqual(required <= fields, set(requested) <= set(supplied), (query, fact))

    def test_route_schedule_aliases_and_partial_proof(self):
        cases = (
            ("mấy giờ xe xuất phát", "Xe xuất phát lúc 07:30.", True),
            ("mấy giờ xe khởi hành", "Đến nơi lúc 7 giờ.", False),
            ("giờ khởi hành là khi nào", "Giờ khởi hành: 07:15.", True),
            ("mấy giờ sẽ tới nơi", "Tới nơi lúc 9 giờ 30 phút.", True),
            ("khi nào đến bến", "Đến bến lúc 9h15.", True),
            ("mấy giờ thì tới nơi", "Tới nơi lúc 9 giờ.", True),
            ("mất mấy giờ thì đến", "Mất 2 giờ.", True),
            ("xuất phát lúc 7 giờ đến nơi mất bao lâu", "Mất 2 giờ.", True),
            ("mấy giờ xuất phát", "Mất 2 giờ.", False),
            ("có tuyến thay thế nào", "Đến nơi lúc 9 giờ.", False),
            ("bao xa và mấy giờ khởi hành", "Quãng đường 90 km, xuất phát lúc 07:15.", True),
            ("mất mấy tiếng và tới nơi khi nào", "Mất 2 giờ, tới nơi lúc 9 giờ.", True),
            ("có đường đi khác nào", "Đường đi khác qua bến trung chuyển.", True),
            ("có đường đi khác nào", "Có tuyến thay thế.", False),
            ("có tuyến thay thế nào", "Tuyến thay thế qua điểm chưa xác nhận.", False),
            ("khởi hành lúc mấy giờ", "Khởi hành lúc 27 giờ.", False),
            ("mấy giờ đến nơi", "Đến nơi lúc 10:75.", False),
            ("giờ khởi hành và giờ đến", "Khởi hành lúc 7 giờ, đến nơi lúc 9 giờ.", True),
            ("giờ khởi hành và giờ đến", "Khởi hành lúc 7 giờ, khởi hành lúc 9 giờ.", False),
            ("mấy giờ xe chạy và có tuyến khác nào", "Xe chạy lúc 7 giờ.", False),
            ("mấy giờ khởi hành", "Chưa xác nhận khởi hành lúc 7 giờ.", False),
            ("mấy giờ thì xe xuất bến", "Chuyến xe xuất bến lúc 7 giờ.", True),
            ("lúc nào xe bắt đầu đi", "Xe bắt đầu đi lúc 7 giờ.", True),
            ("có đường đi vòng nào", "Có đường vòng qua điểm trung chuyển.", True),
            ("có lộ trình nào khác", "Tuyến khác là 2 giờ.", False),
            ("có đường nào khác", "Tuyến khác là 90 km.", False),
            ("có đường nào khác", "Tuyến khác là đang cập nhật.", False),
            ("có đường nào khác", "Tuyến khác qua Đà Nẵng – Huế.", False),
            ("có đường nào khác", "Tuyến khác qua điểm chờ xác minh.", False),
            ("còn tuyến đường nào thay thế không", "Tuyến khác qua quốc lộ thử.", True),
        )
        for request, fact, valid in cases:
            with self.subTest(request=request, fact=fact):
                q = f"Từ Huế đến Đà Nẵng {request}?"
                row = self.receipt(request_sha256=fingerprint(q), fact=fact)
                alleged = dict(data_status="LIVE", subjects=recognize(q)["entities"],
                               sources=[URL], operational_evidence=[row], answer=fact,
                               knowledge_evidence=[])
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    result = scoped_provider_answer(q, "ROUTE")
                    self.assertEqual(result["data_status"], "LIVE" if valid else "UNKNOWN")
                    self.assertEqual(assess_operation(q, "ROUTE", alleged, WHEN) is None, valid)

    def test_separate_clock_fields_must_match_roles_even_with_valid_coordinates(self):
        q = "Từ Huế đến Đà Nẵng mấy giờ khởi hành và mấy giờ đến nơi?"
        start = self.receipt(request_sha256=fingerprint(q), field="departure", fact="Khởi hành lúc 7 giờ.")
        end = self.receipt(request_sha256=fingerprint(q), receipt_id="other", field="arrival", fact="Đến nơi lúc 9 giờ.")
        for rows, expected in (([start, end], "LIVE"), ([start], "UNKNOWN"),
                               ([start, dict(end, fact=start["fact"])], "UNKNOWN")):
            with self.subTest(expected=expected), provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
                result = scoped_provider_answer(q, "ROUTE")
                self.assertEqual(result["data_status"], expected)
                alleged = dict(data_status="LIVE", subjects=recognize(q)["entities"],
                               sources=[URL], operational_evidence=rows,
                               answer="\n".join(row["fact"] for row in rows), knowledge_evidence=[])
                self.assertEqual(assess_operation(q, "ROUTE", alleged, WHEN) is None, expected == "LIVE")

    def test_route_questions_without_travel_quantities_keep_their_scope(self):
        from answer_focus import route_measurement_fields

        for request, fact in (("có tuyến thay thế nào", "Có tuyến thử thay thế qua điểm trung chuyển."),
                              ("khởi hành lúc mấy giờ", "Khởi hành lúc 7 giờ."),
                              ("mấy giờ xuất phát", "Xuất phát lúc 7 giờ.")):
            with self.subTest(request=request):
                q = f"Từ Huế đến Đà Nẵng {request}?"
                self.assertEqual(route_measurement_fields(q), set())
                row = self.receipt(request_sha256=fingerprint(q), fact=fact)
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    result = scoped_provider_answer(q, "ROUTE")
                    self.assertEqual(result["data_status"], "LIVE")
                    self.assertIsNone(assess_operation(q, "ROUTE", result, WHEN))

    def test_non_quantity_or_unsupported_request_cannot_consume_measurement_only_receipt(self):
        from answer_focus import route_measurement_fields

        for request in ("có tuyến thay thế nào", "mấy giờ xe khởi hành", "mấy giờ sẽ tới nơi",
                        "tốc độ bao nhiêu km/h", "đi hết mấy dặm", "có bao nhiêu cây cầu"):
            q = f"Từ Huế đến Đà Nẵng {request}?"
            for field, fact in (("scope", "Tuyến từ Huế đến Đà Nẵng dài 90 km, mất 2 giờ."),
                                ("distance", "Quãng đường 90 km.")):
                with self.subTest(request=request, field=field):
                    self.assertEqual(route_measurement_fields(q), set())
                    row = self.receipt(request_sha256=fingerprint(q), field=field, fact=fact)
                    alleged = dict(data_status="LIVE", subjects=recognize(q)["entities"],
                                   sources=[URL], operational_evidence=[row], answer=fact,
                                   knowledge_evidence=[])
                    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                        self.assertEqual(scoped_provider_answer(q, "ROUTE")["data_status"], "UNKNOWN")
                        self.assertEqual(assess_operation(q, "ROUTE", alleged, WHEN),
                                         "operational_coverage_incomplete")

    def test_typed_field_names_cannot_override_contradictory_measurements(self):
        distance = self.receipt(receipt_id="distance", field="distance", fact="Quãng đường 90 km.")
        duration = self.receipt(receipt_id="duration", field="duration", fact="Mất 2 giờ.")
        for invalid in (
                dict(distance, fact="Tốc độ 90 km/h."),
                dict(distance, fact="Tuyến từ Đà Nẵng đến Huế dài 90 km."),
                dict(distance, fact="Mất 2 giờ."),
                dict(distance, unit="km/h"),
                dict(duration, unit="km"),
                dict(duration, fact="Khởi hành lúc 7 giờ."),
                dict(duration, fact="Chờ phà mất 2 giờ."),
                dict(duration, fact="Quãng đường 90 km.")):
            rows = [invalid, duration] if invalid["field"] == "distance" else [distance, invalid]
            with self.subTest(invalid=invalid["fact"], unit=invalid.get("unit")):
                alleged = dict(data_status="LIVE", subjects=recognize(QUESTION)["entities"],
                               sources=[URL], operational_evidence=rows,
                               answer="\n".join(r["fact"] for r in rows), knowledge_evidence=[])
                with provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer(rows)["data_status"], "UNKNOWN")
                    self.assertEqual(assess_operation(QUESTION, "ROUTE", alleged, WHEN),
                                     "operational_coverage_incomplete")

    def test_existing_split_fields_still_replay(self):
        rows = [self.receipt(receipt_id="distance", field="distance", fact="Tuyến mẫu dài 90 km."),
                self.receipt(receipt_id="duration", field="duration", fact="Tuyến mẫu mất 2 giờ.")]
        with provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
            result = self.answer(rows)
            self.assertEqual(result["operational_evidence"], rows)
            self.assertIsNone(assess_operation(QUESTION, "ROUTE", result, WHEN))


if __name__ == "__main__":
    unittest.main()
