"""HDVIA weekly knowledge championship.

The server is authoritative for the Sunday 20:00–21:00 (Asia/Ho_Chi_Minh)
window, attempt uniqueness, answer persistence and scoring. Question content
must be reviewed and explicitly verified by an administrator before release.
"""
from __future__ import annotations

import json
import os
import random
import threading
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

from flask import Blueprint, abort, jsonify, redirect, render_template, request, session, url_for

VN = ZoneInfo("Asia/Ho_Chi_Minh")
WEEKLY_COUNTS = {
    "FOUNDATION": 60,
    "SPECIALIST": 60,
    "SCENARIO": 50,
    "EXPERT": 30,
}
TOTAL_QUESTIONS = 200


def _valid_https_url(value):
    try:
        parsed = urlsplit(str(value or "").strip())
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password
    except Exception:
        return False


def local_now():
    return datetime.now(VN)


def event_open(value=None):
    value = value or local_now()
    return value.weekday() == 6 and (value.hour, value.minute, value.second) >= (20, 0, 0) and (value.hour, value.minute, value.second) < (21, 0, 0)


def sunday_key(value=None):
    value = value or local_now()
    return (value.date() - timedelta(days=(value.weekday() + 1) % 7)).isoformat()


def add_months(value, months):
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    import calendar
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def _iso(value):
    return value.isoformat(timespec="seconds")


def _parse_iso(value):
    return datetime.fromisoformat(value)


