"""Read-only preflight for the shared HDVIA Preview ledger.

Run from the reviewed commit with the isolated QA DSN already provisioned.
No migrations, seed writes, credentials in logs or deployment permission.
"""
import json
import os
from pathlib import Path

from knowledge_claims import (latest_claims, claim_revision, validate_ledger_record,
                              read_packaged_ledger, parse_packaged_ledger)
from knowledge_ledger import configured_postgres
from knowledge_release_alignment import compare_inventory
from qa.production_storage_preflight import assess


def expected_inventory(root):
    warehouse = Path(root) / "data" / "warehouse"
    seed = json.loads((warehouse / "typed_knowledge_seed_v3.json").read_text(encoding="utf8"))["records"]
    archived = read_packaged_ledger(str(warehouse / "validated_knowledge.jsonl"))
    return _inventory(seed, archived)


def _inventory(seed, archived):
    if not seed or not archived:
        raise ValueError("Reviewed inventory missing")
    return [{**row, "knowledge_id": validate_ledger_record(row), "revision": claim_revision(row)}
            for row in latest_claims([*seed, *archived]).values()]


def inspect(root, ledger):
    return _inspect(root, ledger, expected_inventory(root))


class CarryoverRequired(RuntimeError):
    """No matching issue 64 transition receipt for a retired packaged ledger."""


def _packaged_inventory_retired(root):
    warehouse = root / "data" / "warehouse"
    seed_file = warehouse / "typed_knowledge_seed_v3.json"
    archive = warehouse / "validated_knowledge.jsonl"
    return (json.loads(seed_file.read_text(encoding="utf8")).get("records") == []
            and not archive.exists() and not Path(str(archive) + ".sha256").exists())


def inspect_worker(root, ledger, store, sha, *, inventory_version=None):
    """Use the reviewed historical bytes on a clean, exactly migrated QA checkout."""
    root = Path(root)
    scope = {} if inventory_version is None else {"revocation_scope": (sha, inventory_version)}
    if not _packaged_inventory_retired(root):
        return _inspect(root, ledger, expected_inventory(root), **scope)
    from qa.checkpoint_transition import matches_carryover
    from qa.unified_review_feedback import HANDOFF_KEY
    if os.environ.get("VERCEL_ENV") != "qa":
        raise RuntimeError("Isolated QA carryover required")
    current = store.current(HANDOFF_KEY)
    if (not current or current["revision"] < 2
            or current["payload"].get("target_sha") != sha
            or current["payload"].get("handoff_revision") != current["revision"]
            or not matches_carryover(store, store.current(HANDOFF_KEY, at_revision=2), sha)):
        raise CarryoverRequired("Historical QA carryover receipt does not match")
    return _inspect_history(root, ledger, **scope)


def _inspect_history(root, ledger, *, revocation_scope=None):
    """Compare reviewed bytes only after the caller has checked the exact #64 receipt."""
    import subprocess
    from qa.checkpoint_transition import LEGACY_SHA

    def blob(filename):
        return subprocess.check_output(["git", "show", f"{LEGACY_SHA}:data/warehouse/{filename}"],
                                       cwd=root, stderr=subprocess.DEVNULL, timeout=10)
    try:
        seed = json.loads(blob("typed_knowledge_seed_v3.json"))["records"]
        retained = parse_packaged_ledger(blob("validated_knowledge.jsonl"),
                                         blob("validated_knowledge.jsonl.sha256").decode("ascii").strip())
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        raise RuntimeError("Reviewed historical inventory unavailable") from None
    scope = {} if revocation_scope is None else {"revocation_scope": revocation_scope}
    report = _inspect(root, ledger, _inventory(seed, retained), **scope)
    return {**report, "expected_inventory_sha": LEGACY_SHA}


def _inspect(root, ledger, expected, *, revocation_scope=None):
    with ledger._connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        ledger._timeouts(conn)
        relations = [r[0] for r in conn.execute(
            "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='hdvia_knowledge'").fetchall()]
        functions = [r[0] for r in conn.execute(
            "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='hdvia_knowledge'").fetchall()]
        schema = assess(root, relations=relations, functions=functions)
        checkpoint_read = False
        if schema["schema_present"]:
            conn.execute("SELECT task_key FROM hdvia_knowledge.task_checkpoint_revision LIMIT 1").fetchall()
            checkpoint_read = True
    current = [json.loads(raw) for raw in ledger.snapshot()]
    alignment = compare_inventory(expected, current, revocation_scope=revocation_scope)
    return {"schema_present": schema["schema_present"],
            "missing_relations": schema["missing_relations"],
            "missing_functions": schema["missing_functions"],
            "checkpoint_read": checkpoint_read,
            "alignment": {k:v for k,v in alignment.items() if k!="details"},
            "ledger_preflight_pass": schema["schema_present"] and checkpoint_read and alignment["all_expected_exact"],
            "worker_runtime_tested": False, "preview_http_tested": False,
            "production_write": False, "deployment_authorized": False}


