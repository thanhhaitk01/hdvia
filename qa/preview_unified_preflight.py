"""Read-only preflight for the shared HDVIA Preview ledger.

Run from the reviewed commit with the isolated QA DSN already provisioned.
No migrations, seed writes, credentials in logs or deployment permission.
"""
import json
import os
from pathlib import Path

from knowledge_claims import latest_claims, claim_revision, validate_ledger_record, read_packaged_ledger
from knowledge_ledger import configured_postgres
from knowledge_release_alignment import compare_inventory
from qa.production_storage_preflight import assess


def expected_inventory(root):
    warehouse = Path(root) / "data" / "warehouse"
    seed = json.loads((warehouse / "typed_knowledge_seed_v3.json").read_text(encoding="utf8"))["records"]
    archived = read_packaged_ledger(str(warehouse / "validated_knowledge.jsonl"))
    if not seed or not archived:
        raise ValueError("Reviewed inventory missing")
    return [{**row, "knowledge_id": validate_ledger_record(row), "revision": claim_revision(row)}
            for row in latest_claims([*seed, *archived]).values()]


def inspect(root, ledger):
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
    alignment = compare_inventory(expected_inventory(root), current)
    return {"schema_present": schema["schema_present"],
            "missing_relations": schema["missing_relations"],
            "missing_functions": schema["missing_functions"],
            "checkpoint_read": checkpoint_read,
            "alignment": {k:v for k,v in alignment.items() if k!="details"},
            "ledger_preflight_pass": schema["schema_present"] and checkpoint_read and alignment["all_expected_exact"],
            "worker_runtime_tested": False, "preview_http_tested": False,
            "production_write": False, "deployment_authorized": False}


def main():
    if (os.environ.get("VERCEL_ENV") not in {"qa", "preview"}
            or os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND") != "postgres"):
        raise RuntimeError("Isolated QA/Preview configuration required")
    report = inspect(Path(__file__).resolve().parents[1], configured_postgres())
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report["ledger_preflight_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