def init_schema(db):
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS championship_settings (
      setting_key TEXT PRIMARY KEY,
      setting_value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS championship_questions (
      id TEXT PRIMARY KEY,
      topic TEXT NOT NULL,
      difficulty TEXT NOT NULL,
      question TEXT NOT NULL,
      options_json TEXT NOT NULL,
      correct_index INTEGER NOT NULL,
      explanation TEXT NOT NULL,
      source_url TEXT NOT NULL,
      verified INTEGER NOT NULL DEFAULT 0,
      active INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS championship_attempts (
      id TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL,
      week_key TEXT NOT NULL,
      started_at TEXT NOT NULL,
      deadline_at TEXT NOT NULL,
      question_ids_json TEXT NOT NULL,
      answers_json TEXT NOT NULL DEFAULT '{}',
      status TEXT NOT NULL DEFAULT 'IN_PROGRESS',
      score INTEGER NOT NULL DEFAULT 0,
      correct_count INTEGER NOT NULL DEFAULT 0,
      elapsed_seconds INTEGER NOT NULL DEFAULT 0,
      UNIQUE(user_id, week_key)
    );
    CREATE INDEX IF NOT EXISTS idx_championship_attempt_week
      ON championship_attempts(week_key, status, score);
    CREATE TABLE IF NOT EXISTS championship_question_usage (question_id TEXT PRIMARY KEY, used_week TEXT NOT NULL, used_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS championship_question_candidates (
      id TEXT PRIMARY KEY,
      topic TEXT NOT NULL,
      difficulty TEXT NOT NULL,
      question TEXT NOT NULL,
      options_json TEXT NOT NULL,
      correct_index INTEGER NOT NULL,
      explanation TEXT NOT NULL,
      source_url TEXT NOT NULL,
      source_excerpt TEXT NOT NULL DEFAULT '',
      source_updated_at TEXT NOT NULL DEFAULT '',
      source_ref TEXT NOT NULL DEFAULT '',
      qa_json TEXT NOT NULL DEFAULT '{}',
      batch_id TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'PENDING',
      version INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS championship_question_candidate_versions (
      id TEXT PRIMARY KEY,
      candidate_id TEXT NOT NULL,
      version INTEGER NOT NULL,
      snapshot_json TEXT NOT NULL,
      editor_id INTEGER NOT NULL,
      reason TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      UNIQUE(candidate_id, version)
    );
    CREATE INDEX IF NOT EXISTS idx_championship_candidates_status
      ON championship_question_candidates(status, created_at);
    CREATE TABLE IF NOT EXISTS championship_question_review_audit (
      id TEXT PRIMARY KEY,
      candidate_id TEXT NOT NULL,
      reviewer_id INTEGER NOT NULL,
      decision TEXT NOT NULL,
      reason TEXT NOT NULL DEFAULT '',
      official_question_id TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_championship_question_review_candidate
      ON championship_question_review_audit(candidate_id, created_at);
    CREATE INDEX IF NOT EXISTS idx_championship_questions_pool
      ON championship_questions(active, verified, difficulty);
    """)
    # Safe additive migration for databases created before candidate versioning.
    candidate_columns = {
        row["name"] for row in c.execute("PRAGMA table_info(championship_question_candidates)").fetchall()
    }
    if "version" not in candidate_columns:
        c.execute(
            "ALTER TABLE championship_question_candidates ADD COLUMN version INTEGER NOT NULL DEFAULT 1"
        )
    configured = os.environ.get("HDVIA_CHAMPIONSHIP_LAUNCH_AT", "").strip()
    if configured:
        launch_at = configured
    else:
        launch_at = _iso(local_now())
    c.execute(
        "INSERT OR IGNORE INTO championship_settings(setting_key,setting_value) VALUES(?,?)",
        ("launch_at", launch_at),
    )
    c.commit()
    c.close()


def _launch_at(db):
    c = db()
    row = c.execute(
        "SELECT setting_value FROM championship_settings WHERE setting_key=?",
        ("launch_at",),
    ).fetchone()
    c.close()
    if not row:
        return local_now()
    value = _parse_iso(row["setting_value"])
    return value.replace(tzinfo=VN) if value.tzinfo is None else value.astimezone(VN)


def _verified_guide(db, user):
    if user["role"] in ("ADMIN", "SUPER_ADMIN"):
        return True
    c = db()
    row = c.execute(
        "SELECT verification_status,account_type FROM user_identity_profiles WHERE user_id=?",
        (user["id"],),
    ).fetchone()
    c.close()
    return bool(
        row
        and row["verification_status"] == "VERIFIED"
        and row["account_type"] == "GUIDE"
    )


def _phase(db, value=None):
    return "OPEN" if (value or local_now()) < add_months(_launch_at(db), 6) else "PRO_GUIDE"


def _available_questions(db, difficulty, week=None):
    """Return the full verified active pool for a difficulty.

    Question reuse is per attempt, not global per competition week. Each attempt
    samples unique IDs from this pool; globally reserving a question after one
    participant starts would exhaust an exact 200-question bank for everyone
    else in the same week.
    """
    c = db()
    rows = c.execute(
        "SELECT id FROM championship_questions "
        "WHERE active=1 AND verified=1 AND difficulty=?",
        (difficulty,),
    ).fetchall()
    c.close()
    return rows


def _safe_question(row):
    return {
        "id": row["id"],
        "topic": row["topic"],
        "difficulty": row["difficulty"],
        "question": row["question"],
        "options": json.loads(row["options_json"]),
    }


def _lock_attempt(conn, where, args):
    # Serialize answer merges and scoring from the same current row.
    query = "SELECT * FROM championship_attempts WHERE " + where
    if getattr(conn, "backend", "sqlite") == "postgres":
        query += " FOR UPDATE"
    else:
        conn.execute("BEGIN IMMEDIATE")
    return conn.execute(query, args).fetchone()


def _score_attempt(db, attempt, status="SUBMITTED", at=None):
    at = at or local_now()
    c = db()
    try:
        current = _lock_attempt(c, "id=?", (attempt["id"],))
        if not current or current["status"] != "IN_PROGRESS":
            return
        ids = json.loads(current["question_ids_json"])
        if not ids:
            return
        answers = json.loads(current["answers_json"] or "{}")
        placeholders = ",".join("?" for _ in ids)
        rows = c.execute(
            f"SELECT id,correct_index FROM championship_questions WHERE id IN ({placeholders})",
            tuple(ids),
        ).fetchall()
        correct = {r["id"]: int(r["correct_index"]) for r in rows}
        count = sum(
            1 for qid in ids
            if qid in correct and str(answers.get(qid, "")) == str(correct[qid])
        )
        started = _parse_iso(current["started_at"])
        elapsed = max(0, int((at - started).total_seconds()))
        c.execute(
            "UPDATE championship_attempts SET status=?,score=?,correct_count=?,elapsed_seconds=? WHERE id=? AND status='IN_PROGRESS'",
            (status, count, count, elapsed, current["id"]),
        )
        c.commit()
    finally:
        c.close()


def _close_expired(db, value=None):
    value = value or local_now()
    c = db()
    rows = c.execute(
        "SELECT * FROM championship_attempts WHERE status='IN_PROGRESS' AND deadline_at<=?",
        (_iso(value),),
    ).fetchall()
    c.close()
    for row in rows:
        _score_attempt(db, row, "TIMED_OUT", value)


def _get_attempt(db, user_id, week_key):
    c = db()
    row = c.execute(
        "SELECT * FROM championship_attempts WHERE user_id=? AND week_key=?",
        (user_id, week_key),
    ).fetchone()
    c.close()
    return row


def _active_attempt(db, user_id):
    c = db()
    row = c.execute(
        "SELECT id,deadline_at FROM championship_attempts WHERE user_id=? AND status='IN_PROGRESS' ORDER BY started_at DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    c.close()
    return row


def register_championship(app, db, current_user, csrf_token, require_csrf, *, schema_identity=None):
    """Attach routes, the timed navigation entry and the server-side exam lock."""
    bp = Blueprint("championship", __name__)
    schema_state = {"ready": False, "identity": None}
    schema_lock = threading.Lock()

    def ensure_championship_schema():
        # A Flask app can outlive a replaced database (including isolated
        # integration fixtures). Readiness belongs to a storage identity,
        # not the lifetime of the app. Never bypass the exam lock on error.
        identity = schema_identity() if schema_identity else None
        if not schema_state["ready"] or schema_state["identity"] != identity:
            with schema_lock:
                identity = schema_identity() if schema_identity else None
                if not schema_state["ready"] or schema_state["identity"] != identity:
                    init_schema(db)
                    schema_state.update(ready=True, identity=identity)

    @bp.before_request
    def _championship_schema():
        # Do not run championship DDL on unrelated pages or static files.
        ensure_championship_schema()

    @app.before_request
    def _lock_hdvia_during_exam():
        # Outside the competition window there is no attempt lock to enforce.
        if not event_open():
            return None
        path = request.path
        if (request.blueprint == bp.name or path.startswith("/api/championship")
                or path.startswith("/static/") or path in {"/logout", "/dang-xuat"}):
            return None
        user = current_user()
        if not user:
            return None
        ensure_championship_schema()
        active = _active_attempt(db, user["id"])
        if not active:
            return None
        if path.startswith("/api/"):
            return jsonify({
                "ok": False,
                "error": "Bạn đang trong phòng thi HDVIA Championship. Các công cụ khác tạm khóa đến 21:00.",
                "code": "CHAMPIONSHIP_LOCK",
            }), 423
        return redirect(url_for("championship.exam"))

    @app.context_processor
    def _championship_context():
        return {"championship_visible": event_open()}

    @bp.get("/championship/")
    @bp.get("/kho-nghe/thi-kien-thuc")
    def landing():
        # Public information must remain available outside the timed exam window.
        # Only exam actions and personal attempts require authentication.
        user = current_user()
        attempt = None
        eligible = False
        if user:
            _close_expired(db)
            attempt = _get_attempt(db, user["id"], sunday_key())
            phase = _phase(db)
            eligible = phase == "OPEN" or _verified_guide(db, user)
        else:
            phase = _phase(db)
        # Do not expose participant names until an explicit public-display consent
        # field and an audited opt-in flow exist.
        leaders = []
        return render_template(
            "championship.html",
            mode="exam" if attempt and attempt["status"] == "IN_PROGRESS" and event_open() else "landing",
            attempt=attempt,
            eligible=eligible,
            authenticated=bool(user),
            phase=phase,
            leaders=leaders,
            csrf=csrf_token(),
            now=_iso(local_now()),
        )

    @bp.get("/championship/exam")
    @bp.get("/kho-nghe/phong-thi")
    def exam():
        if not event_open():
            abort(404)
        user = current_user()
        if not user:
            return redirect(url_for("login", next=url_for("championship.exam")))
        attempt = _get_attempt(db, user["id"], sunday_key())
        if not attempt or attempt["status"] != "IN_PROGRESS":
            return redirect(url_for("championship.landing"))
        return render_template("championship.html", mode="exam", csrf=csrf_token())

    @bp.post("/championship/api/attempt")
    def start_attempt():
        if not event_open():
            return jsonify({"ok": False, "error": "Phòng thi chỉ mở từ 20:00 đến 21:00 Chủ nhật."}), 403
        user = current_user()
        if not user:
            return jsonify({"ok": False, "error": "Vui lòng đăng nhập để tham gia."}), 401
        if not require_csrf():
            return jsonify({"ok": False, "error": "Yêu cầu bảo mật không hợp lệ."}), 400
        phase = _phase(db)
        if phase == "PRO_GUIDE" and not _verified_guide(db, user):
            return jsonify({"ok": False, "error": "Từ giai đoạn chuyên nghiệp, cần xác minh hồ sơ HDV để dự thi chính thức."}), 403
        week = sunday_key()
        existing = _get_attempt(db, user["id"], week)
        if existing:
            if existing["status"] == "IN_PROGRESS" and _parse_iso(existing["deadline_at"]) > local_now():
                return jsonify({"ok": True, "attempt_id": existing["id"], "resumed": True, "deadline_at": existing["deadline_at"]})
            return jsonify({"ok": False, "error": "Tài khoản đã sử dụng lượt thi tuần này."}), 409

        chosen = []
        for difficulty, needed in WEEKLY_COUNTS.items():
            rows = _available_questions(db, difficulty, week)
            if len(rows) < needed:
                return jsonify({
                    "ok": False,
                    "error": "Ngân hàng câu hỏi đã xác minh chưa đủ 200 câu theo cơ cấu độ khó cho tuần này. Chưa thể mở lượt thi chính thức.",
                    "required": WEEKLY_COUNTS,
                }), 409
            chosen.extend(r["id"] for r in random.SystemRandom().sample(rows, needed))
        c = db()
        random.SystemRandom().shuffle(chosen)
        started = local_now()
        deadline = started.replace(hour=21, minute=0, second=0, microsecond=0)
        attempt_id = uuid.uuid4().hex
        c.execute(
            "INSERT INTO championship_attempts(id,user_id,week_key,started_at,deadline_at,question_ids_json,answers_json,status) VALUES(?,?,?,?,?,?,?,?)",
            (attempt_id, user["id"], week, _iso(started), _iso(deadline), json.dumps(chosen), "{}", "IN_PROGRESS"),
        )
        persisted_in_tx = c.execute(
            "SELECT id,status,deadline_at FROM championship_attempts WHERE user_id=? AND week_key=?",
            (user["id"], week),
        ).fetchone()
        if not persisted_in_tx or persisted_in_tx["id"] != attempt_id:
            c.rollback()
            c.close()
            if persisted_in_tx and persisted_in_tx["status"] == "IN_PROGRESS" and _parse_iso(persisted_in_tx["deadline_at"]) > local_now():
                return jsonify({"ok": True, "attempt_id": persisted_in_tx["id"], "resumed": True, "deadline_at": persisted_in_tx["deadline_at"]})
            return jsonify({"ok": False, "error": "Tài khoản đã sử dụng lượt thi tuần này."}), 409
        # Do not reserve question IDs globally: each participant receives a
        # randomized, duplicate-free draw from the verified pool.
        c.commit()
        c.close()
        # The shared DB adapter applies ON CONFLICT DO NOTHING to inserts.
        # Re-read the unique (user, week) row so concurrent starts never return
        # a phantom attempt ID that was not persisted.
        persisted = _get_attempt(db, user["id"], week)
        if not persisted:
            return jsonify({"ok": False, "error": "Không thể lưu lượt thi. Vui lòng thử lại."}), 503
        if persisted["id"] != attempt_id:
            if persisted["status"] == "IN_PROGRESS" and _parse_iso(persisted["deadline_at"]) > local_now():
                return jsonify({"ok": True, "attempt_id": persisted["id"], "resumed": True, "deadline_at": persisted["deadline_at"]})
            return jsonify({"ok": False, "error": "Tài khoản đã sử dụng lượt thi tuần này."}), 409
        return jsonify({"ok": True, "attempt_id": attempt_id, "resumed": False, "deadline_at": _iso(deadline)})

    @bp.get("/championship/api/attempt")
    def get_attempt():
        if not event_open():
            return jsonify({"ok": False, "error": "Cuộc thi đã kết thúc hoặc chưa mở."}), 403
        user = current_user()
        if not user:
            return jsonify({"ok": False, "error": "Cần đăng nhập."}), 401
        _close_expired(db)
        attempt = _get_attempt(db, user["id"], sunday_key())
        if not attempt or attempt["status"] != "IN_PROGRESS":
            return jsonify({"ok": False, "error": "Không có bài thi đang diễn ra."}), 404
        ids = json.loads(attempt["question_ids_json"])
        placeholders = ",".join("?" for _ in ids)
        c = db()
        rows = c.execute(
            f"SELECT id,topic,difficulty,question,options_json FROM championship_questions WHERE id IN ({placeholders})",
            tuple(ids),
        ).fetchall()
        c.close()
        by_id = {r["id"]: _safe_question(r) for r in rows}
        questions = [by_id[qid] for qid in ids if qid in by_id]
        return jsonify({
            "ok": True,
            "attempt_id": attempt["id"],
            "deadline_at": attempt["deadline_at"],
            "answers": json.loads(attempt["answers_json"] or "{}"),
            "questions": questions,
        })

    @bp.post("/championship/api/answer")
    def save_answer():
        if not event_open():
            return jsonify({"ok": False, "error": "Đã hết giờ thi."}), 403
        user = current_user()
        if not user:
            return jsonify({"ok": False, "error": "Cần đăng nhập."}), 401
        if not require_csrf():
            return jsonify({"ok": False, "error": "Yêu cầu bảo mật không hợp lệ."}), 400
        payload = request.get_json(silent=True) or {}
        qid = str(payload.get("question_id", ""))
        selected = payload.get("selected")
        if not qid or not isinstance(selected, int) or selected not in range(4):
            return jsonify({"ok": False, "error": "Đáp án không hợp lệ."}), 400
        c = db()
        try:
            attempt = _lock_attempt(c, "user_id=? AND week_key=?", (user["id"], sunday_key()))
            if not attempt or attempt["status"] != "IN_PROGRESS" or _parse_iso(attempt["deadline_at"]) <= local_now():
                return jsonify({"ok": False, "error": "Phiên thi đã kết thúc."}), 403
            if qid not in json.loads(attempt["question_ids_json"]):
                return jsonify({"ok": False, "error": "Câu hỏi không thuộc đề thi này."}), 400
            answers = json.loads(attempt["answers_json"] or "{}")
            answers[qid] = selected
            c.execute("UPDATE championship_attempts SET answers_json=? WHERE id=? AND status='IN_PROGRESS'",
                      (json.dumps(answers), attempt["id"]))
            c.commit()
        finally:
            c.close()
        return jsonify({"ok": True, "saved": True})

    @bp.post("/championship/api/submit")
    def submit_attempt():
        user = current_user()
        if not user:
            return jsonify({"ok": False, "error": "Cần đăng nhập."}), 401
        if not require_csrf():
            return jsonify({"ok": False, "error": "Yêu cầu bảo mật không hợp lệ."}), 400
        attempt = _get_attempt(db, user["id"], sunday_key())
        if not attempt or attempt["status"] != "IN_PROGRESS":
            return jsonify({"ok": False, "error": "Không có bài thi đang mở."}), 404
        now_value = local_now()
        if now_value >= _parse_iso(attempt["deadline_at"]):
            _score_attempt(db, attempt, "TIMED_OUT", now_value)
        elif event_open():
            _score_attempt(db, attempt, "SUBMITTED", now_value)
        else:
            return jsonify({"ok": False, "error": "Đã hết giờ thi."}), 403
        result = _get_attempt(db, user["id"], sunday_key())
        c = db()
        ahead = c.execute(
            "SELECT COUNT(*) AS n FROM championship_attempts WHERE week_key=? AND status IN ('SUBMITTED','TIMED_OUT') AND (score>? OR (score=? AND elapsed_seconds<?) OR (score=? AND elapsed_seconds=? AND started_at<?))",
            (sunday_key(), result["score"], result["score"], result["elapsed_seconds"], result["score"], result["elapsed_seconds"], result["started_at"]),
        ).fetchone()["n"]
        c.close()
        return jsonify({"ok": True, "score": result["score"], "correct_count": result["correct_count"], "rank": int(ahead) + 1, "status": result["status"]})

    @bp.get("/championship/api/status")
    def status():
        return jsonify({
            "ok": True,
            "visible": event_open(),
            "server_time": _iso(local_now()),
            "window": "Chủ nhật 20:00–21:00, giờ Việt Nam",
        })

    @bp.get("/championship/admin/questions")
    @bp.get("/quan-tri/kiem-duyet-kho-nghe/cau-hoi")
    def admin_questions():
        user = current_user()
        if not user or user["role"] not in ("ADMIN", "SUPER_ADMIN"):
            abort(403)
        c = db()
        counts = {
            d: c.execute(
                "SELECT COUNT(*) AS n FROM championship_questions WHERE active=1 AND verified=1 AND difficulty=?",
                (d,),
            ).fetchone()["n"]
            for d in WEEKLY_COUNTS
        }
        candidate_rows = c.execute(
            "SELECT * FROM championship_question_candidates WHERE status IN ('PENDING','NEEDS_REVISION') ORDER BY created_at ASC LIMIT 100"
        ).fetchall()
        c.close()
        candidates = []
        for row in candidate_rows:
            item = dict(row)
            item["options"] = json.loads(item["options_json"])
            item["qa"] = json.loads(item["qa_json"] or "{}")
            candidates.append(item)
        return render_template(
            "championship.html", mode="admin", counts=counts,
            candidates=candidates, csrf=csrf_token(),
        )

    @bp.post("/championship/admin/questions/import")
    @bp.post("/quan-tri/kiem-duyet-kho-nghe/cau-hoi/nhap")
    def import_questions():
        user = current_user()
        if not user or user["role"] not in ("ADMIN", "SUPER_ADMIN"):
            abort(403)
        if not require_csrf():
            abort(400)
        raw = request.form.get("questions_json", "")
        try:
            items = json.loads(raw)
        except Exception:
            return "Dữ liệu JSON không hợp lệ.", 400
        if not isinstance(items, list) or len(items) > 2000:
            return "Cần cung cấp danh sách tối đa 2.000 câu hỏi.", 400
        batch_id = uuid.uuid4().hex
        c = db()
        inserted = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            topic = str(item.get("topic", "")).strip()[:100]
            difficulty = str(item.get("difficulty", "")).upper()
            question = str(item.get("question", "")).strip()[:1500]
            options = item.get("options")
            correct = item.get("correct_index")
            explanation = str(item.get("explanation", "")).strip()[:3000]
            source = str(item.get("source_url", "")).strip()
            excerpt = str(item.get("source_excerpt", "")).strip()[:5000]
            source_updated_at = str(item.get("source_updated_at", "")).strip()[:100]
            source_ref = str(item.get("source_ref", "")).strip()[:300]
            if (
                not topic or difficulty not in WEEKLY_COUNTS or not question
                or not isinstance(options, list) or len(options) != 4
                or not all(isinstance(x, str) and x.strip() for x in options)
                or not isinstance(correct, int) or correct not in range(4)
                or not explanation or not _valid_https_url(source)
            ):
                continue
            duplicate = c.execute(
                "SELECT id FROM championship_questions WHERE lower(trim(question))=lower(trim(?)) "
                "UNION ALL SELECT id FROM championship_question_candidates WHERE lower(trim(question))=lower(trim(?)) LIMIT 1",
                (question, question),
            ).fetchone()
            if duplicate:
                continue
            candidate_id = uuid.uuid4().hex
            c.execute(
                "INSERT INTO championship_question_candidates "
                "(id,topic,difficulty,question,options_json,correct_index,explanation,source_url,source_excerpt,source_updated_at,source_ref,qa_json,batch_id,status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (candidate_id, topic, difficulty, question,
                 json.dumps(options, ensure_ascii=False), correct, explanation,
                 source, excerpt, source_updated_at, source_ref,
                 json.dumps({
                     "schema_version": 1,
                     "status": "PENDING_RECHECK",
                     "scope": "STRUCTURAL_ONLY",
                     "blocking": True,
                     "critical_warnings": ["Câu hỏi mới nhập phải chạy kiểm tra cấu trúc trên máy chủ."],
                 }, ensure_ascii=False), batch_id, "PENDING",
                 _iso(local_now()), _iso(local_now())),
            )
            inserted += 1
        c.commit()
        c.close()
        return redirect(url_for("championship.admin_questions"))

    @bp.post("/championship/admin/questions/candidates/<candidate_id>/edit")
    @bp.post("/quan-tri/kiem-duyet-kho-nghe/cau-hoi/ung-vien/<candidate_id>/sua")
    def edit_question_candidate(candidate_id):
        user = current_user()
        if not user or user["role"] not in ("ADMIN", "SUPER_ADMIN"):
            abort(403)
        if not require_csrf():
            abort(400)
        reason = str(request.form.get("reason", "")).strip()[:1000]
        if not reason:
            return "Cần ghi lý do chỉnh sửa.", 400
        topic = str(request.form.get("topic", "")).strip()[:100]
        difficulty = str(request.form.get("difficulty", "")).upper()
        question = str(request.form.get("question", "")).strip()[:1500]
        options = [str(request.form.get(f"option_{i}", "")).strip()[:1000] for i in range(4)]
        correct = request.form.get("correct_index", type=int)
        explanation = str(request.form.get("explanation", "")).strip()[:3000]
        source = str(request.form.get("source_url", "")).strip()
        excerpt = str(request.form.get("source_excerpt", "")).strip()[:5000]
        source_updated_at = str(request.form.get("source_updated_at", "")).strip()[:100]
        source_ref = str(request.form.get("source_ref", "")).strip()[:300]
        if (
            not topic or difficulty not in WEEKLY_COUNTS or not question
            or not all(options) or correct not in range(4)
            or not explanation or not _valid_https_url(source)
        ):
            return "Nội dung chỉnh sửa chưa hợp lệ.", 400
        c = db()
        candidate = c.execute(
            "SELECT * FROM championship_question_candidates WHERE id=?",
            (candidate_id,),
        ).fetchone()
        if not candidate or candidate["status"] not in ("PENDING", "NEEDS_REVISION"):
            c.close()
            abort(404)
        old_version = int(candidate["version"] or 1)
        snapshot = {key: candidate[key] for key in (
            "topic", "difficulty", "question", "options_json", "correct_index",
            "explanation", "source_url", "source_excerpt", "source_updated_at",
            "source_ref", "qa_json", "status", "version",
        )}
        c.execute(
            "INSERT INTO championship_question_candidate_versions "
            "(id,candidate_id,version,snapshot_json,editor_id,reason,created_at) VALUES(?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, candidate_id, old_version,
             json.dumps(snapshot, ensure_ascii=False), user["id"], reason, _iso(local_now())),
        )
        new_version = old_version + 1
        c.execute(
            "UPDATE championship_question_candidates SET topic=?,difficulty=?,question=?,options_json=?,correct_index=?,explanation=?,source_url=?,source_excerpt=?,source_updated_at=?,source_ref=?,qa_json=?,status='PENDING',version=?,updated_at=? WHERE id=?",
            (topic, difficulty, question, json.dumps(options, ensure_ascii=False),
             correct, explanation, source, excerpt, source_updated_at,
             source_ref,
             json.dumps({
                 "status": "PENDING_RECHECK",
                 "blocking": True,
                 "critical_warnings": ["Nội dung đã thay đổi; cần kiểm tra chất lượng lại trước khi duyệt."],
             }, ensure_ascii=False),
             new_version, _iso(local_now()), candidate_id),
        )
        c.execute(
            "INSERT INTO championship_question_review_audit "
            "(id,candidate_id,reviewer_id,decision,reason,official_question_id,created_at) VALUES(?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, candidate_id, user["id"], "EDIT", reason, "", _iso(local_now())),
        )
        c.commit()
        c.close()
        return redirect(url_for("championship.admin_questions"))

    @bp.post("/championship/admin/questions/candidates/<candidate_id>/qa")
    @bp.post("/quan-tri/kiem-duyet-kho-nghe/cau-hoi/ung-vien/<candidate_id>/kiem-tra")
    def rerun_question_candidate_qa(candidate_id):
        user = current_user()
        if not user or user["role"] not in ("ADMIN", "SUPER_ADMIN"):
            abort(403)
        if not require_csrf():
            abort(400)
        c = db()
        candidate = c.execute(
            "SELECT * FROM championship_question_candidates WHERE id=?",
            (candidate_id,),
        ).fetchone()
        if not candidate or candidate["status"] not in ("PENDING", "NEEDS_REVISION"):
            c.close()
            abort(404)
        try:
            options = json.loads(candidate["options_json"] or "[]")
        except Exception:
            options = []
        warnings = []
        if not candidate["topic"].strip():
            warnings.append("Thiếu chủ đề.")
        if candidate["difficulty"] not in WEEKLY_COUNTS:
            warnings.append("Nhóm câu hỏi không hợp lệ.")
        if not candidate["question"].strip():
            warnings.append("Thiếu nội dung câu hỏi.")
        if not isinstance(options, list) or len(options) != 4 or not all(
            isinstance(option, str) and option.strip() for option in options
        ):
            warnings.append("Cần đủ bốn lựa chọn hợp lệ.")
        elif len({option.strip().casefold() for option in options}) != 4:
            warnings.append("Các lựa chọn không được trùng nhau.")
        try:
            correct_index = int(candidate["correct_index"])
        except (TypeError, ValueError):
            correct_index = -1
        if correct_index not in range(4):
            warnings.append("Đáp án đúng không hợp lệ.")
        if not candidate["explanation"].strip():
            warnings.append("Thiếu giải thích đáp án.")
        source_url = str(candidate["source_url"] or "").strip()
        if not source_url.startswith("https://"):
            warnings.append("Nguồn tham khảo phải dùng HTTPS.")
        if not str(candidate["source_excerpt"] or "").strip() and not str(candidate["source_ref"] or "").strip():
            warnings.append("Thiếu trích đoạn căn cứ và mã tri thức nguồn.")
        qa = {
            "schema_version": 1,
            "status": "FAIL" if warnings else "PASS",
            "scope": "STRUCTURAL_ONLY",
            "blocking": bool(warnings),
            "critical_warnings": warnings,
            "candidate_version": int(candidate["version"] or 1),
            "checked_at": _iso(local_now()),
            "checked_by": int(user["id"]),
            "disclaimer": "Kiểm tra cấu trúc và khả năng truy xuất nguồn; không xác minh sự thật nội dung. Người duyệt phải tự đối chiếu nguồn.",
        }
        now_text = _iso(local_now())
        c.execute(
            "UPDATE championship_question_candidates SET qa_json=?,updated_at=? WHERE id=?",
            (json.dumps(qa, ensure_ascii=False), now_text, candidate_id),
        )
        c.execute(
            "INSERT INTO championship_question_review_audit "
            "(id,candidate_id,reviewer_id,decision,reason,official_question_id,created_at) VALUES(?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, candidate_id, user["id"], "QA_RECHECK",
             "Kiểm tra cấu trúc; không thay thế xác minh nội dung nguồn.", "", now_text),
        )
        c.commit()
        c.close()
        return redirect(url_for("championship.admin_questions"))

    @bp.post("/championship/admin/questions/candidates/<candidate_id>/review")
    @bp.post("/quan-tri/kiem-duyet-kho-nghe/cau-hoi/ung-vien/<candidate_id>/duyet")
    def review_question_candidate(candidate_id):
        user = current_user()
        if not user or user["role"] not in ("ADMIN", "SUPER_ADMIN"):
            abort(403)
        if not require_csrf():
            abort(400)
        decision = str(request.form.get("decision", "")).upper()
        reason = str(request.form.get("reason", "")).strip()[:1000]
        if decision not in ("APPROVE", "NEEDS_REVISION", "REJECT"):
            return "Quyết định duyệt không hợp lệ.", 400
        if decision in ("NEEDS_REVISION", "REJECT") and not reason:
            return "Cần ghi lý do khi yêu cầu chỉnh sửa hoặc loại bỏ.", 400
        c = db()
        candidate = c.execute(
            "SELECT * FROM championship_question_candidates WHERE id=?",
            (candidate_id,),
        ).fetchone()
        if not candidate or candidate["status"] not in ("PENDING", "NEEDS_REVISION"):
            c.close()
            abort(404)
        official_id = ""
        if decision == "APPROVE":
            try:
                qa = json.loads(candidate["qa_json"] or "{}")
            except Exception:
                qa = {"blocking": True}
            critical = qa.get("critical_warnings") if isinstance(qa, dict) else None
            if (
                not isinstance(qa, dict)
                or qa.get("schema_version") != 1
                or qa.get("scope") != "STRUCTURAL_ONLY"
                or qa.get("status") != "PASS"
                or qa.get("blocking") is not False
                or qa.get("candidate_version") != int(candidate["version"] or 1)
                or qa.get("checked_by") is None
                or qa.get("checked_at") is None
                or qa.get("scope") != "STRUCTURAL_ONLY"
                or (not isinstance(critical, list)) or critical
            ):
                c.close()
                return "Câu hỏi còn cảnh báo nghiêm trọng hoặc dữ liệu kiểm tra không hợp lệ; chưa thể duyệt.", 409
            duplicate = c.execute(
                "SELECT id FROM championship_questions WHERE lower(trim(question))=lower(trim(?)) LIMIT 1",
                (candidate["question"],),
            ).fetchone()
            if duplicate:
                c.close()
                return "Câu hỏi đã tồn tại trong ngân hàng chính thức.", 409
            official_id = uuid.uuid4().hex
            c.execute(
                "INSERT INTO championship_questions "
                "(id,topic,difficulty,question,options_json,correct_index,explanation,source_url,verified,active,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (official_id, candidate["topic"], candidate["difficulty"],
                 candidate["question"], candidate["options_json"],
                 candidate["correct_index"], candidate["explanation"],
                 candidate["source_url"], 1, 1, _iso(local_now())),
            )
            new_status = "APPROVED"
        elif decision == "NEEDS_REVISION":
            new_status = "NEEDS_REVISION"
        else:
            new_status = "REJECTED"
        now_text = _iso(local_now())
        c.execute(
            "UPDATE championship_question_candidates SET status=?,updated_at=? WHERE id=?",
            (new_status, now_text, candidate_id),
        )
        c.execute(
            "INSERT INTO championship_question_review_audit "
            "(id,candidate_id,reviewer_id,decision,reason,official_question_id,created_at) VALUES(?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, candidate_id, user["id"], decision, reason, official_id, now_text),
        )
        c.commit()
        c.close()
        return redirect(url_for("championship.admin_questions"))

    app.register_blueprint(bp)
