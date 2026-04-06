import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "robosmith.db")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            INSERT OR IGNORE INTO settings (key, value) VALUES ('show_gazebo', 'false');
            INSERT OR IGNORE INTO settings (key, value) VALUES ('show_rviz', 'false');
            INSERT OR IGNORE INTO settings (key, value) VALUES ('ground_truth', 'true');
        """)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS runs (
                id           TEXT PRIMARY KEY,
                created_at   TEXT NOT NULL,
                triggered_by TEXT NOT NULL DEFAULT 'anonymous',
                status       TEXT NOT NULL DEFAULT 'pending',
                policy       TEXT NOT NULL,
                git_hash     TEXT,
                git_branch   TEXT,
                note         TEXT,
                total_score  REAL,
                results_dir  TEXT,
                engine_cmd   TEXT,
                policy_cmd   TEXT
            );

            CREATE TABLE IF NOT EXISTS run_params (
                run_id  TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                key     TEXT NOT NULL,
                value   TEXT NOT NULL,
                PRIMARY KEY (run_id, key)
            );

            CREATE TABLE IF NOT EXISTS run_metrics (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id     TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                trial      TEXT NOT NULL,
                tier       TEXT NOT NULL,
                score      REAL,
                message    TEXT,
                categories TEXT
            );

            CREATE TABLE IF NOT EXISTS run_logs (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id  TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                source  TEXT NOT NULL,
                ts      TEXT NOT NULL,
                line    TEXT NOT NULL
            );
        """)
        conn.executescript("""
            -- Reset any runs that were left in-flight when the server last stopped
            UPDATE runs SET status='failed' WHERE status IN ('running', 'pending');
        """)