def inspect_clean_foundation(root, ledger, *, expected_epoch):
    """Separate read-only first-start contract for an empty isolated database.

    The historical preflight above is deliberately unchanged. A clean genesis
    is not a worker authorization, production cutover, or migration operation.
    This check is valid only before any research, not for an evolved ledger.
    """
    from uuid import UUID
    if os.environ.get("VERCEL_ENV") not in {"qa", "preview"}:
        raise RuntimeError("Isolated clean foundation required")
    try:
        epoch = UUID(str(expected_epoch))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Explicit reviewed database epoch required") from None
    warehouse = Path(root) / "data" / "warehouse"
    seed = json.loads((warehouse / "typed_knowledge_seed_v3.json").read_text(encoding="utf8"))
    packaged_empty = (seed.get("records") == [] and
                      not (warehouse / "validated_knowledge.jsonl").exists() and
                      not (warehouse / "validated_knowledge.jsonl.sha256").exists())
    with ledger._connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        ledger._timeouts(conn)
        relations = [r[0] for r in conn.execute(
            "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='hdvia_knowledge'").fetchall()]
        functions = [r[0] for r in conn.execute(
            "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='hdvia_knowledge'").fetchall()]
        schema = assess(root, relations=relations, functions=functions)
        version, occupied = None, None
        if schema["schema_present"]:
            version = conn.execute(
                "SELECT epoch,generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton"
            ).fetchone()
            occupied = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM hdvia_knowledge.claim_revision) "
                "OR EXISTS (SELECT 1 FROM hdvia_knowledge.task_checkpoint_revision)"
            ).fetchone()[0]
    initialized = (version == (epoch, 1, True) and occupied is False)
    new_epoch = (version == (epoch, 0, False) and occupied is False)
    passed = packaged_empty and schema["schema_present"] and initialized
    return {"state": ("CLEAN_GENESIS_VERIFIED" if passed else
                      "CLEAN_GENESIS_NOT_INITIALIZED" if packaged_empty and new_epoch else
                      "HOLD_FOUNDATION_MISMATCH"),
            "packaged_empty": packaged_empty, "schema_present": schema["schema_present"],
            "epoch_matches": version is not None and version[0] == epoch,
            "journal_empty": occupied is False, "ledger_preflight_pass": passed,
            "worker_runtime_tested": False, "execution_authorized": False,
            "production_write": False, "deployment_authorized": False}


def worker_permissions(conn):
    """Check effective privileges without mutating the shared database.

    The candidate worker may append checkpoints via the existing function,
    not modify tables or publish claims. Check grants before any provider
    request. Do not return role names, endpoints or credentials.
    """
    row=conn.execute("""
        SELECT NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls),
               has_schema_privilege(current_user,'hdvia_knowledge','USAGE'),
               has_table_privilege(current_user,'hdvia_knowledge.current_claim','SELECT')
                 AND has_table_privilege(current_user,'hdvia_knowledge.ledger_version','SELECT'),
               has_table_privilege(current_user,'hdvia_knowledge.task_checkpoint_revision','SELECT'),
               has_function_privilege(current_user,
                    'hdvia_knowledge.append_task_checkpoint(text,integer,jsonb)','EXECUTE'),
               NOT has_function_privilege(current_user,
                    'hdvia_knowledge.append_revision(text,integer,jsonb)','EXECUTE'),
               NOT EXISTS (
                 SELECT 1 FROM (VALUES
                   ('hdvia_knowledge.claim_revision'),
                   ('hdvia_knowledge.task_checkpoint_revision'),
                   ('hdvia_knowledge.ledger_version')
                 ) AS tables(rel)
                 CROSS JOIN (VALUES ('INSERT'),('UPDATE'),('DELETE'),('TRUNCATE')) AS grants(priv)
                 WHERE has_table_privilege(current_user,tables.rel,grants.priv)
               ),
               NOT has_schema_privilege(current_user,'hdvia_knowledge','CREATE'),
               NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member=pg_roles.oid)
        FROM pg_roles WHERE rolname=current_user
    """).fetchone()
    names=("limited_role","schema_usage","knowledge_read","checkpoint_read",
           "checkpoint_append","claim_append_denied","direct_mutation_denied","schema_create_denied",
           "role_memberships_denied")
    if row is None or len(row)!=len(names):
        raise RuntimeError("Worker privilege inspection unavailable")
    result=dict(zip(names,(v is True for v in row)))
    return {**result,"worker_permissions_pass":all(result.values())}


def require_worker_permissions(ledger, *, expected_role=None):
    with ledger._connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        ledger._timeouts(conn)
        if expected_role is not None:
            roles = conn.execute("SELECT session_user, current_user").fetchone()
            if roles != (expected_role, expected_role):
                raise RuntimeError("Protected QA worker identity mismatch")
        report=worker_permissions(conn)
    if not report["worker_permissions_pass"]:
        failed=sorted(k for k,v in report.items() if not v and k!="worker_permissions_pass")
        raise RuntimeError("Isolated worker privilege preflight failed: "+",".join(failed))
    return report


def main():
    if (os.environ.get("VERCEL_ENV") not in {"qa", "preview"}
            or os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND") != "postgres"):
        raise RuntimeError("Isolated QA/Preview configuration required")
    report = inspect(Path(__file__).resolve().parents[1], configured_postgres())
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report["ledger_preflight_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
