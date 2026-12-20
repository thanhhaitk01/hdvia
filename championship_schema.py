"""Owner-managed Championship tables shared with the isolated SQLite app."""


def create_schema(c, *, launch_at):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS championship_settings (
      setting_key TEXT PRIMARY KEY,
      setting_value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS championship_questions (
      id TEXT PRIMARY KEY,
      topic TEXT NOT NULL,
      difficulty TEXT NOT NULL,
      question TEXT NOT NULL,
      options_json TEXT NOT NULL,
      correct_index INTEGER NOT NULL,
      explanation TEXT NOT NULL,
      source_url TEXT NOT NULL,
      verified INTEGER NOT NULL DEFAULT 0,
      active INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS championship_attempts (
      id TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL,
      week_key TEXT NOT NULL,
      started_at TEXT NOT NULL,
      deadline_at TEXT NOT NULL,
      question_ids_json TEXT NOT NULL,
      answers_json TEXT NOT NULL DEFAULT '{}',
      status TEXT NOT NULL DEFAULT 'IN_PROGRESS',
      score INTEGER NOT NULL DEFAULT 0,
      correct_count INTEGER NOT NULL DEFAULT 0,
      elapsed_seconds INTEGER NOT NULL DEFAULT 0,
      UNIQUE(user_id, week_key)
    );
    CREATE INDEX IF NOT EXISTS idx_championship_attempt_week
      ON championship_attempts(week_key, status, score);
    CREATE TABLE IF NOT EXISTS championship_question_usage (question_id TEXT PRIMARY KEY, used_week TEXT NOT NULL, used_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS championship_question_candidates (
      id TEXT PRIMARY KEY,
      topic TEXT NOT NULL,
      difficulty TEXT NOT NULL,
      question TEXT NOT NULL,
      options_json TEXT NOT NULL,
      correct_index INTEGER NOT NULL,
      explanation TEXT NOT NULL,
      source_url TEXT NOT NULL,
      source_excerpt TEXT NOT NULL DEFAULT '',
      source_updated_at TEXT NOT NULL DEFAULT '',
      source_ref TEXT NOT NULL DEFAULT '',
      qa_json TEXT NOT NULL DEFAULT '{}',
      batch_id TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'PENDING',
      version INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS championship_question_candidate_versions (
      id TEXT PRIMARY KEY,
      candidate_id TEXT NOT NULL,
      version INTEGER NOT NULL,
      snapshot_json TEXT NOT NULL,
      editor_id INTEGER NOT NULL,
      reason TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      UNIQUE(candidate_id, version)
    );
    CREATE INDEX IF NOT EXISTS idx_championship_candidates_status
      ON championship_question_candidates(status, created_at);
    CREATE TABLE IF NOT EXISTS championship_question_review_audit (
      id TEXT PRIMARY KEY,
      candidate_id TEXT NOT NULL,
      reviewer_id INTEGER NOT NULL,
      decision TEXT NOT NULL,
      reason TEXT NOT NULL DEFAULT '',
      official_question_id TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_championship_question_review_candidate
      ON championship_question_review_audit(candidate_id, created_at);
    CREATE INDEX IF NOT EXISTS idx_championship_questions_pool
      ON championship_questions(active, verified, difficulty);
    """)
    # Safe additive migration for databases created before candidate versioning.
    candidate_columns = {
        row["name"] for row in c.execute("PRAGMA table_info(championship_question_candidates)").fetchall()
    }
    if "version" not in candidate_columns:
        c.execute(
            "ALTER TABLE championship_question_candidates ADD COLUMN version INTEGER NOT NULL DEFAULT 1"
        )
    c.execute(
        "INSERT OR IGNORE INTO championship_settings(setting_key,setting_value) VALUES(?,?)",
        ("launch_at", launch_at),
    )
