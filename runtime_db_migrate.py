"""Owner-only PostgreSQL genesis and B2 delta. The Flask app never invokes this module."""
import argparse
from datetime import datetime, timezone
import os
import re

from psycopg import Error
from psycopg.conninfo import make_conninfo

from championship_schema import create_schema as create_championship
from db_migrations import MIGRATIONS
from persistent_db import PersistentConnection
from runtime_db_contract import (
    B2_NAME, B2_VERSION, REQUIRED_VERSIONS, ROLE, ROLE_SAFE, ROOT,
    RuntimeDatabaseHold, acl_manifest, bootstrap_fingerprint, verify_inventory,
)
from web_schema import create_web_schema, seed_role_permissions

LOCK = (1852001, 2)
LEDGER_OBJECTS = {"claim_revision", "current_claim", "ledger_version", "task_checkpoint_revision"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _baseline(c, *, allow_b2):
    versions = dict(c.raw.execute("SELECT version,name FROM public.schema_migrations").fetchall())
    if versions != dict(MIGRATIONS) and not (allow_b2 and versions == REQUIRED_VERSIONS):
        raise RuntimeDatabaseHold("HDVIA_DB_BASELINE_VERSION")
    objects = c.raw.execute(
        """SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='hdvia_knowledge' AND c.relkind IN ('r','v')""",
    ).fetchall()
    if not LEDGER_OBJECTS <= {row[0] for row in objects}:
        raise RuntimeDatabaseHold("HDVIA_DB_LEDGER_BASELINE")
    state = c.raw.execute("SELECT ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()
    if not state or state[0] is not False:
        raise RuntimeDatabaseHold("HDVIA_DB_LEDGER_BASELINE")
    reader = c.raw.execute("""SELECT NOT (rolcanlogin OR rolsuper OR rolcreatedb OR
        rolcreaterole OR rolinherit OR rolreplication OR rolbypassrls)
        FROM pg_roles WHERE rolname='hdvia_production_reader'""").fetchone()
    if not reader or not reader[0]:
        raise RuntimeDatabaseHold("HDVIA_DB_LEDGER_BASELINE")
    return versions


def _genesis(c):
    relations = c.raw.execute("""SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname IN ('public','hdvia_knowledge') AND c.relkind IN ('r','v','p','S') LIMIT 1""").fetchone()
    if relations:
        raise RuntimeDatabaseHold("HDVIA_DB_GENESIS_NOT_EMPTY")
    create_web_schema(c, now=now)
    seed_role_permissions(c)
    c.raw.execute("""CREATE TABLE public.hdvia_runtime_bootstrap(
        name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, completed_at TEXT NOT NULL)""")
    for path in sorted((ROOT / "migrations").glob("00[1-6]_*.sql")):
        script = path.read_text(encoding="utf-8")
        if path.name.startswith("005_"):
            # This role is cluster-wide. Reuse only the existing safe NOLOGIN
            # role, and give it the original, database-local reader ACL.
            if c.raw.execute("SELECT 1 FROM pg_roles WHERE rolname='hdvia_production_reader'").fetchone():
                script = script[script.index("GRANT USAGE"):]
        c.raw.execute(script)
    _baseline(c, allow_b2=False)


def _prepare_role(c):
    from psycopg.sql import Identifier, SQL

    role = Identifier(ROLE)
    if not c.raw.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (ROLE,)).fetchone():
        c.raw.execute(SQL("""CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB
            NOCREATEROLE NOREPLICATION NOBYPASSRLS""").format(role))
    safe = c.raw.execute(f"SELECT {ROLE_SAFE} FROM pg_roles r WHERE rolname=%s",
                         (ROLE,)).fetchone()
    if not safe or not safe[0]:
        raise RuntimeDatabaseHold("HDVIA_DB_UNSAFE_RUNTIME_ROLE")

    (database,) = c.raw.execute("SELECT current_database()").fetchone()
    database = Identifier(database)
    c.raw.execute(SQL("REVOKE CREATE,TEMPORARY ON DATABASE {} FROM PUBLIC").format(database))
    c.raw.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    c.raw.execute(SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, role))
    c.raw.execute(SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
    for table, privileges in acl_manifest()["tables"].items():
        if privileges:
            c.raw.execute(SQL("GRANT {} ON TABLE public.{} TO {}").format(
                SQL(", ").join(map(SQL, privileges)), Identifier(table), role))


def verify_acl(c):
    """Assert exact effective grants, including PUBLIC, columns and grant options."""
    manifest = acl_manifest()
    scope = c.raw.execute("""SELECT
        has_database_privilege(%s,current_database(),'CONNECT') AND
        NOT has_database_privilege(%s,current_database(),'CREATE,TEMPORARY,CONNECT WITH GRANT OPTION') AND
        has_schema_privilege(%s,'public','USAGE') AND
        NOT has_schema_privilege(%s,'public','USAGE WITH GRANT OPTION') AND
        NOT EXISTS (SELECT 1 FROM pg_namespace WHERE has_schema_privilege(%s,oid,'CREATE')) AND
        NOT has_schema_privilege(%s,'hdvia_knowledge','USAGE') AND
        NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE p.prosecdef AND n.nspname NOT IN ('pg_catalog','information_schema')
              AND has_schema_privilege(%s,n.oid,'USAGE') AND has_function_privilege(%s,p.oid,'EXECUTE'))
        """, (ROLE,) * 8).fetchone()[0]
    if not scope:
        raise RuntimeDatabaseHold("HDVIA_DB_ACL_SCOPE")

    table_rights = ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"]
    if c.raw.info.server_version >= 170000:
        table_rights.append("MAINTAIN")
    rows = c.raw.execute("""SELECT n.nspname, c.relname, privilege,
           has_table_privilege(%s,c.oid,privilege),
           has_table_privilege(%s,c.oid,privilege || ' WITH GRANT OPTION')
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        CROSS JOIN unnest(%s::text[]) AS privilege
        WHERE c.relkind IN ('r','p','v','m','f')
          AND n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_%%'
        """, (ROLE, ROLE, table_rights)).fetchall()
    for schema, table, privilege, granted, grantable in rows:
        allowed = privilege in manifest["tables"].get(table, ()) if schema == "public" else False
        if granted != allowed or grantable:
            raise RuntimeDatabaseHold("HDVIA_DB_ACL_TABLE")
    columns = c.raw.execute("""SELECT n.nspname,c.relname,a.attname,privilege,
           has_column_privilege(%s,c.oid,a.attnum,privilege),
           has_column_privilege(%s,c.oid,a.attnum,privilege || ' WITH GRANT OPTION')
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
        CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) AS privilege
        WHERE c.relkind IN ('r','p','v','m','f')
          AND n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_%%'
        """, (ROLE, ROLE)).fetchall()
    for schema, table, column, privilege, granted, grantable in columns:
        privileges = manifest["tables"].get(table, ()) if schema == "public" else ()
        allowed = privilege in privileges or f"{privilege} ({column})" in privileges
        if granted != allowed or grantable:
            raise RuntimeDatabaseHold("HDVIA_DB_ACL_COLUMN")
    if c.raw.execute("""SELECT 1 FROM pg_class WHERE CASE WHEN relkind='S'
        THEN has_sequence_privilege(%s,oid,'USAGE,SELECT,UPDATE') ELSE false END LIMIT 1""", (ROLE,)).fetchone():
        raise RuntimeDatabaseHold("HDVIA_DB_ACL_SEQUENCE")


def migrate(c, *, mode, launch_at=None):
    if mode not in {"delta", "genesis"}:
        raise ValueError("Unknown migration mode")
    with c.raw.transaction():
        c.execute("SET LOCAL search_path TO public")
        c.execute("SET LOCAL lock_timeout = '5s'")
        c.execute("SET LOCAL statement_timeout = '30s'")
        c.execute("SELECT pg_advisory_xact_lock(?,?)", LOCK)
        if mode == "genesis":
            _genesis(c)
        else:
            versions = _baseline(c, allow_b2=True)
            marker = c.raw.execute("""SELECT fingerprint FROM public.hdvia_runtime_bootstrap
                WHERE name='warehouse'""").fetchone()
            if not marker or not re.fullmatch(r"[a-f0-9]{64}", marker[0]):
                raise RuntimeDatabaseHold("HDVIA_DB_BASELINE_MARKER")
            if B2_VERSION in versions and marker[0] != bootstrap_fingerprint():
                raise RuntimeDatabaseHold("HDVIA_DB_B2_FINGERPRINT_CHANGED")
            if not c.raw.execute("""SELECT 1 FROM public.users
                WHERE role='SUPER_ADMIN' AND status='ACTIVE' LIMIT 1""").fetchone():
                raise RuntimeDatabaseHold("HDVIA_DB_BASELINE_ADMIN")

        existing = c.raw.execute("""SELECT setting_value FROM public.championship_settings
            WHERE setting_key='launch_at'""").fetchone() if c.raw.execute(
                "SELECT to_regclass('public.championship_settings')").fetchone()[0] else None
        launch = existing[0] if existing else launch_at
        if not launch or (datetime.fromisoformat(launch).utcoffset() is None and not existing):
            raise RuntimeDatabaseHold("HDVIA_DB_LAUNCH_AT_REQUIRED")
        create_championship(c, launch_at=launch)
        verify_inventory(c)
        _prepare_role(c)
        verify_acl(c)
        c.execute("""INSERT INTO public.schema_migrations(version,name,applied_at) VALUES(?,?,?)
            ON CONFLICT(version) DO NOTHING""", (B2_VERSION, B2_NAME, now()))
        c.execute("""INSERT INTO public.hdvia_runtime_bootstrap(name,fingerprint,completed_at) VALUES(?,?,?)
            ON CONFLICT(name) DO UPDATE SET fingerprint=EXCLUDED.fingerprint,completed_at=EXCLUDED.completed_at
            WHERE hdvia_runtime_bootstrap.fingerprint<>EXCLUDED.fingerprint""",
                  ("warehouse", bootstrap_fingerprint(), now()))
    return bootstrap_fingerprint()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("delta", "genesis"))
    parser.add_argument("--service", required=True, help="Name of an operator-managed libpq service")
    parser.add_argument("--launch-at", help="Previously approved Championship timestamp with UTC offset")
    args = parser.parse_args()
    if os.environ.get("VERCEL") or os.environ.get("HDVIA_AUTOMATION_STOP") != "1" or (
            os.environ.get("HDVIA_PRODUCTION_LEDGER_READ", "0") != "0"):
        parser.exit(1, "HOLD: owner process with STOP=1 and ledger read disabled required\n")
    c = None
    try:
        c = PersistentConnection(make_conninfo(service=args.service), backend="postgres")
        value = migrate(c, mode=args.mode, launch_at=args.launch_at)
    except RuntimeDatabaseHold as exc:
        parser.exit(1, f"HOLD: {exc.code}\n")
    except (Error, ValueError) as exc:
        parser.exit(1, f"HOLD: owner migration failed ({getattr(exc, 'sqlstate', None) or 'invalid configuration'})\n")
    finally:
        if c is not None:
            c.close()
    print(f"Applied {B2_VERSION} with fingerprint {value}")


if __name__ == "__main__":
    main()
