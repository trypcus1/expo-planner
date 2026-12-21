"""
Миграция БД V1 -> V2 (идемпотентная).
- Создаёт резервную копию принятой базы V1 (один раз).
- Применяет 002_v2.sql (новые таблицы и индексы).
- Добавляет новые колонки в существующие таблицы, если их ещё нет.
- Заполняет новые поля значениями по умолчанию для старых записей.
"""

import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from api.db import DB_PATH as APP_DB_PATH

BASE_DIR = Path(__file__).resolve().parent
BACKUP_DIR = BASE_DIR / "backups"
BACKUP_FILE = BACKUP_DIR / "expo_v1_backup.db"
V2_SQL = BASE_DIR / "migrations" / "002_v2.sql"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def backup_v1_if_needed(db_path: Path) -> Path | None:
    if not db_path.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not BACKUP_FILE.exists():
        shutil.copy2(db_path, BACKUP_FILE)
    return BACKUP_FILE


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r[1] for r in rows}


def _add_column_if_missing(conn: sqlite3.Connection, table: str, column: str, ddl: str):
    if column not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def apply_v2_migration(db_path: Path | str | None = None, skip_backup: bool = False) -> dict:
    path = Path(db_path) if db_path else Path(APP_DB_PATH)
    backup_created = None
    if not skip_backup and path.exists():
        backup_created = backup_v1_if_needed(path)

    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        if V2_SQL.exists():
            conn.executescript(V2_SQL.read_text(encoding="utf-8"))

        # Новые колонки в grid_revision (Ф-05, Ф-06)
        _add_column_if_missing(conn, "grid_revision", "parent_revision_id", "INTEGER REFERENCES grid_revision(id)")
        _add_column_if_missing(conn, "grid_revision", "base_capacity", "INTEGER")
        _add_column_if_missing(conn, "grid_revision", "rotated_capacity", "INTEGER")
        _add_column_if_missing(conn, "grid_revision", "stand_width_m_snapshot", "INTEGER")
        _add_column_if_missing(conn, "grid_revision", "stand_depth_m_snapshot", "INTEGER")

        # Новые колонки в assignment (связь с делом и признак потери при V2)
        _add_column_if_missing(conn, "assignment", "case_id", "INTEGER REFERENCES case_record(id)")
        _add_column_if_missing(conn, "assignment", "pinned", "INTEGER NOT NULL DEFAULT 1")

        # Новые колонки в case_record (отложенная отправка в A V2)
        _add_column_if_missing(conn, "case_record", "is_deferred", "INTEGER NOT NULL DEFAULT 0")
        _add_column_if_missing(conn, "case_record", "scheduled_for", "TEXT")

        # Явные значения для старых записей
        conn.execute(
            "UPDATE grid_revision SET base_capacity = capacity WHERE base_capacity IS NULL"
        )
        conn.execute(
            "UPDATE grid_revision SET rotated_capacity = capacity WHERE rotated_capacity IS NULL"
        )
        conn.execute(
            "UPDATE case_record SET is_deferred = 0 WHERE is_deferred IS NULL"
        )
        conn.execute(
            "UPDATE assignment SET pinned = 1 WHERE pinned IS NULL"
        )
        # Привязываем старые назначения к делу, если в new_state_json есть case_id
        conn.execute(
            """UPDATE assignment
               SET case_id = (
                   SELECT cr.id FROM case_record cr
                   WHERE cr.exhibitor_id = assignment.exhibitor_id
                     AND cr.zone_id = (SELECT z.id FROM grid_revision gr
                                       JOIN zone z ON z.id = gr.zone_id
                                       WHERE gr.id = assignment.grid_revision_id)
                   ORDER BY cr.id DESC LIMIT 1
               )
               WHERE case_id IS NULL AND status = 'active'"""
        )

        conn.execute(
            """INSERT OR IGNORE INTO schema_migrations (version, applied_at, note)
               VALUES ('002_v2', ?, 'Миграция V1 -> V2: ориентации, блокировки, отложенная отправка, отборы')""",
            (now_iso(),),
        )
        conn.commit()
        return {
            "db_path": str(path),
            "backup_file": str(backup_created) if backup_created else None,
            "migration_version": "002_v2",
            "applied": True,
        }
    finally:
        conn.close()


if __name__ == "__main__":
    res = apply_v2_migration()
    print("Миграция V2 завершена:", res)