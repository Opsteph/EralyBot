import sqlite3
from datetime import datetime
from pathlib import Path


class Database:
    def __init__(self, path: str):
        self.path = Path(path)

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    async def initialize(self):
        with self.connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS results (
                    message_id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    username TEXT NOT NULL,
                    channel_id INTEGER NOT NULL,
                    game_number INTEGER NOT NULL,
                    year INTEGER,
                    score INTEGER NOT NULL,
                    max_score INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_results_created_at
                ON results(created_at)
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)

    async def insert_result(self, **data):
        with self.connect() as conn:
            cursor = conn.execute("""
                INSERT OR IGNORE INTO results
                (message_id, user_id, username, channel_id, game_number,
                 year, score, max_score, created_at)
                VALUES
                (:message_id, :user_id, :username, :channel_id, :game_number,
                 :year, :score, :max_score, :created_at)
            """, data)
            return cursor.rowcount == 1

    async def leaderboard(self, start=None, end=None):
        where = []
        params = []
        if start is not None:
            where.append("r.created_at >= ?")
            params.append(start.isoformat())
        if end is not None:
            where.append("r.created_at < ?")
            params.append(end.isoformat())

        clause = ("WHERE " + " AND ".join(where)) if where else ""
        query = f"""
            SELECT r.user_id,
                   (SELECT r2.username FROM results r2
                    WHERE r2.user_id = r.user_id
                    ORDER BY r2.created_at DESC LIMIT 1) AS username,
                   SUM(r.score) AS total,
                   COUNT(*) AS submissions
            FROM results r
            {clause}
            GROUP BY r.user_id
            ORDER BY total DESC, username COLLATE NOCASE ASC
        """
        with self.connect() as conn:
            return conn.execute(query, params).fetchall()

    async def get_setting(self, key):
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else None

    async def set_setting(self, key, value):
        with self.connect() as conn:
            conn.execute("""
                INSERT INTO settings(key, value) VALUES(?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, (key, value))
