-- 002_v2.sql
-- Обновление схемы V1 -> V2 (идемпотентные добавления объектов)

CREATE TABLE IF NOT EXISTS schema_migrations (
    version    TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL,
    note       TEXT
);

-- Ручные блокировки ячеек (проходы), Ф-07
CREATE TABLE IF NOT EXISTS cell_block (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    grid_revision_id INTEGER NOT NULL REFERENCES grid_revision(id),
    row_no           INTEGER NOT NULL CHECK (row_no > 0),
    col_no           INTEGER NOT NULL CHECK (col_no > 0),
    reason           TEXT    NOT NULL,
    created_by       TEXT    NOT NULL,
    created_at       TEXT    NOT NULL,
    UNIQUE (grid_revision_id, row_no, col_no)
);

CREATE INDEX IF NOT EXISTS idx_cell_block_grid ON cell_block (grid_revision_id);

-- Сохранённые отборы для сводки и выгрузки report.csv (Ф-09)
CREATE TABLE IF NOT EXISTS saved_filter (
    code        TEXT PRIMARY KEY,
    profile     TEXT NOT NULL,
    filter_json TEXT NOT NULL,
    created_at  TEXT NOT NULL
);