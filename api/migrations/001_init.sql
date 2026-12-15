-- 001_init.sql
-- Вариант 03. Планировщик экспозиции по зонам (V1)
-- СУБД: SQLite (внешние ключи включаются на каждом подключении)

PRAGMA foreign_keys = ON;

-- 1. Выставка
CREATE TABLE exhibition (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT    NOT NULL UNIQUE,
    name          TEXT    NOT NULL,
    date_start    TEXT    NOT NULL, -- ISO 8601 YYYY-MM-DD
    date_end      TEXT    NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- 2. Зона
CREATE TABLE zone (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    exhibition_id INTEGER NOT NULL REFERENCES exhibition(id),
    code          TEXT    NOT NULL,
    width_m       INTEGER NOT NULL CHECK (width_m > 0),
    depth_m       INTEGER NOT NULL CHECK (depth_m > 0),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (exhibition_id, code) -- ключ импорта из Ф-08
);

-- 3. Тип стенда
CREATE TABLE stand_type (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT    NOT NULL UNIQUE,
    width_m       INTEGER NOT NULL CHECK (width_m > 0),
    depth_m       INTEGER NOT NULL CHECK (depth_m > 0),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- 4. Редакция сетки
CREATE TABLE grid_revision (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_id        INTEGER NOT NULL REFERENCES zone(id),
    stand_type_id  INTEGER NOT NULL REFERENCES stand_type(id),
    orientation    TEXT    NOT NULL CHECK (orientation IN ('normal', 'rotated')),
    rows_count     INTEGER NOT NULL CHECK (rows_count >= 0),
    cols_count     INTEGER NOT NULL CHECK (cols_count >= 0),
    capacity       INTEGER NOT NULL CHECK (capacity >= 0),
    revision_no    INTEGER NOT NULL DEFAULT 1,
    status         TEXT    NOT NULL DEFAULT 'draft'
                   CHECK (status IN ('draft', 'published', 'archived')),
    created_at     TEXT    NOT NULL,
    published_at   TEXT,
    UNIQUE (zone_id, revision_no)
);

-- 5. Экспонент
CREATE TABLE exhibitor (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT    NOT NULL UNIQUE,
    name          TEXT    NOT NULL,
    need_power    INTEGER NOT NULL DEFAULT 0 CHECK (need_power IN (0, 1)),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- 6. Назначение (место в сетке)
CREATE TABLE assignment (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    grid_revision_id  INTEGER NOT NULL REFERENCES grid_revision(id),
    row_no            INTEGER NOT NULL CHECK (row_no > 0),
    col_no            INTEGER NOT NULL CHECK (col_no > 0),
    exhibitor_id      INTEGER NOT NULL REFERENCES exhibitor(id),
    status            TEXT    NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'released', 'lost')),
    created_at        TEXT    NOT NULL,
    released_at       TEXT
);

-- В пределах опубликованной сетки активный адрес (ряд+колонка) уникален
CREATE UNIQUE INDEX uq_assignment_active_addr
    ON assignment (grid_revision_id, row_no, col_no)
    WHERE status = 'active';

CREATE INDEX idx_assignment_grid ON assignment (grid_revision_id);
CREATE INDEX idx_assignment_exhibitor ON assignment (exhibitor_id);

-- 7. Заявка А (дело)
CREATE TABLE case_record (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    case_code       TEXT    NOT NULL UNIQUE,
    exhibitor_id    INTEGER NOT NULL REFERENCES exhibitor(id),
    zone_id         INTEGER NOT NULL REFERENCES zone(id),
    current_version INTEGER NOT NULL DEFAULT 1,
    state           TEXT    NOT NULL DEFAULT 'draft'
                    CHECK (state IN ('draft', 'submitted', 'returned',
                                     'approved', 'published', 'mounting',
                                     'done', 'rejected')),
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

-- 8. Редакции заявки А
CREATE TABLE case_revision (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id             INTEGER NOT NULL REFERENCES case_record(id),
    version_no          INTEGER NOT NULL CHECK (version_no >= 1),
    seats_count         INTEGER NOT NULL CHECK (seats_count > 0),
    need_power          INTEGER NOT NULL CHECK (need_power IN (0, 1)),
    preferred_row       INTEGER CHECK (preferred_row IS NULL OR preferred_row > 0),
    backup_row          INTEGER CHECK (backup_row IS NULL OR backup_row > 0),
    payload_json        TEXT    NOT NULL,
    changed_fields_json TEXT,
    created_by          TEXT    NOT NULL,
    created_at          TEXT    NOT NULL,
    UNIQUE (case_id, version_no)
);

-- 9. Наряд С (основание для работы монтажника)
CREATE TABLE mount_order (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    grid_revision_id  INTEGER NOT NULL REFERENCES grid_revision(id),
    zone_id           INTEGER NOT NULL REFERENCES zone(id),
    status            TEXT    NOT NULL DEFAULT 'open'
                      CHECK (status IN ('open', 'closed')),
    created_at        TEXT    NOT NULL,
    closed_at         TEXT
);

-- 10. Решение С
CREATE TABLE mount_result (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    mount_order_id    INTEGER NOT NULL REFERENCES mount_order(id),
    grid_revision_id  INTEGER NOT NULL REFERENCES grid_revision(id),
    row_no            INTEGER NOT NULL CHECK (row_no > 0),
    col_no            INTEGER NOT NULL CHECK (col_no > 0),
    exhibitor_id      INTEGER NOT NULL REFERENCES exhibitor(id),
    decision          TEXT    NOT NULL
                      CHECK (decision IN ('confirmed', 'no_power', 'blocked')),
    comment           TEXT,
    basis_version     INTEGER NOT NULL CHECK (basis_version >= 1),
    actor             TEXT    NOT NULL,
    created_at        TEXT    NOT NULL
);

-- 11. Журнал команд (идемпотентность по commandId)
CREATE TABLE command_log (
    command_id    TEXT PRIMARY KEY,
    case_id       INTEGER REFERENCES case_record(id),
    actor         TEXT    NOT NULL,
    action        TEXT    NOT NULL,
    payload_json  TEXT    NOT NULL,
    response_json TEXT,
    status        TEXT    NOT NULL CHECK (status IN ('ok', 'error')),
    created_at    TEXT    NOT NULL
);

-- 12. Журнал событий (история значимых действий)
CREATE TABLE event_log (
    event_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at   TEXT    NOT NULL,
    actor_profile TEXT    NOT NULL,
    entity_type   TEXT    NOT NULL,
    entity_id     TEXT    NOT NULL,
    action        TEXT    NOT NULL,
    old_state_json TEXT,
    new_state_json TEXT,
    reason        TEXT,
    command_id    TEXT REFERENCES command_log(command_id)
);

CREATE INDEX idx_event_entity ON event_log (entity_type, entity_id, event_id);

-- 13. Журнал импорта CSV (Ф-08)
CREATE TABLE import_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    filename      TEXT    NOT NULL,
    actor         TEXT    NOT NULL,
    accepted_rows INTEGER NOT NULL DEFAULT 0,
    rejected_rows INTEGER NOT NULL DEFAULT 0,
    reject_reason TEXT,
    created_at    TEXT    NOT NULL
);