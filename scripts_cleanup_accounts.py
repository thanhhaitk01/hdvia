"""One-time production account cleanup for HDVIA.

Keeps exactly one configured administrator (HDVIA_ADMIN_EMAIL) and removes all
other user accounts and their account-owned records. Run once after deployment
with the same environment variables used by HDVIA. It is intentionally not
called from app startup so future deployments cannot accidentally wipe users.
"""
import os, sqlite3, argparse

DB=os.path.join('/tmp','hdvia','data','hdvia.db')

DEPENDENT_TABLES = [
    ("social_accounts", "user_id"),
    ("guide_applications", "user_id"),
    ("journeys", "user_id"),
    ("journey_feedback", "user_id"),
    ("knowledge_posts", "user_id"),
    ("user_identity_profiles", "user_id"),
    ("api_keys", "owner_id"),
]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db", default=DB)
    p.add_argument("--admin-email", default=os.environ.get("HDVIA_ADMIN_EMAIL", "").strip().lower())
    p.add_argument("--yes", action="store_true")
    a=p.parse_args()
    if not a.admin_email:
        raise SystemExit("Thiếu HDVIA_ADMIN_EMAIL: phải xác định chính xác tài khoản quản trị cần giữ lại.")
    if not a.yes:
        raise SystemExit("Không xoá tài khoản nếu chưa truyền --yes.")
    c=sqlite3.connect(a.db)
    c.row_factory=sqlite3.Row
    admin=c.execute("SELECT id FROM users WHERE lower(email)=?", (a.admin_email.lower(),)).fetchone()
    if not admin:
        raise SystemExit("Không tìm thấy tài khoản quản trị. Không thực hiện xoá.")
    admin_id=int(admin[0])
    c.execute("UPDATE users SET role='SUPER_ADMIN', trust_level='L4', status='ACTIVE' WHERE id=?", (admin_id,))
    ids=[int(r[0]) for r in c.execute("SELECT id FROM users WHERE id<>?", (admin_id,)).fetchall()]
    for uid in ids:
        for table,col in DEPENDENT_TABLES:
            c.execute(f"DELETE FROM {table} WHERE {col}=?", (uid,))
        c.execute("UPDATE audit_logs SET actor_id=NULL WHERE actor_id=?", (uid,))
        c.execute("DELETE FROM users WHERE id=?", (uid,))
    c.commit()
    remaining=c.execute("SELECT id,email,role,status FROM users ORDER BY id").fetchall()
    print(f"ADMIN_KEPT={admin_id} EMAIL={a.admin_email}")
    print(f"REMOVED={len(ids)}")
    print(f"REMAINING={len(remaining)}")
    for r in remaining: print(dict(r))
    c.close()

if __name__ == "__main__": main()
