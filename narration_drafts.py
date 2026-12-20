"""Private narration versions with ownership and retry-safe writes."""

from datetime import datetime, timezone
from uuid import UUID


def create_schema(connection):
    connection.execute(
        "CREATE TABLE IF NOT EXISTS narration_drafts("
        "user_id BIGINT NOT NULL REFERENCES users(id), draft_id TEXT NOT NULL, "
        "version_id TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, "
        "created_at TEXT NOT NULL, PRIMARY KEY(user_id, draft_id, version_id))"
    )


def valid_id(value):
    if not isinstance(value, str) or len(value) != 36:
        return False
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def list_versions(connection, user_id, draft_id=None):
    sql = "SELECT draft_id, version_id, title, created_at"
    if draft_id:
        sql += ", body"
    sql += " FROM narration_drafts WHERE user_id=?"
    args = [user_id]
    if draft_id:
        sql += " AND draft_id=?"
        args.append(draft_id)
    else:
        sql += (" AND NOT EXISTS (SELECT 1 FROM narration_drafts newer "
                "WHERE newer.user_id=narration_drafts.user_id AND newer.draft_id=narration_drafts.draft_id "
                "AND (newer.created_at, newer.version_id) > (narration_drafts.created_at, narration_drafts.version_id))")
    return connection.execute(sql + " ORDER BY created_at DESC, version_id DESC LIMIT 100", args).fetchall()


def save_version(connection, user_id, session_version, payload):
    if not isinstance(payload, dict):
        raise ValueError("invalid draft")
    draft_id, version_id = payload.get("draft_id"), payload.get("version_id")
    title, body = payload.get("title"), payload.get("body")
    if (not valid_id(draft_id) or not valid_id(version_id) or not isinstance(title, str)
            or not title.strip() or len(title) > 250 or not isinstance(body, str)
            or not body.strip() or len(body) > 50000 or "\x00" in title or "\x00" in body):
        raise ValueError("invalid draft")
    postgres = getattr(connection, "backend", "sqlite") == "postgres"
    if not postgres:
        connection.execute("BEGIN IMMEDIATE")
    lock = " FOR UPDATE" if postgres else ""
    account = connection.execute(
        "SELECT status,session_version FROM users WHERE id=?" + lock, (user_id,),
    ).fetchone()
    if not account or account["status"] != "ACTIVE" or account["session_version"] != session_version:
        connection.rollback()
        return "UNAUTHORIZED"
    key = (user_id, draft_id, version_id)
    previous = connection.execute(
        "SELECT title,body FROM narration_drafts WHERE user_id=? AND draft_id=? AND version_id=?", key,
    ).fetchone()
    if previous:
        connection.commit()
        return "SAVED" if (previous["title"], previous["body"]) == (title, body) else "CONFLICT"
    count = connection.execute(
        "SELECT COUNT(*) FROM narration_drafts WHERE user_id=?", (user_id,),
    ).fetchone()[0]
    if count >= 250:
        connection.rollback()
        return "LIMIT"
    created_at = datetime.now(timezone.utc).isoformat()
    connection.execute(
        "INSERT INTO narration_drafts(user_id,draft_id,version_id,title,body,created_at) VALUES(?,?,?,?,?,?)",
        (*key, title, body, created_at),
    )
    connection.commit()
    return "SAVED"
