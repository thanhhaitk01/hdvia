"""Provision and verify the first Neon runtime password in one process."""
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory

from psycopg import OperationalError, sql
from psycopg.conninfo import make_conninfo

from genesis import Hold, counts, ensure, repo_sha
from release_delta import BASE_DATA, B2_FINGERPRINT, LAUNCH_AT, SERVICE, SHA, prepare_service, read_state


ROLE = "hdvia_runtime"


def verify_logging(raw):
    settings = dict(raw.execute("""
        SELECT name, setting FROM pg_catalog.pg_settings WHERE name IN (
            'log_statement', 'log_min_error_statement', 'log_min_duration_statement',
            'log_min_duration_sample', 'log_transaction_sample_rate',
            'log_parameter_max_length_on_error', 'pg_stat_statements.track',
            'pgaudit.log', 'auto_explain.log_nested_statements'
        )
    """).fetchall())
    ensure(settings.get("log_statement") == "none"
           and settings.get("log_min_error_statement") == "panic"
           and settings.get("log_min_duration_statement") == "-1"
           and settings.get("log_min_duration_sample") == "-1"
           and settings.get("log_transaction_sample_rate") == "0"
           and settings.get("log_parameter_max_length_on_error") == "0"
           and settings.get("pg_stat_statements.track") in ("top", "none")
           and settings.get("pgaudit.log", "none") in ("", "none")
           and settings.get("auto_explain.log_nested_statements", "off") == "off",
           "The observed logging policy does not allow safe credential provisioning")


def set_password(raw, password):
    # Neon accepts only plaintext for a first password. Stream it via COPY
    # and keep it out of all client query texts and top-level query statistics.
    raw.execute("CREATE TEMP TABLE hdvia_first_runtime_input (credential text NOT NULL) ON COMMIT DROP")
    with raw.cursor() as cursor, cursor.copy(
        "COPY pg_temp.hdvia_first_runtime_input (credential) FROM STDIN"
    ) as stream:
        stream.write_row((password,))
    raw.execute("""
        DO $hdvia$
        BEGIN
            EXECUTE pg_catalog.format(
                'ALTER ROLE %I PASSWORD %L', 'hdvia_runtime',
                (SELECT credential FROM pg_temp.hdvia_first_runtime_input)
            );
        EXCEPTION WHEN OTHERS THEN
            RAISE EXCEPTION USING ERRCODE = SQLSTATE, MESSAGE = 'Neon rejected the first runtime password';
        END;
        $hdvia$
    """)
    raw.execute("DROP TABLE pg_temp.hdvia_first_runtime_input")


def data_rows(raw):
    return [
        raw.execute(sql.SQL("SELECT to_jsonb(t)::text FROM public.{} t ORDER BY 1").format(
            sql.Identifier(table)
        )).fetchall()
        for table in BASE_DATA
    ]


def apply(candidate):
    ensure(os.environ.get("HDVIA_REPOSITORY_STOP") == os.environ.get("HDVIA_AUTOMATION_STOP") == "1"
           and os.environ.get("HDVIA_PRODUCTION_LEDGER_READ") == "0", "Release switches differ")
    ensure(repo_sha(candidate) == SHA, "Candidate SHA differs")
    sys.path.insert(0, str(candidate))
    from persistent_db import PersistentConnection
    from runtime_db_contract import bootstrap_fingerprint, verify_runtime
    from runtime_db_migrate import verify_acl

    ensure(bootstrap_fingerprint() == B2_FINGERPRINT, "Candidate B2 fingerprint differs")
    with TemporaryDirectory(prefix="hdvia-migrator-", dir=os.environ["RUNNER_TEMP"]) as name:
        prepare_service(Path(name))
        owner = PersistentConnection(f"service={SERVICE}", backend="postgres")
        try:
            with owner.raw.transaction():
                owner.raw.execute("SET LOCAL lock_timeout = '5s'")
                owner.raw.execute("SET LOCAL statement_timeout = '30s'")
                owner.raw.execute("SELECT pg_advisory_xact_lock(1852001, 2)")
                marker, versions = read_state(owner.raw)
                ensure(marker[0] == B2_FINGERPRINT and len(versions) == 8, "Production B2 state differs")
                launch = owner.raw.execute(
                    "SELECT setting_value FROM public.championship_settings WHERE setting_key='launch_at'"
                ).fetchone()
                ensure(launch == (LAUNCH_AT,), "The competition lock differs")
                missing = owner.raw.execute(
                    "SELECT rolpassword IS NULL FROM pg_catalog.pg_authid WHERE rolname=%s", (ROLE,)
                ).fetchone()
                ensure(missing == (True,), "A runtime password already exists or the role is missing")
                verify_acl(owner)
                verify_logging(owner.raw)
                inventory = counts(owner.raw)
                protected_rows = data_rows(owner.raw)

                password = secrets.token_urlsafe(48) + "".join(
                    secrets.choice(group) for group in (
                        "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz", "0123456789", "!%+",
                    )
                )
                set_password(owner.raw, password)
                ensure(read_state(owner.raw) == (marker, versions) and counts(owner.raw) == inventory
                       and data_rows(owner.raw) == protected_rows,
                       "Release state changed while provisioning the credential")
                verify_acl(owner)
                host = owner.raw.info.host
        finally:
            owner.close()

        try:
            runtime = PersistentConnection(make_conninfo(
                host=host, port=5432, dbname="hdvia", user=ROLE, password=password,
                sslmode="verify-full", sslrootcert="/etc/ssl/certs/ca-certificates.crt",
                channel_binding="require",
            ), backend="postgres")
        except OperationalError as error:
            raise Hold(f"Role updated, but a fresh runtime login failed ({error.sqlstate or 'connect error'})") from None
        finally:
            del password
        try:
            ensure(runtime.raw.pgconn.ssl_in_use, "Runtime login is not protected by TLS")
            ensure(runtime.raw.execute("SELECT current_database(), current_user").fetchone() == ("hdvia", ROLE),
                   "Runtime login identity differs")
            verify_runtime(runtime)
        finally:
            runtime.close()

    receipt = {
        "sha": SHA, "database": "hdvia", "role": ROLE, "first_password_applied": True,
        "migrator_tls": "verify-full", "runtime_login_tls": "verify-full", "fingerprint": B2_FINGERPRINT,
        "acl_unchanged": True, "data_inventory_unchanged": True, "stop": 1, "ledger_read": 0,
        "operator_reset_required": True,
    }
    (Path(os.environ["RUNNER_TEMP"]) / "hdvia-runtime-first-password-receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8",
    )
    print("HDVIA_RUNTIME_CREDENTIAL " + json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    try:
        apply(Path(sys.argv[1]).resolve(strict=True))
    except Hold as error:
        raise SystemExit(f"HOLD: {error}") from None
    except Exception as error:
        raise SystemExit(f"HOLD: runtime credential operation failed ({type(error).__name__})") from None
