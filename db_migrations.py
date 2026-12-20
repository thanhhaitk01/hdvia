"""Small, idempotent schema migration ledger for SQLite and PostgreSQL runtimes."""


MIGRATIONS = (
    (
        "20261206_001",
        "add_legal_consent_and_session_version",
    ),
    ("20261211_001", "add_journey_request_identity"),
    ("20261214_001", "add_private_system_reports"),
    ("20261214_002", "add_private_report_review_state"),
    ("20261215_001", "add_shared_weather_cache_and_gate"),
    ("20261219_001", "add_private_narration_drafts"),
    ("20261219_002", "index_recent_journeys_by_owner"),
)


def _columns(connection, table_name):
    return {
        str(row["name"])
        for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    }


def apply_migrations(connection, *, now):
    """Apply each migration once; callers own the surrounding transaction/commit."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations("
        "version TEXT PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    applied = {
        str(row["version"])
        for row in connection.execute("SELECT version FROM schema_migrations").fetchall()
    }
    completed = []
    for version, name in MIGRATIONS:
        if version in applied:
            continue
        if version == "20261206_001":
            columns = _columns(connection, "users")
            if "terms_accepted_at" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN terms_accepted_at TEXT")
            if "terms_version" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN terms_version TEXT")
            if "session_version" not in columns:
                connection.execute(
                    "ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 1"
                )
        elif version == "20261211_001":
            # Earlier or interrupted installs may already contain one column.
            # Preserve existing values rather than failing or resetting the table.
            columns = _columns(connection, "journeys")
            if "conversation_request_key" not in columns:
                connection.execute("ALTER TABLE journeys ADD COLUMN conversation_request_key TEXT")
            if "conversation_request_digest" not in columns:
                connection.execute("ALTER TABLE journeys ADD COLUMN conversation_request_digest TEXT")
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_journey_conversation_request "
                "ON journeys(user_id, conversation_request_key)"
            )
        elif version == "20261214_001":
            from quick_incident_repository import create_schema
            create_schema(connection)
        elif version == "20261214_002":
            from quick_incident_repository import create_review_schema
            create_review_schema(connection)
        elif version == "20261215_001":
            from weather_shared import create_schema
            create_schema(connection)
        elif version == "20261219_001":
            from narration_drafts import create_schema
            create_schema(connection)
        elif version == "20261219_002":
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_journeys_user_recent "
                "ON journeys(user_id, id DESC)"
            )
        connection.execute(
            "INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
            (version, name, now()),
        )
        completed.append(version)
    return completed
