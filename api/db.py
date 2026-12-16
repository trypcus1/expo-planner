import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "expo.db"
INIT_SQL = BASE_DIR / "migrations" / "001_init.sql"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db_if_needed() -> None:
    if not DB_PATH.exists():
        conn = get_connection()
        try:
            conn.executescript(INIT_SQL.read_text(encoding="utf-8"))
            conn.commit()
        finally:
            conn.close()