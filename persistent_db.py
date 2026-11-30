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
        # PostgreSQL needs RETURNING id only for INSERTs into tables that
        # actually expose an ``id`` column. Some HDVIA tables intentionally
        # use a different primary key (for example user_identity_profiles
        # uses user_id), so blindly appending RETURNING id crashes the whole
        # Vercel function during init_db().
        needs_id=False
        if self.backend=='postgres' and re.match(r'\s*INSERT\s+INTO\s+\w+\s*\(',sql2,re.I) and 'RETURNING' not in sql2.upper():
            m_table=re.match(r'\s*INSERT\s+INTO\s+(\w+)\s*\(',sql2,re.I)
            table=m_table.group(1) if m_table else ''
            if table:
                meta=self.raw.execute(
                    "SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s AND column_name='id' LIMIT 1",
                    (table,)
                ).fetchone()
                needs_id=bool(meta)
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
    return (os.environ.get('DATABASE_URL') or os.environ.get('POSTGRES_URL') or
            os.environ.get('POSTGRES_PRISMA_URL') or os.environ.get('NEON_DATABASE_URL') or
            os.environ.get('SUPABASE_DB_URL') or '').strip()

def connect(default_sqlite_path):
    url=database_url()
    if url:
        return PersistentConnection(url)
    return PersistentConnection(default_sqlite_path, backend='sqlite')
