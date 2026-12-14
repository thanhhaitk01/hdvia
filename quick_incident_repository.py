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


# This is a proposed retention limit for the disabled release candidate.
# Keep personal reports out of the review display. No report is deemed fixed
# merely because the administrator has acknowledged its category.
RETENTION_DAYS = 30

def create_review_schema(connection):
    connection.execute("CREATE TABLE IF NOT EXISTS private_report_reviews("
                       "kind TEXT NOT NULL, component TEXT NOT NULL, reviewed_through TEXT NOT NULL, "
                       "PRIMARY KEY(kind,component))")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_private_system_reports_time "
                       "ON private_system_reports(received_at)")

def _review_time(now):
    from quick_incident_policy import _clock, _stamp
    return _stamp(_clock(now))

def _cutoff(now):
    return _review_time(now - timedelta(days=RETENTION_DAYS))

def review_summary(connection, *, now):
    """Aggregate only; never return user_id, request_id or report-level rows."""
    from quick_incident_policy import SYSTEM_COMPONENTS
    stamp = _review_time(now)
    rows = connection.execute(
        "SELECT r.kind,r.component,COUNT(*) AS total,"
        "SUM(CASE WHEN v.reviewed_through IS NULL OR r.received_at>v.reviewed_through THEN 1 ELSE 0 END) AS pending "
        "FROM private_system_reports r LEFT JOIN private_report_reviews v "
        "ON r.kind=v.kind AND r.component=v.component "
        "WHERE r.received_at>=? AND r.received_at<=? GROUP BY r.kind,r.component ORDER BY r.kind,r.component",
        (_cutoff(now),stamp)).fetchall()
    return [{"kind":row["kind"],"component":row["component"],"total":int(row["total"]),
             "pending":int(row["pending"])} for row in rows
            if row["kind"] in SYSTEM_KINDS and row["component"] in SYSTEM_COMPONENTS]

def acknowledge_group(connection, *, kind, component, through, now):
    from quick_incident_policy import SYSTEM_COMPONENTS
    if not isinstance(kind,str) or kind not in SYSTEM_KINDS or not isinstance(component,str) or component not in SYSTEM_COMPONENTS:
        raise ValueError("invalid category")
    if not isinstance(through,str) or len(through)>40:
        raise ValueError("invalid snapshot")
    try:
        canonical = _review_time(datetime.fromisoformat(through))
    except (ValueError, TypeError):
        raise ValueError("invalid snapshot") from None
    if canonical != through or not _cutoff(now)<=canonical<=_review_time(now):
        raise ValueError("invalid snapshot")
    connection.execute(
        "INSERT INTO private_report_reviews(kind,component,reviewed_through) VALUES(?,?,?) "
        "ON CONFLICT(kind,component) DO UPDATE SET reviewed_through=excluded.reviewed_through "
        "WHERE private_report_reviews.reviewed_through<excluded.reviewed_through",
        (kind,component,canonical))
    connection.commit()

def purge_expired(connection, *, now):
    """Explicit authorized maintenance, never an automatic public request."""
    result = connection.execute("DELETE FROM private_system_reports WHERE received_at<?",(_cutoff(now),))
    connection.commit()
    return result.rowcount
