"""Apply the immutable B2 delta using the approved Neon migrator channel."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from psycopg import sql

from genesis import Hold, check_client_tls, counts, ensure, repo_sha, target_conninfo


SHA = "19c7ca14334bcb4330a9c94145f0b4750753ede4"
LAUNCH_AT = "2030-01-01T20:00:00+07:00"
BASE_FINGERPRINT = "f9d68f55b68dfc2f1d4a5effd90f18bfb867f720138e586cd3fb88597649a637"
B2_FINGERPRINT = "e7b97bc5ffa1371b546dd9604c43c47fac72d816a4af92782fc902c271d4678c"
SERVICE = "hdvia_release_delta"
BASE_DATA = ("users", "role_permissions", "journeys", "warehouse_records")


def prepare_service(folder):
    # Reuse the checked-in endpoint/role binding from the previous runner.
    _, parts = target_conninfo()
    host, port = parts["host"], "5432"
    ensure("-pooler." not in host and parts["dbname"] == "hdvia"
           and parts["user"] == "hdvia_migrator", "Wrong migrator target")
    check_client_tls(host, port)
    password = parts["password"]
    ensure("\n" not in password and "\r" not in password, "Unsupported secret format")
    escaped = password.replace("\\", "\\\\").replace(":", "\\:")
    passfile = folder / "pgpass"
    passfile.touch(mode=0o600)
    passfile.write_text(f"{host}:{port}:hdvia:hdvia_migrator:{escaped}\n", encoding="utf-8")
    servicefile = folder / "pg_service.conf"
    servicefile.touch(mode=0o600)
    servicefile.write_text(
        f"[{SERVICE}]\nhost={host}\nport={port}\ndbname=hdvia\nuser=hdvia_migrator\n"
        f"passfile={passfile}\nsslmode=verify-full\nchannel_binding=require\n"
        "sslrootcert=/etc/ssl/certs/ca-certificates.crt\nconnect_timeout=10\n",
        encoding="utf-8",
    )
    for key in tuple(os.environ):
        if key.startswith("PG"):
            os.environ.pop(key)
    os.environ["PGSERVICEFILE"] = str(servicefile)


def read_state(raw):
    ensure(raw.pgconn.ssl_in_use, "PostgreSQL client TLS is inactive")
    ensure(raw.execute("SELECT current_database(), current_user").fetchone()
           == ("hdvia", "hdvia_migrator"), "Connected PostgreSQL identity differs")
    ensure(raw.info.server_version // 10000 == 18, "Unexpected PostgreSQL version")
    ready, = raw.execute("SELECT ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()
    admins, = raw.execute(
        "SELECT count(*) FROM public.users WHERE role='SUPER_ADMIN' AND status='ACTIVE'"
    ).fetchone()
    ensure(ready is False and admins == 1, "STOP policy or active administrator differs")
    marker = raw.execute(
        "SELECT fingerprint, completed_at FROM public.hdvia_runtime_bootstrap WHERE name='warehouse'"
    ).fetchone()
    ensure(marker is not None, "Missing bootstrap witness")
    versions = raw.execute("SELECT version, name, applied_at FROM public.schema_migrations ORDER BY version").fetchall()
    return marker, versions


def apply(candidate, folder):
    sys.path.insert(0, str(candidate))
    from persistent_db import PersistentConnection
    from runtime_db_contract import B2_VERSION, CHAMPIONSHIP_TABLES, ROLE_SAFE, bootstrap_fingerprint, verify_inventory
    from runtime_db_migrate import verify_acl

    def connect():
        return PersistentConnection(f"service={SERVICE}", backend="postgres")

    def protected_rows(raw):
        return {
            table: raw.execute(sql.SQL("SELECT to_jsonb(t)::text FROM public.{} t ORDER BY 1").format(
                sql.Identifier(table)
            )).fetchall()
            for table in BASE_DATA
        }

    def migrate_once():
        result = subprocess.run(
            [sys.executable, "-m", "runtime_db_migrate", "delta", "--service", SERVICE,
             "--launch-at", LAUNCH_AT],
            cwd=candidate, capture_output=True, text=True, timeout=120,
        )
        if result.returncode:
            match = re.search(r"\bHDVIA_DB_[A-Z_]+\b", result.stderr)
            raise Hold(match.group(0) if match else "Canonical delta did not finish")
        ensure(f"Applied {B2_VERSION} with fingerprint {B2_FINGERPRINT}" in result.stdout,
               "Canonical delta receipt differs")

    ensure(repo_sha(candidate) == SHA and bootstrap_fingerprint() == B2_FINGERPRINT,
           "Candidate SHA or fingerprint differs")
    prepare_service(folder)
    before = connect()
    try:
        marker, versions = read_state(before.raw)
        before_counts = counts(before.raw)
        before_rows = protected_rows(before.raw)
        ensure(marker[0] == BASE_FINGERPRINT and len(versions) == 7
               and len(before_rows["users"]) == 1 and not before_rows["journeys"]
               and not before_rows["warehouse_records"] and len(before_rows["role_permissions"]) == 11,
               "Approved pre-B2 baseline differs")
        ensure(not any(f"public.{table}" in before_counts for table in CHAMPIONSHIP_TABLES)
               and not before.raw.execute("SELECT 1 FROM pg_roles WHERE rolname='hdvia_runtime'").fetchone(),
               "A delta already started or the runtime role already exists")
    finally:
        before.close()

    def verify():
        after = connect()
        try:
            new_marker, new_versions = read_state(after.raw)
            ensure(new_marker[0] == B2_FINGERPRINT and len(new_versions) == 8
                   and [row for row in new_versions if row[0] != B2_VERSION] == versions,
                   "Post-delta migration history or fingerprint differs")
            verify_inventory(after)
            verify_acl(after)
            ensure(after.raw.execute(f"SELECT {ROLE_SAFE} FROM pg_roles r WHERE rolname='hdvia_runtime'").fetchone()
                   == (True,), "Runtime role has unexpected privilege")
            launch = after.raw.execute(
                "SELECT setting_value FROM public.championship_settings WHERE setting_key='launch_at'"
            ).fetchone()
            after_counts = counts(after.raw)
            ensure(launch == (LAUNCH_AT,) and all(f"public.{table}" in after_counts for table in CHAMPIONSHIP_TABLES),
                   "Championship inventory or approved launch time differs")
            ensure(all(after_counts.get(table) == size + (table == "public.schema_migrations")
                       for table, size in before_counts.items()) and protected_rows(after.raw) == before_rows,
                   "Baseline data changed")
            return new_marker, new_versions
        finally:
            after.close()

    migrate_once()
    first_state = verify()
    migrate_once()
    ensure(verify() == first_state, "Repeating the delta modified the marker or migration ledger")
    return {
        "sha": SHA, "project": "snowy-math-53753886", "branch": "br-red-forest-bii9h1t5",
        "database": "hdvia", "snapshot": "snap-noisy-hall-bii74spa", "migration": B2_VERSION,
        "fingerprint": B2_FINGERPRINT, "launch_at": LAUNCH_AT, "championship_tables": 7,
        "migrator_tls": "verify-full", "channel_binding": "require", "runtime_acl_verified": True,
        "baseline_data_preserved": True, "delta_idempotent": True,
    }


if __name__ == "__main__":
    try:
        ensure(os.environ.get("HDVIA_AUTOMATION_STOP") == os.environ.get("HDVIA_REPOSITORY_STOP") == "1"
               and os.environ.get("HDVIA_PRODUCTION_LEDGER_READ") == "0", "Release switches differ")
        with TemporaryDirectory(prefix="hdvia-delta-", dir=os.environ.get("RUNNER_TEMP")) as temp:
            receipt = apply(Path(sys.argv[1]).resolve(strict=True), Path(temp))
        output = Path(os.environ["RUNNER_TEMP"]) / "hdvia-neon-b2-receipt.json"
        output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print("HDVIA_NEON_B2 " + json.dumps(receipt, sort_keys=True))
    except Hold as error:
        raise SystemExit(f"HOLD: {error}") from None
    except Exception as error:
        raise SystemExit(f"HOLD: Neon release verification failed ({type(error).__name__})") from None
