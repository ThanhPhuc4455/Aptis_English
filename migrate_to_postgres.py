"""Migrate existing data from local SQLite (aptis.db) to PostgreSQL (DATABASE_URL).
Usage (PowerShell):
  $env:DATABASE_URL="postgresql://aptis:aptis_local_password@localhost:5432/aptis"
  .venv\Scripts\python migrate_to_postgres.py
"""
import os
import sqlite3
from dotenv import load_dotenv

load_dotenv()

SQLITE_PATH = os.getenv("DB_PATH", "aptis.db")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]

if not DATABASE_URL.startswith("postgresql://"):
    raise SystemExit("Thiếu biến môi trường DATABASE_URL (postgresql://...).")

if not os.path.exists(SQLITE_PATH):
    raise SystemExit(f"Không tìm thấy file SQLite: {SQLITE_PATH}")

import main  # noqa: E402  (auto-creates all tables on PostgreSQL)
import psycopg  # noqa: E402

TABLES = [
    ("users", ["name", "pw", "role"], None, "name"),
    ("lessons", ["id", "topic", "sentences", "approved"], "id", "id"),
    ("results", ["id", "user", "lesson", "score", "total", "at"], "id", "id"),
    ("files", ["id", "name", "stored", "skill", "part", "sha", "at"], "id", "id"),
    ("exams", ["id", "skill", "part", "topic", "data", "images", "warnings", "approved", "created_at"], "id", "id"),
    ("exam_results", ["id", "user", "exam_id", "score", "total", "answers", "at"], "id", "id"),
    ("mock_sessions", ["id", "user", "config", "started_at", "submitted_at", "score", "total", "answers"], "id", "id"),
    ("study_progress", ["user", "kind", "item_id", "status", "updated_at"], None, '"user", kind, item_id'),
    ("study_notes", ["id", "user", "kind", "item_id", "text", "translation", "note", "color", "at"], "id", "id"),
]

src = sqlite3.connect(SQLITE_PATH)
src.row_factory = sqlite3.Row

existing_tables = {
    r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
}

with psycopg.connect(DATABASE_URL) as dst:
    with dst.cursor() as cur:
        for table, cols, seq_col, conflict_cols in TABLES:
            if table not in existing_tables:
                print(f"[SKIP] {table} (chưa có trong SQLite)")
                continue
            rows = src.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
            if not rows:
                print(f"[EMPTY] {table} (0 dòng)")
                continue
            placeholders = ", ".join(["%s"] * len(cols))
            quoted_cols = ", ".join(f'"{c}"' for c in cols)
            sql = f"INSERT INTO {table} ({quoted_cols}) VALUES ({placeholders}) ON CONFLICT ({conflict_cols}) DO NOTHING"
            for row in rows:
                cur.execute(sql, tuple(row[c] for c in cols))
            if seq_col:
                cur.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}', '{seq_col}'), "
                    f"COALESCE((SELECT MAX({seq_col}) FROM {table}), 1), true)"
                )
            print(f"[OK] {table}: đã chuyển {len(rows)} dòng")

src.close()
print("Hoàn tất migrate từ SQLite sang PostgreSQL!")
