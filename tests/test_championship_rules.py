import json
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import championship as module
from flask import Flask
from championship import (
    add_months, event_open, init_schema, register_championship,
    sunday_key, _safe_question, _score_attempt, _available_questions,
)

VN = ZoneInfo("Asia/Ho_Chi_Minh")


class ChampionshipScheduleTests(unittest.TestCase):
    def test_opens_only_on_sunday_between_20_and_21(self):
        self.assertTrue(event_open(datetime(2026, 12, 6, 20, 0, 0, tzinfo=VN)))
        self.assertTrue(event_open(datetime(2026, 12, 6, 20, 59, 59, tzinfo=VN)))
        self.assertFalse(event_open(datetime(2026, 12, 6, 19, 59, 59, tzinfo=VN)))
        self.assertFalse(event_open(datetime(2026, 12, 6, 21, 0, 0, tzinfo=VN)))
        self.assertFalse(event_open(datetime(2026, 12, 5, 20, 30, 0, tzinfo=VN)))

    def test_sunday_week_key(self):
        self.assertEqual(sunday_key(datetime(2026, 12, 6, 20, 0, tzinfo=VN)), "2026-12-06")
        self.assertEqual(sunday_key(datetime(2026, 12, 7, 8, 0, tzinfo=VN)), "2026-12-06")

    def test_six_month_transition_uses_calendar_months(self):
        self.assertEqual(
            add_months(datetime(2026, 8, 31, 20, 0, tzinfo=VN), 6),
            datetime(2027, 2, 28, 20, 0, tzinfo=VN),
        )


class ChampionshipStorageAndRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "championship.sqlite3"

        def connect():
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            return conn

        self.db = connect
        init_schema(self.db)
        repo_root = Path(__file__).resolve().parents[1]
        self.app = Flask(
            __name__,
            template_folder=str(repo_root / "templates"),
            static_folder=str(repo_root / "static"),
        )
        self.app.secret_key = "test-only-secret"
        # The real application provides the login endpoint; mirror that route
        # in this isolated blueprint fixture so url_for() matches production.
        self.app.add_url_rule(
            "/login",
            endpoint="login",
            view_func=lambda: "login",
            methods=["GET"],
        )
        self.user = None
        register_championship(
            self.app, self.db,
            current_user=lambda: self.user,
            csrf_token=lambda: "csrf-test",
            require_csrf=lambda: True,
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_unrelated_public_request_needs_no_championship_schema_or_identity(self):
        from unittest.mock import patch
        # A fresh Flask fixture with no schema setup yet.
        app = Flask(__name__)
        app.secret_key = "qa-only"
        app.add_url_rule("/", endpoint="home", view_func=lambda: "home")
        app.add_url_rule("/login", endpoint="login", view_func=lambda: "login")
        with patch.object(module, "init_schema") as schema, patch.object(module, "event_open", return_value=False):
            from unittest.mock import Mock
            identity = Mock(return_value=None)
            register_championship(app, self.db, identity, lambda: "csrf", lambda: True)
            self.assertEqual(app.test_client().get("/").status_code, 200)
            schema.assert_not_called()
            identity.assert_not_called()

    def test_exam_lock_still_checks_active_attempt_during_window(self):
        from unittest.mock import patch
        app = Flask(__name__)
        app.secret_key = "qa-only"
        app.add_url_rule("/api/example", endpoint="example", view_func=lambda: "ok")
        app.add_url_rule("/login", endpoint="login", view_func=lambda: "login")
        with patch.object(module, "init_schema") as schema, patch.object(module, "event_open", return_value=True), patch.object(module, "_active_attempt", return_value={"id":"qa-attempt"}) as attempt:
            register_championship(app, self.db, lambda: {"id":42, "role":"USER"}, lambda:"csrf", lambda:True)
            response = app.test_client().get("/api/example")
            self.assertEqual(response.status_code, 423)
            self.assertEqual(response.get_json()["code"], "CHAMPIONSHIP_LOCK")
            schema.assert_called_once()
            attempt.assert_called_once()

    def test_exam_lock_reinitializes_when_database_changes(self):
        from unittest.mock import patch
        app = Flask(__name__)
        app.secret_key = "qa-only"
        app.add_url_rule("/api/example", endpoint="example", view_func=lambda: "ok")
        app.add_url_rule("/login", endpoint="login", view_func=lambda: "login")
        register_championship(app, self.db, lambda: {"id":42, "role":"USER"},
                              lambda:"csrf", lambda:True, schema_identity=lambda: str(self.db_path))
        with patch.object(module, "event_open", return_value=True):
            client = app.test_client()
            self.assertEqual(client.get("/api/example").status_code, 200)
            self.db_path = Path(self.tmp.name) / "replacement.sqlite3"
            self.assertEqual(client.get("/api/example").status_code, 200)
            c = self.db()
            c.execute("INSERT INTO championship_attempts(id,user_id,week_key,started_at,deadline_at,question_ids_json) VALUES(?,?,?,?,?,?)",
                      ("qa-active",42,"2026-12-13","2026-12-13T20:00:00+07:00","2026-12-13T21:00:00+07:00","[]"))
            c.commit()
            c.close()
            response = client.get("/api/example")
            self.assertEqual(response.status_code, 423)
            self.assertEqual(response.get_json()["code"], "CHAMPIONSHIP_LOCK")

    def test_public_landing_is_available_without_login_outside_exam_window(self):
        old_now = module.local_now
        module.local_now = lambda: datetime(2026, 12, 5, 9, 0, tzinfo=VN)
        try:
            response = self.client.get("/championship/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Thông tin cuộc thi được mở công khai".encode(), response.data)
            self.assertNotIn(b"200.000", response.data)
            status = self.client.get("/championship/api/status")
            self.assertEqual(status.status_code, 200)
            self.assertFalse(status.get_json()["visible"])
        finally:
            module.local_now = old_now

    def test_public_landing_is_available_without_login_during_exam_window(self):
        old_now = module.local_now
        module.local_now = lambda: datetime(2026, 12, 6, 20, 15, tzinfo=VN)
        try:
            response = self.client.get("/championship/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Thông tin cuộc thi được mở công khai".encode(), response.data)
            self.assertNotIn(b"200.000", response.data)
        finally:
            module.local_now = old_now

    def test_questions_remain_available_to_multiple_participants_in_same_week(self):
        conn = self.db()
        conn.execute(
            "INSERT INTO championship_questions(id,topic,difficulty,question,options_json,correct_index,explanation,source_url,verified,active,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("q-shared", "Lịch sử", "FOUNDATION", "Câu dùng chung", '["A","B","C","D"]', 0, "Giải thích", "https://example.org", 1, 1, "2026-12-01T00:00:00+07:00"),
        )
        # Legacy weekly usage rows must not globally consume a question.
        conn.execute(
            "INSERT INTO championship_question_usage(question_id,used_week,used_at) VALUES(?,?,?)",
            ("q-shared", "2026-12-06", "2026-12-06T20:00:00+07:00"),
        )
        conn.commit()
        conn.close()

        first_draw = [row["id"] for row in _available_questions(self.db, "FOUNDATION", "2026-12-06")]
        second_draw = [row["id"] for row in _available_questions(self.db, "FOUNDATION", "2026-12-06")]
        self.assertEqual(first_draw, ["q-shared"])
        self.assertEqual(second_draw, ["q-shared"])

    def test_exact_200_question_bank_is_available_for_every_attempt(self):
        conn = self.db()
        options = '["A","B","C","D"]'
        for difficulty, count in module.WEEKLY_COUNTS.items():
            for index in range(count):
                qid = f"{difficulty.lower()}-{index}"
                conn.execute(
                    "INSERT INTO championship_questions(id,topic,difficulty,question,options_json,correct_index,explanation,source_url,verified,active,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (qid, "Kiến thức du lịch", difficulty, f"Câu hỏi {qid}", options, 0, "Giải thích", "https://example.org", 1, 1, "2026-12-01T00:00:00+07:00"),
                )
        conn.commit()
        conn.close()

        for _participant in range(3):
            total = 0
            for difficulty, needed in module.WEEKLY_COUNTS.items():
                pool = _available_questions(self.db, difficulty, "2026-12-06")
                self.assertEqual(len(pool), needed)
                total += len(pool)
            self.assertEqual(total, module.TOTAL_QUESTIONS)

    def _training_material_candidate(self, **fields):
        """Parser tokens only. No official question or approved material."""
        self.user = {"id": 99, "role": "ADMIN"}
        payload = {
            "topic": "T", "difficulty": "FOUNDATION", "question": "T",
            "options": ["A", "B", "C", "D"], "correct_index": 0,
            "explanation": "T", "source_url": "https://example.org/source",
            "source_ref": "T",
        }
        response = self.client.post("/championship/admin/questions/import", data={
            "csrf_token": "csrf-test",
            "questions_json": json.dumps([{**payload, **fields}]),
        })
        self.assertEqual(response.status_code, 302)
        c = self.db()
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM championship_questions").fetchone()[0], 0)
        return c.execute("SELECT id FROM championship_question_candidates").fetchone()

    def test_training_material_rejects_boolean_index(self):
        for value in (False, True):
            with self.subTest(value=value):
                self.assertIsNone(self._training_material_candidate(correct_index=value))

    def test_training_material_flags_canonically_equal_choices(self):
        candidate = self._training_material_candidate(
            options=["Đà Nẵng", " ĐA\u0300    NẴNG ", "C", "D"]
        )
        self.assertIsNotNone(candidate)
        response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/qa",
            data={"csrf_token": "csrf-test"},
        )
        self.assertEqual(response.status_code, 302)
        c = self.db()
        self.addCleanup(c.close)
        qa = json.loads(c.execute(
            "SELECT qa_json FROM championship_question_candidates WHERE id=?", (candidate["id"],)
        ).fetchone()["qa_json"])
        self.assertEqual(qa["status"], "FAIL")
        self.assertTrue(qa["blocking"])
        self.assertIn("Các lựa chọn không được trùng nhau.", qa["critical_warnings"])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM championship_questions").fetchone()[0], 0)

    def test_imported_question_is_candidate_even_if_payload_claims_verified(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Lịch sử", "difficulty": "FOUNDATION",
            "question": "Câu hỏi chờ duyệt", "options": ["A", "B", "C", "D"],
            "correct_index": 0, "explanation": "Giải thích",
            "source_url": "https://example.org/source", "verified": True,
            "source_excerpt": "Đoạn căn cứ",
        }]
        response = self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        self.assertEqual(response.status_code, 302)
        conn = self.db()
        candidate = conn.execute(
            "SELECT * FROM championship_question_candidates WHERE question=?",
            ("Câu hỏi chờ duyệt",),
        ).fetchone()
        official_count = conn.execute(
            "SELECT COUNT(*) AS n FROM championship_questions WHERE question=?",
            ("Câu hỏi chờ duyệt",),
        ).fetchone()["n"]
        conn.close()
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["status"], "PENDING")
        self.assertEqual(official_count, 0)

    def test_only_explicit_admin_approval_promotes_candidate_and_writes_audit(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Văn hóa", "difficulty": "SPECIALIST",
            "question": "Câu hỏi được duyệt", "options": ["A", "B", "C", "D"],
            "correct_index": 2, "explanation": "Giải thích",
            "source_url": "https://example.org/source",
            "source_excerpt": "Đoạn căn cứ được trích từ nguồn tham khảo.",
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        candidate = conn.execute(
            "SELECT id FROM championship_question_candidates WHERE question=?",
            ("Câu hỏi được duyệt",),
        ).fetchone()
        conn.close()
        qa_response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/qa",
            data={"csrf_token": "csrf-test"},
        )
        self.assertEqual(qa_response.status_code, 302)
        response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/review",
            data={"csrf_token": "csrf-test", "decision": "APPROVE"},
        )
        self.assertEqual(response.status_code, 302)
        conn = self.db()
        official = conn.execute(
            "SELECT verified,active FROM championship_questions WHERE question=?",
            ("Câu hỏi được duyệt",),
        ).fetchone()
        audit = conn.execute(
            "SELECT reviewer_id,decision,official_question_id FROM championship_question_review_audit WHERE candidate_id=? AND decision='APPROVE' ORDER BY created_at DESC LIMIT 1",
            (candidate["id"],),
        ).fetchone()
        conn.close()
        self.assertEqual((official["verified"], official["active"]), (1, 1))
        self.assertEqual(audit["reviewer_id"], 99)
        self.assertEqual(audit["decision"], "APPROVE")
        self.assertTrue(audit["official_question_id"])

    def test_candidate_edit_creates_version_snapshot_and_audit(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Địa lý", "difficulty": "FOUNDATION",
            "question": "Câu hỏi bản đầu", "options": ["A", "B", "C", "D"],
            "correct_index": 1, "explanation": "Giải thích",
            "source_url": "https://example.org/source",
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        candidate = conn.execute(
            "SELECT id FROM championship_question_candidates WHERE question=?",
            ("Câu hỏi bản đầu",),
        ).fetchone()
        conn.close()
        response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/edit",
            data={
                "csrf_token": "csrf-test", "reason": "Làm rõ cách diễn đạt",
                "topic": "Địa lý Việt Nam", "difficulty": "SPECIALIST",
                "question": "Câu hỏi bản hai", "option_0": "A", "option_1": "B",
                "option_2": "C", "option_3": "D", "correct_index": "2",
                "explanation": "Giải thích đã cập nhật",
                "source_url": "https://example.org/source",
                "source_excerpt": "Trích đoạn", "source_updated_at": "2026-12-05",
                "source_ref": "knowledge-123",
            },
        )
        self.assertEqual(response.status_code, 302)
        conn = self.db()
        updated = conn.execute(
            "SELECT question,version,status FROM championship_question_candidates WHERE id=?",
            (candidate["id"],),
        ).fetchone()
        history = conn.execute(
            "SELECT version,snapshot_json,editor_id FROM championship_question_candidate_versions WHERE candidate_id=?",
            (candidate["id"],),
        ).fetchone()
        audit = conn.execute(
            "SELECT decision,reviewer_id FROM championship_question_review_audit WHERE candidate_id=? ORDER BY created_at DESC LIMIT 1",
            (candidate["id"],),
        ).fetchone()
        conn.close()
        self.assertEqual((updated["question"], updated["version"], updated["status"]), ("Câu hỏi bản hai", 2, "PENDING"))
        self.assertEqual(history["version"], 1)
        self.assertIn("Câu hỏi bản đầu", history["snapshot_json"])
        self.assertEqual(history["editor_id"], 99)
        self.assertEqual((audit["decision"], audit["reviewer_id"]), ("EDIT", 99))

    def test_import_ignores_client_supplied_qa_pass_and_requires_server_recheck(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Địa lý", "difficulty": "FOUNDATION",
            "question": "Câu không được tin QA từ payload", "options": ["A", "B", "C", "D"],
            "correct_index": 1, "explanation": "Giải thích",
            "source_url": "https://example.org/source",
            "source_excerpt": "Trích đoạn căn cứ",
            "qa": {
                "schema_version": 1, "status": "PASS",
                "scope": "STRUCTURAL_ONLY", "blocking": False,
                "critical_warnings": [], "candidate_version": 1,
                "checked_by": 99, "checked_at": "2026-12-05T12:00:00+07:00",
            },
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        row = conn.execute(
            "SELECT id,qa_json FROM championship_question_candidates WHERE question=?",
            ("Câu không được tin QA từ payload",),
        ).fetchone()
        conn.close()
        qa = json.loads(row["qa_json"])
        self.assertEqual(qa["status"], "PENDING_RECHECK")
        self.assertTrue(qa["blocking"])
        response = self.client.post(
            f"/championship/admin/questions/candidates/{row['id']}/review",
            data={"csrf_token": "csrf-test", "decision": "APPROVE"},
        )
        self.assertEqual(response.status_code, 409)

    def test_import_rejects_malformed_https_source_url(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Địa lý", "difficulty": "FOUNDATION",
            "question": "Câu nguồn sai định dạng", "options": ["A", "B", "C", "D"],
            "correct_index": 1, "explanation": "Giải thích",
            "source_url": "https://",
            "source_excerpt": "Trích đoạn căn cứ",
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM championship_question_candidates WHERE question=?",
            ("Câu nguồn sai định dạng",),
        ).fetchone()["n"]
        conn.close()
        self.assertEqual(count, 0)

    def test_structural_qa_requires_source_traceability_and_binds_candidate_version(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Địa lý", "difficulty": "FOUNDATION",
            "question": "Câu thiếu căn cứ", "options": ["A", "B", "C", "D"],
            "correct_index": 1, "explanation": "Giải thích",
            "source_url": "https://example.org/source",
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        candidate = conn.execute(
            "SELECT id FROM championship_question_candidates WHERE question=?",
            ("Câu thiếu căn cứ",),
        ).fetchone()
        conn.close()
        self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/qa",
            data={"csrf_token": "csrf-test"},
        )
        conn = self.db()
        qa = json.loads(conn.execute(
            "SELECT qa_json FROM championship_question_candidates WHERE id=?",
            (candidate["id"],),
        ).fetchone()["qa_json"])
        conn.close()
        self.assertEqual(qa["status"], "FAIL")
        self.assertTrue(qa["blocking"])
        self.assertEqual(qa["scope"], "STRUCTURAL_ONLY")
        self.assertIn("Thiếu trích đoạn căn cứ", qa["critical_warnings"][0])
        response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/review",
            data={"csrf_token": "csrf-test", "decision": "APPROVE"},
        )
        self.assertEqual(response.status_code, 409)

    def test_candidate_edit_invalidates_previous_qa_and_blocks_approval(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Địa lý", "difficulty": "FOUNDATION",
            "question": "Câu đã có QA đạt", "options": ["A", "B", "C", "D"],
            "correct_index": 1, "explanation": "Giải thích",
            "source_url": "https://example.org/source",
            "qa": {"status": "PASS"},
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        candidate = conn.execute(
            "SELECT id FROM championship_question_candidates WHERE question=?",
            ("Câu đã có QA đạt",),
        ).fetchone()
        conn.close()
        self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/edit",
            data={
                "csrf_token": "csrf-test", "reason": "Thay đổi nội dung",
                "topic": "Địa lý", "difficulty": "FOUNDATION",
                "question": "Câu đã chỉnh sửa", "option_0": "A", "option_1": "B",
                "option_2": "C", "option_3": "D", "correct_index": "1",
                "explanation": "Giải thích mới",
                "source_url": "https://example.org/source",
            },
        )
        response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/review",
            data={"csrf_token": "csrf-test", "decision": "APPROVE"},
        )
        self.assertEqual(response.status_code, 409)
        conn = self.db()
        edited = conn.execute(
            "SELECT qa_json FROM championship_question_candidates WHERE id=?",
            (candidate["id"],),
        ).fetchone()
        official = conn.execute(
            "SELECT COUNT(*) AS n FROM championship_questions WHERE question=?",
            ("Câu đã chỉnh sửa",),
        ).fetchone()["n"]
        conn.close()
        self.assertIn("PENDING_RECHECK", edited["qa_json"])
        self.assertEqual(official, 0)

    def test_critical_candidate_warning_blocks_approval(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Lịch sử", "difficulty": "FOUNDATION",
            "question": "Câu có cảnh báo nghiêm trọng", "options": ["A", "B", "C", "D"],
            "correct_index": 0, "explanation": "Giải thích",
            "source_url": "https://example.org/source",
            "qa": {"critical_warnings": ["Nguồn mâu thuẫn"]},
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        candidate = conn.execute(
            "SELECT id FROM championship_question_candidates WHERE question=?",
            ("Câu có cảnh báo nghiêm trọng",),
        ).fetchone()
        conn.close()
        response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/review",
            data={"csrf_token": "csrf-test", "decision": "APPROVE"},
        )
        self.assertEqual(response.status_code, 409)
        conn = self.db()
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM championship_questions WHERE question=?",
            ("Câu có cảnh báo nghiêm trọng",),
        ).fetchone()["n"]
        conn.close()
        self.assertEqual(count, 0)

    def test_revision_and_rejection_require_a_reason(self):
        self.user = {"id": 99, "role": "ADMIN"}
        payload = [{
            "topic": "Địa lý", "difficulty": "FOUNDATION",
            "question": "Câu hỏi cần sửa", "options": ["A", "B", "C", "D"],
            "correct_index": 1, "explanation": "Giải thích",
            "source_url": "https://example.org/source",
        }]
        self.client.post(
            "/championship/admin/questions/import",
            data={"csrf_token": "csrf-test", "questions_json": json.dumps(payload)},
        )
        conn = self.db()
        candidate = conn.execute(
            "SELECT id FROM championship_question_candidates WHERE question=?",
            ("Câu hỏi cần sửa",),
        ).fetchone()
        conn.close()
        response = self.client.post(
            f"/championship/admin/questions/candidates/{candidate['id']}/review",
            data={"csrf_token": "csrf-test", "decision": "NEEDS_REVISION"},
        )
        self.assertEqual(response.status_code, 400)

    def test_question_payload_never_exposes_answer_key_or_source(self):
        row = {
            "id": "q1", "topic": "Lịch sử", "difficulty": "FOUNDATION",
            "question": "Câu hỏi thử nghiệm", "options_json": json.dumps(["A", "B", "C", "D"]),
            "correct_index": 2, "explanation": "Giải thích", "source_url": "https://example.org",
        }
        safe = _safe_question(row)
        self.assertEqual(set(safe), {"id", "topic", "difficulty", "question", "options"})
        self.assertNotIn("correct_index", safe)
        self.assertNotIn("source_url", safe)

    def test_attempt_score_is_computed_from_server_answer_key(self):
        conn = self.db()
        conn.execute(
            "INSERT INTO championship_questions(id,topic,difficulty,question,options_json,correct_index,explanation,source_url,verified,active,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("q1", "Lịch sử", "FOUNDATION", "Câu 1", '["A","B","C","D"]', 1, "Giải thích", "https://example.org", 1, 1, "2026-12-06T20:00:00+07:00"),
        )
        conn.execute(
            "INSERT INTO championship_attempts(id,user_id,week_key,started_at,deadline_at,question_ids_json,answers_json,status) VALUES(?,?,?,?,?,?,?,?)",
            ("a1", 7, "2026-12-06", "2026-12-06T20:00:00+07:00", "2026-12-06T21:00:00+07:00", '["q1"]', '{"q1":1}', "IN_PROGRESS"),
        )
        attempt = conn.execute("SELECT * FROM championship_attempts WHERE id='a1'").fetchone()
        conn.commit()
        conn.close()
        _score_attempt(self.db, attempt, "SUBMITTED", datetime(2026, 12, 6, 20, 5, tzinfo=VN))
        conn = self.db()
        result = conn.execute("SELECT score,correct_count,status FROM championship_attempts WHERE id='a1'").fetchone()
        conn.close()
        self.assertEqual((result["score"], result["correct_count"], result["status"]), (1, 1, "SUBMITTED"))

    def _seed_answer_attempt(self, uid=7, *, start="20:01:00", answers=None, week="2026-12-06"):
        conn = self.db()
        try:
            conn.execute(
                "INSERT INTO championship_attempts(id,user_id,week_key,started_at,deadline_at,"
                "question_ids_json,answers_json) VALUES(?,?,?,?,?,?,?)",
                (f"attempt-{week}-{uid}", uid, week, week+"T"+start+"+07:00",
                 week+"T21:00:00+07:00", '["slot-0","slot-1"]', json.dumps(answers or {})),
            )
            conn.commit()
        finally:
            conn.close()
        self.user = {"id": uid, "role": "USER"}

    def test_boolean_selections_are_rejected_without_changing_saved_integers(self):
        from unittest.mock import patch
        self._seed_answer_attempt()
        with patch.object(module, "local_now", return_value=datetime(2026, 12, 6, 20, 5, tzinfo=VN)):
            for choice in (0, 1, 2, 3):
                result = self.client.post("/championship/api/answer",
                                          json={"question_id": "slot-0", "selected": choice})
                self.assertEqual(result.status_code, 200)
            for choice in (False, True):
                with self.subTest(choice=choice):
                    result = self.client.post("/championship/api/answer",
                                              json={"question_id": "slot-0", "selected": choice})
                    self.assertEqual(result.status_code, 400)
            row = module._get_attempt(self.db, 7, "2026-12-06")
            self.assertEqual(json.loads(row["answers_json"]), {"slot-0": 3})

    def test_non_object_answer_documents_return_400_without_mutating_state(self):
        from unittest.mock import patch
        self._seed_answer_attempt(answers={"slot-0": 2})
        with patch.object(module, "local_now", return_value=datetime(2026, 12, 6, 20, 5, tzinfo=VN)):
            for payload in ([{"question_id": "slot-0", "selected": 0}], "text", 1, True):
                with self.subTest(payload=payload):
                    result = self.client.post("/championship/api/answer", json=payload)
                    self.assertEqual(result.status_code, 400)
                    self.assertFalse(result.get_json()["ok"])
            row = module._get_attempt(self.db, 7, "2026-12-06")
            self.assertEqual(json.loads(row["answers_json"]), {"slot-0": 2})

    def test_stored_booleans_cannot_score_as_zero_or_one(self):
        self._seed_answer_attempt(answers={"slot-0": False, "slot-1": True})
        self._seed_answer_attempt(8, answers={"slot-0": 0, "slot-1": 1})
        conn = self.db()
        try:
            for index in (0, 1):
                conn.execute(
                    "INSERT INTO championship_questions(id,topic,difficulty,question,options_json,"
                    "correct_index,explanation,source_url,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (f"slot-{index}", "", "FOUNDATION", "", "[]", index, "", "", "2026-12-06"),
                )
            conn.commit()
        finally:
            conn.close()
        for uid, expected in ((7, 0), (8, 2)):
            row = module._get_attempt(self.db, uid, "2026-12-06")
            _score_attempt(self.db, row, at=datetime(2026, 12, 6, 20, 5, tzinfo=VN))
            result = module._get_attempt(self.db, uid, "2026-12-06")
            self.assertEqual((result["score"], result["correct_count"]), (expected, expected))

    def test_delayed_timeout_cleanup_caps_elapsed_at_deadline(self):
        self._seed_answer_attempt()
        module._close_expired(self.db, datetime(2026, 12, 6, 21, 5, tzinfo=VN))
        module._close_expired(self.db, datetime(2026, 12, 7, 9, 0, tzinfo=VN))
        result = module._get_attempt(self.db, 7, "2026-12-06")
        self.assertEqual((result["status"], result["elapsed_seconds"]), ("TIMED_OUT", 3540))

    def test_late_submit_tie_uses_time_available_until_deadline(self):
        from unittest.mock import patch
        self._seed_answer_attempt(8, start="20:00:45")
        module._close_expired(self.db, datetime(2026, 12, 6, 21, 0, tzinfo=VN))
        self._seed_answer_attempt(7, start="20:01:00")
        with patch.object(module, "local_now", return_value=datetime(2026, 12, 6, 21, 5, tzinfo=VN)):
            result = self.client.post("/championship/api/submit")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()["status"], "TIMED_OUT")
        self.assertEqual(result.get_json()["rank"], 1)
        row = module._get_attempt(self.db, 7, "2026-12-06")
        self.assertEqual(row["elapsed_seconds"], 3540)

    def test_submit_keeps_attempt_week_if_clock_rolls_over_after_scoring(self):
        from unittest.mock import patch
        self._seed_answer_attempt(8, start="20:01:30")
        self._seed_answer_attempt(7)
        # The same account has a distinct row in the next week. It must not be returned.
        self._seed_answer_attempt(7, week="2026-12-13")
        before = datetime(2026, 12, 12, 23, 59, 59, tzinfo=VN)
        after = datetime(2026, 12, 13, 0, 0, tzinfo=VN)
        earlier = module._get_attempt(self.db, 8, "2026-12-06")
        _score_attempt(self.db, earlier, "TIMED_OUT", datetime(2026, 12, 6, 21, 0, tzinfo=VN))
        with patch.object(module, "local_now", return_value=before) as clock:
            def roll_clock(*args, **kwargs):
                _score_attempt(*args, **kwargs)
                clock.return_value = after

            with patch.object(module, "_score_attempt", side_effect=roll_clock):
                result = self.client.post("/championship/api/submit")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()["status"], "TIMED_OUT")
        self.assertEqual(result.get_json()["rank"], 2)
        future = module._get_attempt(self.db, 7, "2026-12-13")
        self.assertEqual(future["status"], "IN_PROGRESS")

    def test_private_weekly_rank_uses_completed_same_week_attempts(self):
        from unittest.mock import patch
        self.user={"id":7,"role":"USER"}
        week="2026-12-06"
        conn=self.db()
        conn.execute(
            "INSERT INTO championship_questions(id,topic,difficulty,question,options_json,correct_index,explanation,source_url,verified,active,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("qa-rank","Fixture","FOUNDATION","Synthetic question",'["A","B","C","D"]',1,
             "Synthetic explanation","https://example.invalid/fixture",1,1,week+"T20:00:00+07:00"),
        )
        def attempt(uid, date, status, score, elapsed, start):
            conn.execute(
                "INSERT INTO championship_attempts(id,user_id,week_key,started_at,deadline_at,question_ids_json,answers_json,status,score,correct_count,elapsed_seconds) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ("qa-rank-"+str(uid),uid,date,date+"T"+start+"+07:00",date+"T21:00:00+07:00",
                 '["qa-rank"]','{"qa-rank":1}',status,score,score,elapsed),
            )
        attempt(7,week,"IN_PROGRESS",0,0,"20:01:00")
        attempt(8,week,"SUBMITTED",2,500,"20:00:00")
        attempt(9,week,"TIMED_OUT",1,100,"20:00:00")
        attempt(10,week,"SUBMITTED",1,240,"20:00:00")
        attempt(11,week,"SUBMITTED",1,240,"20:02:00")
        attempt(12,week,"IN_PROGRESS",9,1,"20:00:00")
        attempt(13,"2026-11-29","SUBMITTED",9,1,"20:00:00")
        conn.commit()
        conn.close()
        with patch.object(module,"local_now",return_value=datetime(2026,12,6,20,5,tzinfo=VN)):
            response=self.client.post("/championship/api/submit",json={"score":999,"rank":1})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.get_json(),{"ok":True,"score":1,"correct_count":1,
                             "rank":4,"status":"SUBMITTED"})
            self.assertEqual(self.client.post("/championship/api/submit").status_code,404)
            self.user=None
            self.assertEqual(self.client.post("/championship/api/submit").status_code,401)
            # Public landing does not disclose participant rows before consent.
            response=self.client.get("/championship/")
            self.assertEqual(response.status_code,200)
            self.assertNotIn(b"qa-rank-8",response.data)

    def test_one_attempt_per_account_per_week_is_enforced_by_database(self):
        conn = self.db()
        values = ("a1", 7, "2026-12-06", "2026-12-06T20:00:00+07:00", "2026-12-06T21:00:00+07:00", "[]", "{}", "IN_PROGRESS")
        conn.execute(
            "INSERT INTO championship_attempts(id,user_id,week_key,started_at,deadline_at,question_ids_json,answers_json,status) VALUES(?,?,?,?,?,?,?,?)",
            values,
        )
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO championship_attempts(id,user_id,week_key,started_at,deadline_at,question_ids_json,answers_json,status) VALUES(?,?,?,?,?,?,?,?)",
                ("a2",) + values[1:],
            )
        conn.close()


if __name__ == "__main__":
    unittest.main()


class JourneyChatContractTests(unittest.TestCase):
    def test_chat_displays_structured_travel_sections(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "templates" / "journey.html").read_text(encoding="utf-8")
        script = (root / "static" / "hdvia-journey-chat.js").read_text(encoding="utf-8")
        self.assertIn("hdvia-journey-chat.js", html)
        self.assertIn("function renderStructuredResult(result)", script)
        self.assertIn("journey-briefing-section", script)
        self.assertIn("journey-risk-list", script)
        self.assertIn("journey-backup-list", script)
        self.assertNotIn("function renderEvidence(result, root)", script)
        self.assertNotIn("Nguồn tham chiếu và căn cứ", script)
        self.assertIn("journey-image-source", script)  # preserve licensed-media attribution

    def test_relevant_sections_are_not_hidden_by_keyword_matching(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "templates" / "journey.html").read_text(encoding="utf-8")
        self.assertNotIn("showBrief", html)
        self.assertNotIn("showPlanB", html)
        self.assertNotIn("showWeather", html)
