import os, re, sqlite3
from contextlib import contextmanager

class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return dict.__getitem__(self, key)

class CursorWrap:
    def __init__(self, cur, backend): self.cur, self.backend = cur, backend
    @property
    def lastrowid(self):
        if self.backend == 'sqlite': return self.cur.lastrowid
        return getattr(self, '_lastrowid', None)
    def fetchone(self):
        r=self.cur.fetchone(); return self._row(r)
    def fetchall(self): return [self._row(r) for r in self.cur.fetchall()]
    def _row(self, r):
        if r is None: return None
        if self.backend == 'sqlite': return r
        return Row({d.name: v for d,v in zip(self.cur.description, r)})

class PersistentConnection:
    def __init__(self, url, backend=None):
        self.url=url
        self.backend=backend or ('sqlite' if not url else 'postgres')
        if self.backend=='sqlite':
            self.raw=sqlite3.connect(url); self.raw.row_factory=sqlite3.Row
        else:
            import psycopg
            self.raw=psycopg.connect(url)
    def _sql(self, sql):
        if self.backend=='sqlite': return sql
        sql=re.sub(r'INSERT\s+OR\s+IGNORE', 'INSERT', sql, flags=re.I)
        sql=sql.replace('?', '%s')
        sql=re.sub(r'\bAUTOINCREMENT\b','',sql,flags=re.I)
        sql=re.sub(r'\bINTEGER\s+PRIMARY\s+KEY\b','BIGSERIAL PRIMARY KEY',sql,flags=re.I)
        # SQLite's PRAGMA table_info is used only for migration checks.
        m=re.match(r'\s*PRAGMA\s+table_info\(([^)]+)\)\s*$', sql, flags=re.I)
        if m:
            table=m.group(1).strip().strip('"')
            return "SELECT ordinal_position AS cid, column_name AS name, data_type AS type, 0 AS notnull, column_default AS dflt_value, 0 AS pk FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='"+table+"' ORDER BY ordinal_position"
        # INSERT OR IGNORE became INSERT; add conflict suppression when the
        # original statement had no explicit conflict clause.
        if sql.startswith('INSERT ') and 'ON CONFLICT' not in sql.upper():
            sql += ' ON CONFLICT DO NOTHING'
        return sql
    def execute(self, sql, params=()):
        sql2=self._sql(sql)
        cur=self.raw.cursor()
        # PostgreSQL needs RETURNING id only for tables whose primary key is
        # the conventional auto-generated id. Identity/profile tables use
        # another primary key (for example user_id), so RETURNING id would fail.
        id_tables = {
            'users', 'account_tombstones', 'account_events', 'social_accounts',
            'guide_applications', 'partner_applications', 'audit_logs',
            'notifications', 'journeys', 'journey_feedback', 'knowledge_posts',
            'warehouse_records', 'knowledge_update_jobs', 'knowledge_candidates',
            'weather_watch_points', 'api_keys', 'auth_attempts'
        }
        insert_match = re.match(r'\s*INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(', sql2, re.I)
        table_name = insert_match.group(1).lower() if insert_match else ''
        needs_id = (
            self.backend == 'postgres'
            and table_name in id_tables
            and 'RETURNING' not in sql2.upper()
        )
        if needs_id:
            sql2 += ' RETURNING id'
        cur.execute(sql2, params)
        w=CursorWrap(cur,self.backend)
        if needs_id:
            r=cur.fetchone()
            w._lastrowid = r[0] if r else None
        return w
    def executescript(self, script):
        if self.backend=='sqlite':
            self.raw.executescript(script); return
        for stmt in re.split(r';\s*(?:\n|$)', script):
            stmt=stmt.strip()
            if stmt: self.execute(stmt)
    def commit(self): self.raw.commit()
    def rollback(self): self.raw.rollback()
    def close(self): self.raw.close()


def database_url():
    # Prefer the database provisioned by the Vercel Neon integration. This
    # prevents a legacy DATABASE_URL from masking the newly connected Neon
    # PostgreSQL instance during production authentication and identity flows.
    return (os.environ.get('NEON_DATABASE_URL') or
            os.environ.get('NEON_POSTGRES_URL') or
            os.environ.get('NEON_DATABASE_URL_UNPOOLED') or
            os.environ.get('DATABASE_URL') or
            os.environ.get('POSTGRES_URL') or
            os.environ.get('POSTGRES_PRISMA_URL') or
            os.environ.get('SUPABASE_DB_URL') or '').strip()

def connect(default_sqlite_path):
    url=database_url()
    if url:
        return PersistentConnection(url)
    return PersistentConnection(default_sqlite_path, backend='sqlite')
