"""Application schema and static configuration for SQLite and the owner tool."""
from db_migrations import apply_migrations


def create_web_schema(c, *, now):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,phone TEXT NOT NULL DEFAULT '',email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL DEFAULT '',role TEXT NOT NULL DEFAULT 'USER',trust_level TEXT NOT NULL DEFAULT 'L1',status TEXT NOT NULL DEFAULT 'ACTIVE',created_at TEXT NOT NULL,session_version INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS account_tombstones(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,original_name TEXT NOT NULL,original_phone TEXT NOT NULL DEFAULT '',original_email TEXT NOT NULL,original_role TEXT NOT NULL,original_status TEXT NOT NULL,original_profile_json TEXT NOT NULL DEFAULT '{}',social_identities_json TEXT NOT NULL DEFAULT '[]',deletion_type TEXT NOT NULL,permanent_ban INTEGER NOT NULL DEFAULT 0,deleted_at TEXT NOT NULL,deleted_by INTEGER);
    CREATE TABLE IF NOT EXISTS account_events(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,action TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS social_accounts(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,provider TEXT NOT NULL,provider_user_id TEXT NOT NULL,provider_email TEXT,created_at TEXT NOT NULL,last_login_at TEXT NOT NULL,UNIQUE(provider,provider_user_id),FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS guide_applications(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,card_number TEXT NOT NULL,card_type TEXT NOT NULL,card_image TEXT NOT NULL,area TEXT,languages TEXT,status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',admin_note TEXT,reviewed_by INTEGER,reviewed_at TEXT,created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS partner_applications(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,account_type TEXT NOT NULL,organization_name TEXT NOT NULL,contact_name TEXT NOT NULL,phone TEXT NOT NULL DEFAULT '',area TEXT NOT NULL DEFAULT '',details TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',admin_note TEXT,reviewed_by INTEGER,reviewed_at TEXT,created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY AUTOINCREMENT,actor_id INTEGER,action TEXT NOT NULL,target_type TEXT,target_id INTEGER,detail TEXT,ip TEXT,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,category TEXT NOT NULL,title TEXT NOT NULL,message TEXT NOT NULL,link TEXT NOT NULL DEFAULT '/profile',is_read INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS journeys(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,itinerary TEXT NOT NULL,result_json TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS journey_feedback(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,journey_id INTEGER,score INTEGER NOT NULL,comment TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id),FOREIGN KEY(journey_id) REFERENCES journeys(id));
    CREATE TABLE IF NOT EXISTS knowledge_posts(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,content TEXT NOT NULL,place TEXT,status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',created_at TEXT NOT NULL,updated_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS warehouse_records(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,payload_json TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'DRAFT',created_by INTEGER NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,FOREIGN KEY(created_by) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS user_identity_profiles(user_id INTEGER PRIMARY KEY,account_type TEXT NOT NULL DEFAULT 'TRAVELER',verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',verified_at TEXT,verified_by INTEGER,note TEXT NOT NULL DEFAULT '',FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS user_profile_metadata(user_id INTEGER PRIMARY KEY,area TEXT NOT NULL DEFAULT '',languages TEXT NOT NULL DEFAULT '',specialties TEXT NOT NULL DEFAULT '',experience_years TEXT NOT NULL DEFAULT '',markets TEXT NOT NULL DEFAULT '',profile_completion INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS role_permissions(role TEXT NOT NULL,permission TEXT NOT NULL,can_view INTEGER NOT NULL DEFAULT 0,can_rate INTEGER NOT NULL DEFAULT 0,can_publish INTEGER NOT NULL DEFAULT 0,can_approve INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(role,permission));
    CREATE TABLE IF NOT EXISTS knowledge_policies(post_id INTEGER PRIMARY KEY,visibility TEXT NOT NULL DEFAULT 'PUBLIC',allow_ai INTEGER NOT NULL DEFAULT 0,allow_community INTEGER NOT NULL DEFAULT 1,moderation_note TEXT NOT NULL DEFAULT '',updated_by INTEGER,updated_at TEXT,FOREIGN KEY(post_id) REFERENCES knowledge_posts(id));
    CREATE TABLE IF NOT EXISTS knowledge_update_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,question TEXT NOT NULL,place TEXT,domain TEXT,status TEXT NOT NULL DEFAULT 'PENDING',attempts INTEGER NOT NULL DEFAULT 0,last_error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS knowledge_candidates(id INTEGER PRIMARY KEY AUTOINCREMENT,job_id INTEGER,question TEXT NOT NULL,place TEXT,domain TEXT,payload_json TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'CANDIDATE',created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(job_id),FOREIGN KEY(job_id) REFERENCES knowledge_update_jobs(id));
    CREATE TABLE IF NOT EXISTS weather_watch_points(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,admin_json TEXT NOT NULL DEFAULT '{}',latest_weather_json TEXT NOT NULL DEFAULT '[]',last_checked_at TEXT,active INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(name,lat,lon));
    CREATE TABLE IF NOT EXISTS api_keys(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,key_hash TEXT UNIQUE NOT NULL,owner_id INTEGER NOT NULL,status TEXT NOT NULL DEFAULT 'ACTIVE',created_at TEXT NOT NULL,last_used_at TEXT,FOREIGN KEY(owner_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS auth_attempts(id INTEGER PRIMARY KEY AUTOINCREMENT,identity TEXT NOT NULL,ip TEXT NOT NULL,success INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL);
    """)
    if c.backend == "sqlite":
        c.execute("BEGIN IMMEDIATE")
    apply_migrations(c, now=now)
    c.execute("CREATE INDEX IF NOT EXISTS idx_auth_attempts_identity_ip_time ON auth_attempts(identity,ip,created_at)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_notifications_user_read ON notifications(user_id,is_read,id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_audit_logs_target ON audit_logs(target_type,target_id,id)")


def backfill_identity_profiles(c):
    default_roles = {
        "USER": ("TRAVELER", "UNVERIFIED"), "GUIDE": ("GUIDE", "VERIFIED"),
        "PARTNER": ("PARTNER", "VERIFIED"), "ADMIN": ("ADMIN", "VERIFIED"), "SUPER_ADMIN": ("SUPER_ADMIN", "VERIFIED"),
    }
    missing_profiles = []
    for row in c.execute("SELECT u.id,u.role FROM users u WHERE NOT EXISTS (SELECT 1 FROM user_identity_profiles p WHERE p.user_id=u.id)").fetchall():
        uid, role = row["id"], row["role"]
        at, vs = default_roles.get(role, ("TRAVELER", "UNVERIFIED"))
        missing_profiles.append((uid, at, vs))
    if missing_profiles:
        c.executemany("INSERT OR IGNORE INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(?,?,?)", missing_profiles)


def seed_role_permissions(c):
    matrix = {
        "USER": [("Hồ sơ",1,1,0,0),("Hành trình AI",1,1,0,0),("Kho kinh nghiệm",1,1,1,0)],
        "GUIDE": [("Hồ sơ",1,1,0,0),("Hành trình AI",1,1,0,0),("Kho kinh nghiệm",1,1,1,0)],
        "PARTNER": [("Hồ sơ",1,1,0,0),("Hành trình AI",1,1,0,0),("Kho kinh nghiệm",1,1,1,0)],
        "ADMIN": [("Tất cả",1,1,1,1)], "SUPER_ADMIN": [("Tất cả",1,1,1,1)]
    }
    c.executemany("INSERT OR IGNORE INTO role_permissions(role,permission,can_view,can_rate,can_publish,can_approve) VALUES(?,?,?,?,?,?)",
                  [(role, perm, view, rate, publish, approve) for role, items in matrix.items() for perm, view, rate, publish, approve in items])
