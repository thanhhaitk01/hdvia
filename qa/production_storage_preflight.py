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


# Application schema is separate from the versioned knowledge ledger.
# These are the exact minimum contracts of the existing migrations, not a
# production deployment certificate. Catalog metadata only; no personal rows.
APPLICATION_COLUMNS={
    "users":frozenset({"id","terms_accepted_at","terms_version","session_version"}),
    "journeys":frozenset({"id","user_id","conversation_request_key","conversation_request_digest"}),
    "narration_drafts":frozenset({"user_id","draft_id","version_id","title","body","created_at"}),
    "schema_migrations":frozenset({"version","name","applied_at"}),
    "private_system_reports":frozenset({"user_id","request_id","kind","component","received_at"}),
    "private_report_reviews":frozenset({"kind","component","reviewed_through"}),
}
APPLICATION_INDEXES=frozenset({
    "idx_journey_conversation_request", "idx_journeys_user_recent",
    "idx_private_system_reports_actor_time", "idx_private_system_reports_time",
})

def assess_application(*,columns,indexes=(),applied_versions=()):
    from db_migrations import MIGRATIONS as application_migrations
    if not isinstance(columns,dict):
        raise ValueError("Expected application metadata")
    expected_versions={version for version,_ in application_migrations}
    missing_tables=sorted(set(APPLICATION_COLUMNS)-set(columns))
    missing_columns={name:sorted(required-set(columns.get(name,()))) for name,required in APPLICATION_COLUMNS.items()
                     if name in columns and required-set(columns[name])}
    missing_indexes=sorted(APPLICATION_INDEXES-set(indexes))
    missing_versions=sorted(expected_versions-set(applied_versions))
    ready=not (missing_tables or missing_columns or missing_indexes or missing_versions)
    return {"state":"SCHEMA_PRESENT_REQUIRES_RUNTIME_TEST" if ready else "APPLICATION_MIGRATION_REQUIRED",
            "missing_tables":missing_tables,"missing_columns":missing_columns,
            "missing_indexes":missing_indexes,"missing_versions":missing_versions,
            "schema_present":ready,"authenticated_http_tested":False,
            "production_write":False,"migration_authorized":False,"release_authorized":False}
