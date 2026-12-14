"""Private system report persistence for the isolated acceptance path.

A fresh connection is required. The account row serializes PostgreSQL
writers; BEGIN IMMEDIATE serializes SQLite writers. No locations, free
text, public notification, automatic repair or raw request logging.
"""
from datetime import datetime, timedelta, timezone
from quick_incident_policy import build_report, admit_report, SYSTEM_KINDS

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS private_system_reports("
    "user_id BIGINT NOT NULL, request_id TEXT NOT NULL, kind TEXT NOT NULL, "
    "component TEXT NOT NULL, received_at TEXT NOT NULL, "
    "PRIMARY KEY(user_id, request_id), FOREIGN KEY(user_id) REFERENCES users(id))"
)

def create_schema(connection):
    connection.execute(SCHEMA)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_private_system_reports_actor_time "
                       "ON private_system_reports(user_id, received_at)")

def submit(connection, payload, *, actor_id, session_version, now=None):
    """Fixed outcomes; acknowledge only after commit. Caller closes connection."""
    clock = now if now is not None else datetime.now(timezone.utc)
    if not isinstance(payload, dict) or not isinstance(payload.get("kind"), str) or payload["kind"] not in SYSTEM_KINDS:
        raise ValueError("invalid private system report")
    report = build_report(payload, actor_id=actor_id, now=clock)
    if type(session_version) is not int or session_version < 1:
        raise ValueError("invalid session")
    def finish(state):
        connection.commit()
        return state
    try:
        postgres = getattr(connection, "backend", "sqlite") == "postgres"
        if not postgres:
            connection.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if postgres else ""
        account = connection.execute("SELECT status,session_version FROM users WHERE id=?" + lock,
                                     (actor_id,)).fetchone()
        if not account or account["status"] != "ACTIVE" or account["session_version"] != session_version:
            return finish("UNAUTHORIZED")
        # Obtain the server clock after the lock. Explicit clock is for QA only.
        clock = now if now is not None else datetime.now(timezone.utc)
        report = build_report(payload, actor_id=actor_id, now=clock)
        previous = connection.execute(
            "SELECT kind,component FROM private_system_reports WHERE user_id=? AND request_id=?",
            (actor_id, report["request_id"])).fetchone()
        if previous:
            same = previous["kind"] == report["kind"] and previous["component"] == report["component"]
            return finish("DUPLICATE" if same else "CONFLICT")
        cutoff = (clock.astimezone(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
        recent = connection.execute(
            "SELECT received_at FROM private_system_reports WHERE user_id=? AND received_at>=? ORDER BY received_at DESC LIMIT 12",
            (actor_id, cutoff)).fetchall()
        history = [datetime.fromisoformat(row["received_at"]) for row in recent]
        if any(t > clock for t in history) or not admit_report(history, now=clock):
            return finish("RATE_LIMIT")
        result = connection.execute(
            "INSERT INTO private_system_reports(user_id,request_id,kind,component,received_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user_id,request_id) DO NOTHING",
            (actor_id, report["request_id"], report["kind"], report["component"], report["received_at"]))
        if result.rowcount != 1:
            raise RuntimeError("report write not confirmed")
        return finish("STORED")
    except Exception:
        connection.rollback()
        raise
