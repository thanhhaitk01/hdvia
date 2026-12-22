"""Store a bounded encrypted review bundle and its stable GitHub run identity."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess

MAX_BUNDLE_BYTES = 8 * 1024 * 1024
WRITER_ROLE = "hdvia_learning_writer"
WORKFLOW_REF = "thanhhaitk01/hdvia/.github/workflows/hdvia-continuous-knowledge-media.yml@refs/heads/main"


class LedgerHold(ValueError):
    """A fixed non-content admission or retention reason."""


def workflow_run(env):
    stop = env.get("HDVIA_AUTOMATION_STOP")
    event = env.get("GITHUB_EVENT_NAME")
    mode = env.get("HDVIA_LEARNING_MODE")
    if not (stop == "0" and env.get("GITHUB_ACTIONS") == "true"
            and env.get("GITHUB_WORKFLOW_REF") == WORKFLOW_REF
            and env.get("GITHUB_RUN_ATTEMPT") == "1"
            and ((event == "schedule" and mode == "scheduled")
                 or (event == "workflow_dispatch" and mode in {"manual", "scheduled"}))):
        raise LedgerHold("HOLD_RUN_NOT_ADMITTED")
    run_id = env.get("GITHUB_RUN_ID", "")
    if not re.fullmatch(r"[1-9][0-9]{0,17}", run_id):
        raise LedgerHold("HOLD_INVALID_RUN_ID")
    return int(run_id)


def writer_dsn(env):
    from psycopg.conninfo import conninfo_to_dict

    dsn = env.get("HDVIA_LEARNING_CANDIDATE_DATABASE_URL", "")
    config = conninfo_to_dict(dsn)
    host = config.get("host", "")
    if (config.get("user") != WRITER_ROLE or config.get("sslmode") != "verify-full"
            or not host or not config.get("dbname") or "," in host or host.startswith("/")
            or config.get("hostaddr") or config.get("service")):
        raise LedgerHold("HOLD_WRITER_CONFIGURATION")
    return dsn


def encrypted_bundle(path):
    with path.open("rb") as stream:
        bundle = stream.read(MAX_BUNDLE_BYTES + 1)
    if not 1 <= len(bundle) <= MAX_BUNDLE_BYTES:
        raise LedgerHold("HOLD_BUNDLE_SIZE")
    # Let OpenSSL parse the existing CMS format. The workflow creates this
    # ciphertext and keeps its recipient key outside the runner.
    parsed = subprocess.run(["openssl", "cms", "-cmsout", "-inform", "DER", "-print", "-noout"],
                            input=bundle, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            check=False, timeout=10)
    # The first metadata line identifies the outer content type. A signed
    # plaintext CMS message is not an encrypted review bundle.
    _, _, content_type = parsed.stdout.partition(b"\n")
    content_type = content_type.split(b"\n", 1)[0].strip()
    if (parsed.returncode or not content_type.startswith((b"contentType: id-smime-ct-authEnvelopedData ",
                                                          b"contentType: pkcs7-envelopedData "))):
        raise LedgerHold("HOLD_BUNDLE_FORMAT")
    return bundle


def write(connect, run_id, base_sha, action, bundle=None):
    """Confirm transitions only after commit; database errors stay with the caller."""
    if not re.fullmatch(r"[0-9a-f]{40}", base_sha):
        raise LedgerHold("HOLD_INVALID_BASE")
    with connect() as conn:
        conn.execute("SET LOCAL statement_timeout = '5s'")
        conn.execute("SET LOCAL lock_timeout = '2s'")
        role, identity = conn.execute("SELECT current_user, session_user").fetchone()
        if (role, identity) != (WRITER_ROLE, WRITER_ROLE):
            raise LedgerHold("HOLD_WRITER_IDENTITY")
        if action == "claim":
            # Confirm both operations exist and the writer can execute them
            # before acquisition is allowed to begin.
            ready = conn.execute("""SELECT rolcanlogin AND NOT (rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole
                OR rolreplication OR rolbypassrls OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid))
                AND NOT has_schema_privilege(current_user, 'hdvia_learning', 'CREATE')
                AND NOT has_table_privilege(current_user, 'hdvia_learning.candidate_run',
                    'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                AND NOT has_any_column_privilege(current_user, 'hdvia_learning.candidate_run',
                    'SELECT,INSERT,UPDATE,REFERENCES')
                AND has_function_privilege(current_user, 'hdvia_learning.settle_run(bigint,text,bytea)', 'EXECUTE')
                AND NOT has_function_privilege(current_user, 'hdvia_learning.reconcile_run(bigint,text)', 'EXECUTE')
                FROM pg_roles r WHERE rolname = current_user""").fetchone()
            if ready != (True,):
                raise LedgerHold("HOLD_WRITER_CONFIGURATION")
            state, = conn.execute("SELECT hdvia_learning.claim_run(%s, %s)", (run_id, base_sha)).fetchone()
        else:
            state, = conn.execute("SELECT hdvia_learning.settle_run(%s, %s, %s)",
                                  (run_id, base_sha, bundle)).fetchone()
    return state


def main():
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["claim", "retain", "hold"])
    parser.add_argument("base_sha")
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    states = {
        "claim": {"STARTED", "HOLD_RUN_EXISTS", "HOLD_RECONCILE"},
        "retain": {"PENDING_REVIEW", "HOLD_MISMATCH"},
        "hold": {"HOLD_RECONCILE", "PENDING_REVIEW", "HOLD_MISMATCH"},
    }
    try:
        run_id = workflow_run(os.environ)
        dsn = writer_dsn(os.environ)
        bundle = encrypted_bundle(args.bundle) if args.action == "retain" and args.bundle else None
        if (args.action == "retain") != (bundle is not None) or (args.action != "retain" and args.bundle):
            raise LedgerHold("HOLD_BUNDLE_ARGUMENT")
        state = write(lambda: psycopg.connect(
            dsn, sslrootcert="/etc/ssl/certs/ca-certificates.crt",
            connect_timeout=10, prepare_threshold=None),
                      run_id, args.base_sha, args.action, bundle)
        state = state if state in states[args.action] else "HOLD_UNKNOWN_RECEIPT"
    except LedgerHold as exc:
        state = str(exc)
    except psycopg.Error as exc:
        # Never print a driver message or the connection string.
        code = exc.sqlstate or ""
        if re.fullmatch(r"[0-9A-Z]{5}", code):
            print("Storage SQLSTATE:", code)
        elif isinstance(exc, psycopg.OperationalError):
            print("Storage connection unavailable")
        state = "HOLD_CANDIDATE_STORAGE"
    except (OSError, subprocess.SubprocessError, ValueError):
        state = "HOLD_CANDIDATE_STORAGE"
    print(state)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write(f"Learning candidate ledger `{args.action}` → `{state}`\n\n")
    success = {"claim": {"STARTED"}, "retain": {"PENDING_REVIEW"},
               "hold": {"HOLD_RECONCILE", "PENDING_REVIEW"}}
    return 0 if state in success[args.action] else 1


if __name__ == "__main__":
    raise SystemExit(main())
