"""Read-only PostgreSQL readiness contract for the website."""
from functools import cache
import hashlib
from pathlib import Path
from datetime import datetime

from psycopg import Error as RuntimePostgresError

from db_migrations import MIGRATIONS

ROOT = Path(__file__).resolve().parent
ROLE = "hdvia_runtime"
B2_VERSION = "20261219_003"
B2_NAME = "separate_postgres_runtime"
REQUIRED_VERSIONS = dict((*MIGRATIONS, (B2_VERSION, B2_NAME)))
ACL_PATH = ROOT / "migrations" / "007_web_runtime_acl.json"
INDEXES = (
    "idx_auth_attempts_identity_ip_time", "idx_notifications_user_read",
    "idx_audit_logs_target", "idx_journey_conversation_request", "idx_journeys_user_recent",
    "idx_private_system_reports_actor_time", "idx_private_system_reports_time",
    "idx_hdvia_weather_expiry", "idx_championship_attempt_week",
    "idx_championship_candidates_status", "idx_championship_question_review_candidate",
    "idx_championship_questions_pool",
)
CHAMPIONSHIP_TABLES = (
    "championship_settings", "championship_questions", "championship_attempts",
    "championship_question_usage", "championship_question_candidates",
    "championship_question_candidate_versions", "championship_question_review_audit",
)

ROLE_SAFE = """rolcanlogin AND NOT (
    rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
    OR EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member = r.oid)
    OR EXISTS (SELECT 1 FROM pg_catalog.pg_shdepend
               WHERE refclassid = 'pg_catalog.pg_authid'::regclass
                 AND refobjid = r.oid AND deptype = 'o')
)"""

DATABASE_SAFE = """has_database_privilege(r.oid, current_database(), 'CONNECT')
    AND NOT has_database_privilege(r.oid, current_database(), 'CREATE,TEMPORARY')
    AND current_schema() = 'public'
    AND has_schema_privilege(r.oid, 'public', 'USAGE')
    AND NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_namespace n
        WHERE has_schema_privilege(r.oid, n.oid, 'CREATE')
           OR (n.nspname = 'hdvia_knowledge' AND has_schema_privilege(r.oid, n.oid, 'USAGE'))
    )"""


class RuntimeDatabaseHold(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@cache
def acl_manifest():
    import json

    return json.loads(ACL_PATH.read_text(encoding="utf-8"))


@cache
def bootstrap_fingerprint():
    """Hash only checked-in schema, configuration, ACL and migration code."""
    paths = [
        "web_schema.py", "db_migrations.py", "persistent_db.py", "championship_schema.py",
        "quick_incident_repository.py", "weather_shared.py", "narration_drafts.py",
        "runtime_db_contract.py", "runtime_db_migrate.py",
        ACL_PATH.relative_to(ROOT).as_posix(),
    ]
    digest = hashlib.sha256()
    for relative in (*paths, *(p.relative_to(ROOT).as_posix()
                               for p in sorted((ROOT / "migrations").glob("00[1-6]_*.sql")))):
        digest.update(relative.encode("utf-8") + b"\0")
        digest.update((ROOT / relative).read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def verify_inventory(c):
    relations = [(table, "r") for table in acl_manifest()["tables"]]
    relations.extend((name, "i") for name in INDEXES)
    rows = c.execute(
        """SELECT c.relname, c.relkind, a.attname,
            format_type(a.atttypid,a.atttypmod)
                || CASE WHEN a.attnotnull THEN ' NOT NULL' ELSE '' END
                || CASE WHEN a.attidentity<>'' THEN ' IDENTITY' ELSE '' END AS shape
        FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        LEFT JOIN pg_catalog.pg_index i ON i.indexrelid=c.oid
        LEFT JOIN pg_catalog.pg_attribute a
          ON c.relkind='r' AND a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
        WHERE n.nspname='public' AND c.relname=ANY(?::text[])
          AND (i.indexrelid IS NULL OR (i.indisvalid AND i.indisready
               AND (c.relname<>'idx_journey_conversation_request' OR i.indisunique)))""",
        ([name for name, _ in relations],),
    ).fetchall()
    shapes = {(row[0], row[2]): row[3] for row in rows}
    if {(row[0], row[1]) for row in rows} != set(relations) or any(
        shapes.get((table, column)) != shape
        for table, columns in acl_manifest()["columns"].items()
        for column, shape in columns.items()
    ):
        raise RuntimeDatabaseHold("HDVIA_DB_SCHEMA_MISSING")
    keys = c.execute("""SELECT t.relname, pg_catalog.pg_get_constraintdef(k.oid)
        FROM pg_catalog.pg_constraint k
        JOIN pg_catalog.pg_class t ON t.oid=k.conrelid
        JOIN pg_catalog.pg_namespace n ON t.relnamespace=n.oid
        WHERE n.nspname='public' AND k.contype='u' AND k.convalidated AND
          t.relname IN ('championship_attempts', 'championship_question_candidate_versions')""").fetchall()
    required_keys = {
        ("championship_attempts", "UNIQUE (user_id, week_key)"),
        ("championship_question_candidate_versions", "UNIQUE (candidate_id, version)"),
    }
    if not required_keys <= {(row[0], row[1]) for row in keys}:
        raise RuntimeDatabaseHold("HDVIA_DB_SCHEMA_MISSING")


def verify_runtime(c):
    """Check the actual authenticated connection. Only SELECTs are issued."""
    try:
        row = c.execute(f"""SELECT ({ROLE_SAFE}) AND ({DATABASE_SAFE}) AS safe
            FROM pg_catalog.pg_roles r
            WHERE rolname=? AND rolname=current_user AND current_user=session_user""", (ROLE,)).fetchone()
        if not row or not row["safe"]:
            raise RuntimeDatabaseHold("HDVIA_DB_RUNTIME_ROLE")
        verify_inventory(c)
        row = c.execute("""SELECT fingerprint FROM public.hdvia_runtime_bootstrap
            WHERE name='warehouse'""").fetchone()
        if not row or row["fingerprint"] != bootstrap_fingerprint():
            raise RuntimeDatabaseHold("HDVIA_DB_MIGRATION_REQUIRED")
        versions = c.execute("SELECT version,name FROM public.schema_migrations").fetchall()
        if {row["version"]: row["name"] for row in versions} != REQUIRED_VERSIONS:
            raise RuntimeDatabaseHold("HDVIA_DB_MIGRATION_REQUIRED")
        row = c.execute("""SELECT setting_value FROM public.championship_settings
            WHERE setting_key='launch_at'""").fetchone()
        if not row:
            raise RuntimeDatabaseHold("HDVIA_DB_SCHEMA_MISSING")
        datetime.fromisoformat(row["setting_value"])
    except ValueError:
        raise RuntimeDatabaseHold("HDVIA_DB_SCHEMA_MISSING") from None
    except RuntimePostgresError as exc:
        if exc.sqlstate in {"42501", "42P01", "42703"}:
            raise RuntimeDatabaseHold("HDVIA_DB_SCHEMA_OR_ACL") from None
        raise RuntimeDatabaseHold("HDVIA_DB_UNAVAILABLE") from None
