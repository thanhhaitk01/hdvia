"""Read-only storage contract inventory; never enables a production backend.

A successful inventory is not permission to migrate or publish. Callers
supply already-observed database metadata, not credentials or claim rows.
"""
from pathlib import Path
import hashlib

MIGRATIONS=("001_knowledge_ledger.sql","002_knowledge_ledger_runtime.sql","003_knowledge_ledger_task_checkpoint.sql")
RELATIONS=frozenset({"claim_revision","ledger_version","current_claim","task_checkpoint_revision"})
FUNCTIONS=frozenset({"append_revision","bump_generation","append_task_checkpoint"})

def assess(root,*,relations=(),functions=()):
    paths=[Path(root)/"migrations"/name for name in MIGRATIONS]
    receipts={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    missing_relations=sorted(RELATIONS-set(relations))
    missing_functions=sorted(FUNCTIONS-set(functions))
    present=not missing_relations and not missing_functions
    return {"state":"SCHEMA_PRESENT_REQUIRES_ROLE_AND_REVISION_VALIDATION" if present else "MIGRATION_REQUIRED",
            "migration_sha256":receipts,"missing_relations":missing_relations,
            "missing_functions":missing_functions,"schema_present":present,
            "production_write":False,"migration_authorized":False,
            "release_authorized":False,"runtime_enabled":False,
            "next_checks":["REHEARSE_MIGRATIONS_ON_ISOLATED_DATABASE","CHECK_LEAST_PRIVILEGE_AND_REVOKED_CLAIMS",
                "RECONCILE_EXACT_REVISIONS","CHECK_RESTART_AND_REPLAY","REVIEW_PRODUCTION_CUTOVER_AND_ROLLBACK"]}
