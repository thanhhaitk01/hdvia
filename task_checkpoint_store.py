"""Candidate checkpoint storage for isolated PostgreSQL QA.

This is a storage primitive, not an executor, a lease manager, a publication
gate or a replacement for the other local ledgers. Opt-in only.
"""
from __future__ import annotations

import os
import json
from contextlib import contextmanager

from knowledge_ledger import LedgerUnavailable, configured_postgres


def configured_task_checkpoints():
    """Fail closed; never select a local fallback in shared mode."""
    if (os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND") != "postgres"
            or os.environ.get("VERCEL_ENV") == "production"):
        raise LedgerUnavailable("Isolated task checkpoints are not enabled")
    return PostgresTaskCheckpoints(configured_postgres())


class PostgresTaskCheckpoints:
    def __init__(self, ledger):
        self._ledger = ledger

    @staticmethod
    def _key(task_key):
        if (not isinstance(task_key, str) or not 1 <= len(task_key) <= 240
                or task_key != task_key.strip() or not task_key.strip()):
            raise ValueError("Invalid task checkpoint key")
        return task_key

    @staticmethod
    def _check_environment():
        if os.environ.get("VERCEL_ENV") == "production":
            raise LedgerUnavailable("Task checkpoints are QA only")

    @contextmanager
    def catalog_execution_guard(self, task_id):
        """Nonblocking transaction lock for one bounded catalog operation.

        The database releases the lock if the session ends. This is not an
        exactly-once external-call guarantee if a connection is lost mid-call.
        """
        self._check_environment()
        key = self._key("catalog-execution:" + task_id)
        try:
            with self._ledger._connect() as conn:
                self._ledger._timeouts(conn)
                acquired = conn.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (key,)
                ).fetchone()[0]
                yield acquired is True
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not confirm catalog execution guard") from None

    def current(self, task_key, *, at_revision=None):
        self._check_environment()
        task_key = self._key(task_key)
        if at_revision is not None and (type(at_revision) is not int or not 1 <= at_revision <= 2147483647):
            raise ValueError("Invalid checkpoint read revision")
        try:
            with self._ledger._connect() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self._ledger._timeouts(conn)
                query = "SELECT revision,payload FROM hdvia_knowledge.task_checkpoint_revision WHERE task_key=%s"
                if at_revision is None:
                    row = conn.execute(query + " ORDER BY revision DESC LIMIT 1", (task_key,)).fetchone()
                else:
                    row = conn.execute(query + " AND revision=%s", (task_key, at_revision)).fetchone()
                if row is None:
                    return None
                revision, payload = row
                if type(revision) is not int or revision < 1 or not isinstance(payload, dict):
                    raise LedgerUnavailable("Invalid stored task checkpoint")
                return {"task_key": task_key, "revision": revision, "payload": payload}
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not read task checkpoint") from None

    def current_many(self, task_keys):
        """Read bounded checkpoint keys from one read-only snapshot."""
        self._check_environment()
        keys=list(dict.fromkeys(self._key(key) for key in task_keys))
        if len(keys)>5000:
            raise ValueError("Checkpoint batch exceeds QA limit")
        if not keys:
            return {}
        try:
            with self._ledger._connect() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self._ledger._timeouts(conn)
                rows=conn.execute(
                    "SELECT DISTINCT ON (task_key) task_key,revision,payload "
                    "FROM hdvia_knowledge.task_checkpoint_revision "
                    "WHERE task_key=ANY(%s) ORDER BY task_key,revision DESC", (keys,)
                ).fetchall()
                if any(type(rev) is not int or rev<1 or not isinstance(payload,dict) for _,rev,payload in rows):
                    raise LedgerUnavailable("Invalid shared checkpoint batch")
                return {key:{"task_key":key,"revision":rev,"payload":payload} for key,rev,payload in rows}
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not read checkpoint batch") from None

    def pending_knowledge_events(self, limit=100, *, after_key=None):
        """Read a bounded pending page, optionally after a validated event key.

        Cursor movement is a scan hint only: the missing dispatch receipt,
        not the cursor, determines whether an event remains pending.
        """
        self._check_environment()
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid event replay limit")
        if after_key is not None:
            import re
            if not isinstance(after_key, str) or not re.fullmatch(r"knowledge-event:evt:[0-9a-f]{24}", after_key):
                raise ValueError("Invalid event replay cursor")
        # Keep the original first-page query for pressure probes. Include
        # any unexpected later revision of the boundary key rather than
        # silently skipping an invalid immutable event.
        boundary = "" if after_key is None else "AND (e.task_key>%s OR (e.task_key=%s AND e.revision>1)) "
        parameters = (limit,) if after_key is None else (after_key, after_key, limit)
        try:
            with self._ledger._connect() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self._ledger._timeouts(conn)
                rows = conn.execute(
                    "SELECT e.task_key,e.revision,e.payload "
                    "FROM hdvia_knowledge.task_checkpoint_revision e "
                    "WHERE e.task_key LIKE 'knowledge-event:%%' "
                    "AND NOT EXISTS (SELECT 1 FROM hdvia_knowledge.task_checkpoint_revision r "
                    "WHERE r.task_key='knowledge-dispatch:' || substring(e.task_key from 17)) "
                    + boundary + "ORDER BY e.task_key,e.revision LIMIT %s", parameters
                ).fetchall()
                if any(rev != 1 or not isinstance(payload, dict) for _,rev,payload in rows):
                    raise LedgerUnavailable("Invalid shared event revision")
                return [{"task_key":key,"payload":payload} for key,_,payload in rows]
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not read pending knowledge events") from None

    def scoped_patch_reviews(self, base_sha, path, target, *, limit):
        """Read existing immutable review receipts for one exact patch scope."""
        self._check_environment()
        try:
            with self._ledger._connect() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self._ledger._timeouts(conn)
                return conn.execute(
                    "SELECT task_key,revision,payload "
                    "FROM hdvia_knowledge.task_checkpoint_revision "
                    "WHERE task_key LIKE 'qa:scoped-patch:%%' AND payload->>'base_sha'=%s "
                    "AND payload->>'path'=%s AND payload->>'target'=%s "
                    "ORDER BY task_key,revision LIMIT %s", (base_sha,path,target,limit)
                ).fetchall()
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not read scoped patch reviews") from None

    def research_tasks(self, limit=5000):
        """QA-only current task index; reject overflow rather than hide work."""
        self._check_environment()
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise ValueError("Invalid research task inventory limit")
        try:
            with self._ledger._connect() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self._ledger._timeouts(conn)
                rows = conn.execute(
                    "SELECT DISTINCT ON (task_key) task_key,revision,payload "
                    "FROM hdvia_knowledge.task_checkpoint_revision "
                    "WHERE task_key LIKE 'research-task:%%' "
                    "ORDER BY task_key,revision DESC LIMIT %s", (limit + 1,)
                ).fetchall()
                if len(rows) > limit:
                    raise LedgerUnavailable("Shared task inventory exceeds QA limit")
                if any(type(rev) is not int or rev < 1 or not isinstance(payload, dict)
                       for _,rev,payload in rows):
                    raise LedgerUnavailable("Invalid shared task inventory")
                return [{"task_key":key,"revision":rev,"payload":payload} for key,rev,payload in rows]
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not load shared task inventory") from None

    def source_references_for_scope(self, scope, limit=20000):
        """Read one exact scope and its immutable references in a single snapshot."""
        import re
        self._check_environment()
        if not isinstance(scope,str) or not re.fullmatch(r"scope:[0-9a-f]{64}",scope):
            raise ValueError("Invalid reference scope")
        if type(limit) is not int or not 1 <= limit <= 20000:
            raise ValueError("Invalid scoped reference limit")
        try:
            with self._ledger._connect() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self._ledger._timeouts(conn)
                rows=conn.execute(
                    "SELECT l.task_key,l.revision,l.payload,r.task_key,r.revision,r.payload "
                    "FROM hdvia_knowledge.task_checkpoint_revision l "
                    "LEFT JOIN hdvia_knowledge.task_checkpoint_revision r "
                    "ON r.task_key='source-reference:' || (l.payload->>'reference_id') "
                    "WHERE l.task_key LIKE 'source-scope-link:%%' AND l.payload->>'scope'=%s "
                    "ORDER BY l.task_key,l.revision,r.revision LIMIT %s",(scope,limit+1)
                ).fetchall()
                if len(rows)>limit:
                    raise LedgerUnavailable("Scoped source inventory exceeds QA limit")
                if any(lrev!=1 or rrev!=1 or not isinstance(lp,dict) or not isinstance(rp,dict)
                       for _,lrev,lp,_,rrev,rp in rows):
                    raise LedgerUnavailable("Invalid or dangling shared source link")
                return [{"link_key":lk,"link":lp,"reference_key":rk,"reference":rp}
                        for lk,_,lp,rk,_,rp in rows]
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not read scoped shared references") from None

    def source_reference_snapshot(self, limit=20000):
        """Bounded isolated-QA metadata snapshot, not a source authorization."""
        self._check_environment()
        if type(limit) is not int or not 1 <= limit <= 20000:
            raise ValueError("Invalid source reference inventory limit")
        try:
            with self._ledger._connect() as conn:
                conn.execute("SET TRANSACTION READ ONLY")
                self._ledger._timeouts(conn)
                rows = conn.execute(
                    "SELECT task_key,revision,payload FROM hdvia_knowledge.task_checkpoint_revision "
                    "WHERE task_key LIKE 'source-reference:%%' OR task_key LIKE 'source-scope-link:%%' "
                    "ORDER BY task_key,revision LIMIT %s", (limit+1,)
                ).fetchall()
                if len(rows)>limit:
                    raise LedgerUnavailable("Shared reference inventory exceeds QA limit")
                if any(rev!=1 or not isinstance(payload,dict) for _,rev,payload in rows):
                    raise LedgerUnavailable("Invalid immutable reference inventory")
                return [{"task_key":key,"payload":payload} for key,_,payload in rows]
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not load shared reference inventory") from None

    def append(self, task_key, payload, *, expected_revision):
        from psycopg.types.json import Jsonb
        self._check_environment()
        task_key = self._key(task_key)
        if type(expected_revision) is not int or not 0 <= expected_revision < 2147483647:
            raise ValueError("Invalid expected revision")
        if not isinstance(payload, dict):
            raise ValueError("Invalid checkpoint payload")
        # Reject non-finite data before reaching the database.
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode("utf8")) > 262144:
            raise ValueError("Checkpoint payload exceeds limit")
        try:
            with self._ledger._connect() as conn:
                self._ledger._timeouts(conn)
                status = conn.execute(
                    "SELECT hdvia_knowledge.append_task_checkpoint(%s,%s,%s)",
                    (task_key, expected_revision, Jsonb(payload)),
                ).fetchone()[0]
                if status not in {"STAGED", "ALREADY_CURRENT", "STALE_REVISION"}:
                    raise LedgerUnavailable("Unexpected task checkpoint status")
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not confirm task checkpoint write") from None
        # No success acknowledgement before the transaction commits.
        return "COMMITTED" if status == "STAGED" else status

    @contextmanager
    def checkpoint_transition_transaction(self, catalog_key):
        """Fence checkpoint writes for the one-time QA migration.

        The existing migration owner must already have table lock privileges.
        Normal workers keep their existing append-only role.
        """
        if os.environ.get("VERCEL_ENV") != "qa" or os.environ.get("HDVIA_AUTOMATION_STOP") != "1":
            raise LedgerUnavailable("Stopped isolated QA required")
        key = self._key("catalog-execution:" + catalog_key)
        try:
            with self._ledger._connect() as conn:
                self._ledger._timeouts(conn)
                if conn.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (key,)
                ).fetchone()[0] is not True:
                    raise LedgerUnavailable("Catalog is busy")
                conn.execute("LOCK TABLE hdvia_knowledge.task_checkpoint_revision "
                             "IN SHARE ROW EXCLUSIVE MODE NOWAIT")
                yield _CheckpointTransition(conn)
        except self._ledger._driver.Error:
            raise LedgerUnavailable("Could not confirm checkpoint transition") from None


class _CheckpointTransition:
    def __init__(self, conn):
        self.conn = conn

    def payload_digest(self, key, revision):
        from hashlib import sha256
        row = self.conn.execute(
            "SELECT payload::text FROM hdvia_knowledge.task_checkpoint_revision "
            "WHERE task_key=%s AND revision=%s", (key, revision)
        ).fetchone()
        return sha256(row[0].encode("utf8")).hexdigest() if row else None

    def history(self, key, limit):
        rows = self.conn.execute(
            "SELECT revision,payload FROM hdvia_knowledge.task_checkpoint_revision "
            "WHERE task_key=%s ORDER BY revision LIMIT %s", (key, limit + 1)
        ).fetchall()
        if len(rows) > limit:
            raise LedgerUnavailable("Historical checkpoint limit exceeded")
        return [{"task_key": key, "revision": rev, "payload": payload} for rev, payload in rows]

    def stage(self, key, payload, revision):
        from psycopg.types.json import Jsonb
        status = self.conn.execute(
            "SELECT hdvia_knowledge.append_task_checkpoint(%s,%s,%s)",
            (key, revision, Jsonb(payload))
        ).fetchone()[0]
        if status != "STAGED":
            raise LedgerUnavailable("Stale checkpoint transition")
