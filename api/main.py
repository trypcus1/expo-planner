from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import sqlite3
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.calc import calculate_capacity_v1
from api.db import get_connection, init_db_if_needed
from api.migrate_v2 import apply_v2_migration

SCHEMA_VERSION = "002_v2"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def payload_dict(model) -> dict:
    return model.model_dump() if hasattr(model, "model_dump") else model.dict()


def seed_if_empty() -> None:
    conn = get_connection()
    try:
        if conn.execute("SELECT COUNT(*) FROM exhibition").fetchone()[0] > 0:
            return
        now = now_iso()
        conn.execute(
            "INSERT INTO exhibition (code, name, date_start, date_end) VALUES (?,?,?,?)",
            ("EXPO-2026", "Выставка технологий 2026", "2026-05-01", "2026-05-07"),
        )
        conn.execute(
            "INSERT INTO zone (exhibition_id, code, width_m, depth_m) VALUES (1, 'H1', 8, 6)"
        )
        conn.execute(
            "INSERT INTO stand_type (code, width_m, depth_m) VALUES ('STD-3x2', 3, 2)"
        )
        conn.execute(
            """INSERT INTO grid_revision
               (zone_id, stand_type_id, orientation, rows_count, cols_count, capacity,
                revision_no, status, created_at, published_at)
               VALUES (1, 1, 'normal', 3, 2, 6, 1, 'published', ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO grid_revision
               (zone_id, stand_type_id, orientation, rows_count, cols_count, capacity,
                revision_no, status, created_at, published_at)
               VALUES (1, 1, 'normal', 2, 2, 4, 0, 'archived', ?, ?)""",
            (now, now),
        )
        conn.executemany(
            "INSERT INTO exhibitor (code, name, need_power) VALUES (?,?,?)",
            [
                ("E1", "ООО Альфа", 0),
                ("E2", "ООО Бета", 1),
                ("E3", "ООО Гамма", 0),
                ("E4", "ООО Дельта", 1),
            ],
        )
        conn.execute(
            """INSERT INTO assignment
               (grid_revision_id, row_no, col_no, exhibitor_id, status, created_at)
               VALUES (1, 1, 1, 1, 'active', ?)""",
            (now,),
        )
        conn.execute(
            """INSERT INTO case_record
               (case_code, exhibitor_id, zone_id, current_version, state, created_at, updated_at)
               VALUES ('CASE-001', 4, 1, 1, 'submitted', ?, ?)""",
            (now, now),
        )
        payload = json.dumps(
            {"seats_count": 2, "need_power": 1, "zone_code": "H1"}, ensure_ascii=False
        )
        conn.execute(
            """INSERT INTO case_revision
               (case_id, version_no, seats_count, need_power, preferred_row, backup_row,
                payload_json, created_by, created_at)
               VALUES (1, 1, 2, 1, 2, 3, ?, 'A:E4', ?)""",
            (payload, now),
        )
        conn.commit()
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db_if_needed()
    seed_if_empty()
    apply_v2_migration(skip_backup=True)
    yield


app = FastAPI(
    title="Планировщик экспозиции по зонам (Вариант 03)",
    version="1.0.0",
    lifespan=lifespan,
)


def log_event(
    conn,
    actor: str,
    entity_type: str,
    entity_id: str,
    action: str,
    old_state=None,
    new_state=None,
    reason: Optional[str] = None,
    command_id: Optional[str] = None,
):
    conn.execute(
        """INSERT INTO event_log
           (occurred_at, actor_profile, entity_type, entity_id, action,
            old_state_json, new_state_json, reason, command_id)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            now_iso(),
            actor,
            entity_type,
            str(entity_id),
            action,
            json.dumps(old_state, ensure_ascii=False) if old_state is not None else None,
            json.dumps(new_state, ensure_ascii=False) if new_state is not None else None,
            reason,
            command_id,
        ),
    )


def get_idempotent(conn, command_id: str):
    row = conn.execute(
        "SELECT status, response_json FROM command_log WHERE command_id=?",
        (command_id,),
    ).fetchone()
    if not row:
        return None
    if row["response_json"]:
        try:
            return row["status"], json.loads(row["response_json"])
        except Exception:
            return row["status"], {"message": row["response_json"]}
    return row["status"], None


def save_command(
    conn,
    command_id: str,
    case_id,
    actor: str,
    action: str,
    payload: dict,
    response: dict,
    status: str,
):
    conn.execute(
        """INSERT OR REPLACE INTO command_log
           (command_id, case_id, actor, action, payload_json, response_json, status, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            command_id,
            case_id,
            actor,
            action,
            json.dumps(payload, ensure_ascii=False),
            json.dumps(response, ensure_ascii=False),
            status,
            now_iso(),
        ),
    )


def get_grid_row(conn, zone_id=None, revision_id=None):
    if revision_id:
        return conn.execute(
            """SELECT gr.*, z.code AS zone_code, z.width_m AS zone_width_m,
                      z.depth_m AS zone_depth_m, z.exhibition_id,
                      e.code AS exhibition_code, st.code AS stand_type_code,
                      st.width_m AS stand_width_m, st.depth_m AS stand_depth_m
               FROM grid_revision gr
               JOIN zone z ON z.id = gr.zone_id
               JOIN exhibition e ON e.id = z.exhibition_id
               JOIN stand_type st ON st.id = gr.stand_type_id
               WHERE gr.id = ?""",
            (revision_id,),
        ).fetchone()
    return conn.execute(
        """SELECT gr.*, z.code AS zone_code, z.width_m AS zone_width_m,
                  z.depth_m AS zone_depth_m, z.exhibition_id,
                  e.code AS exhibition_code, st.code AS stand_type_code,
                  st.width_m AS stand_width_m, st.depth_m AS stand_depth_m
           FROM grid_revision gr
           JOIN zone z ON z.id = gr.zone_id
           JOIN exhibition e ON e.id = z.exhibition_id
           JOIN stand_type st ON st.id = gr.stand_type_id
           WHERE z.id = ? AND gr.status = 'published'
           ORDER BY gr.revision_no DESC, gr.id DESC LIMIT 1""",
        (zone_id,),
    ).fetchone()


def find_block(conn, grid_row, seats_count: int):
    rows = grid_row["rows_count"]
    cols = grid_row["cols_count"]
    occupied = set()
    for r in conn.execute(
        "SELECT row_no, col_no FROM assignment WHERE grid_revision_id=? AND status='active'",
        (grid_row["id"],),
    ):
        occupied.add((r["row_no"], r["col_no"]))

    blocked = set()
    try:
        for b in conn.execute(
            "SELECT row_no, col_no FROM cell_block WHERE grid_revision_id=?",
            (grid_row["id"],),
        ):
            blocked.add((b["row_no"], b["col_no"]))
    except sqlite3.OperationalError:
        pass

    unavailable = occupied | blocked
    free_total = rows * cols - len(unavailable)

    if seats_count <= 0:
        return {
            "found": False,
            "reason": "число мест должно быть больше нуля",
            "free_total": free_total,
        }
    if seats_count > cols:
        return {
            "found": False,
            "reason": f"В ряду только {cols} мест, блок из {seats_count} соседних не помещается",
            "free_total": free_total,
        }
    for r in range(1, rows + 1):
        for c in range(1, cols - seats_count + 2):
            block = [(r, cc) for cc in range(c, c + seats_count)]
            if all(pos not in unavailable for pos in block):
                return {
                    "found": True,
                    "row": r,
                    "cols": [cc for _, cc in block],
                    "addresses": [f"{r}-{cc}" for _, cc in block],
                    "free_total": free_total,
                }
    return {
        "found": False,
        "reason": f"Нет непрерывного блока из {seats_count} соседних мест в одном ряду",
        "free_total": free_total,
    }


def build_cells(conn, grid_row):
    assignments = {}
    for a in conn.execute(
        """SELECT a.id, a.row_no, a.col_no, a.status, a.exhibitor_id,
                  e.code AS exhibitor_code, e.name AS exhibitor_name
           FROM assignment a
           JOIN exhibitor e ON e.id = a.exhibitor_id
           WHERE a.grid_revision_id = ? AND a.status = 'active'""",
        (grid_row["id"],),
    ):
        assignments[(a["row_no"], a["col_no"])] = dict(a)
    cells = []
    for r in range(1, grid_row["rows_count"] + 1):
        for c in range(1, grid_row["cols_count"] + 1):
            a = assignments.get((r, c))
            cells.append(
                {
                    "row": r,
                    "col": c,
                    "address": f"{r}-{c}",
                    "status": "occupied" if a else "free",
                    "assignment_id": a["id"] if a else None,
                    "exhibitor_id": a["exhibitor_id"] if a else None,
                    "exhibitor_code": a["exhibitor_code"] if a else None,
                    "exhibitor_name": a["exhibitor_name"] if a else None,
                }
            )
    return cells


@app.get("/health")
def health():
    return {"status": "ok", "service": "expo-api", "version": "1.0.0"}


@app.get("/diagnostics")
def diagnostics():
    last_cmd = None
    last_error = None
    db_ok = False
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT command_id FROM command_log ORDER BY created_at DESC, command_id DESC LIMIT 1"
            ).fetchone()
            if row:
                last_cmd = row["command_id"]
            err = conn.execute(
                "SELECT reason FROM event_log "
                "WHERE reason IS NOT NULL AND (action LIKE '%refused%' OR action = 'return_for_correction') "
                "ORDER BY event_id DESC LIMIT 1"
            ).fetchone()
            if err:
                last_error = err["reason"]
            db_ok = True
        finally:
            conn.close()
    except sqlite3.Error:
        db_ok = False
    return {
        "service_available": True,
        "schema_version": SCHEMA_VERSION,
        "db_available": db_ok,
        "last_command_id": last_cmd,
        "last_refusal_reason": last_error,
        "checked_at": now_iso(),
    }


class CalcPreviewRequest(BaseModel):
    zone_width_m: int = Field(..., gt=0)
    zone_depth_m: int = Field(..., gt=0)
    stand_width_m: int = Field(..., gt=0)
    stand_depth_m: int = Field(..., gt=0)


@app.post("/api/v1/calc/preview")
def calc_preview(req: CalcPreviewRequest):
    res = calculate_capacity_v1(
        req.zone_width_m, req.zone_depth_m, req.stand_width_m, req.stand_depth_m
    )
    return res.to_dict()


@app.get("/api/v1/b/meta")
def get_meta():
    conn = get_connection()
    try:
        exhibitions = [dict(r) for r in conn.execute("SELECT * FROM exhibition ORDER BY id")]
        zones = [dict(r) for r in conn.execute("SELECT * FROM zone ORDER BY id")]
        revisions = [
            dict(r)
            for r in conn.execute(
                """SELECT gr.*, z.code AS zone_code, e.code AS exhibition_code
                   FROM grid_revision gr
                   JOIN zone z ON z.id = gr.zone_id
                   JOIN exhibition e ON e.id = z.exhibition_id
                   ORDER BY gr.zone_id, gr.revision_no DESC"""
            )
        ]
        exhibitors = [dict(r) for r in conn.execute("SELECT * FROM exhibitor ORDER BY id")]
        return {
            "exhibitions": exhibitions,
            "zones": zones,
            "grid_revisions": revisions,
            "exhibitors": exhibitors,
        }
    finally:
        conn.close()


@app.get("/api/v1/b/map")
def get_map(
    zone_id: int,
    free_only: bool = False,
    search: str = "",
    revision_id: Optional[int] = None,
):
    conn = get_connection()
    try:
        grid = get_grid_row(conn, zone_id=zone_id, revision_id=revision_id)
        if not grid:
            raise HTTPException(404, "Опубликованная редакция сетки не найдена")
        cells_all = build_cells(conn, grid)
        q = search.strip().lower()

        def match(cell):
            if not q:
                return True
            return (
                q in cell["address"].lower()
                or (cell["exhibitor_code"] and q in cell["exhibitor_code"].lower())
                or (cell["exhibitor_name"] and q in cell["exhibitor_name"].lower())
                or (cell["assignment_id"] and str(cell["assignment_id"]) == q)
            )

        filtered = []
        for cell in cells_all:
            if free_only and cell["status"] != "free":
                continue
            if not match(cell):
                continue
            filtered.append(cell)
        return {
            "grid": dict(grid),
            "cells": filtered,
            "matches_count": len(filtered),
            "total_count": len(cells_all),
            "filter": {"zone_id": zone_id, "free_only": free_only, "search": search},
        }
    finally:
        conn.close()


@app.get("/api/v1/b/block/propose")
def propose_block(grid_revision_id: int, seats_count: int):
    conn = get_connection()
    try:
        grid = get_grid_row(conn, revision_id=grid_revision_id)
        if not grid:
            raise HTTPException(404, "Редакция сетки не найдена")
        return find_block(conn, grid, seats_count)
    finally:
        conn.close()


class BlockPreviewRequest(BaseModel):
    grid_revision_id: int
    seats_count: int = Field(1, gt=0)
    zone_width_m: Optional[int] = None
    zone_depth_m: Optional[int] = None
    stand_width_m: Optional[int] = None
    stand_depth_m: Optional[int] = None


@app.post("/api/v1/b/block/preview")
def block_preview(req: BlockPreviewRequest):
    conn = get_connection()
    try:
        grid = get_grid_row(conn, revision_id=req.grid_revision_id)
        if not grid:
            raise HTTPException(404, "Редакция сетки не найдена")
        block = find_block(conn, grid, req.seats_count)
        calc = None
        if all(
            v is not None
            for v in (
                req.zone_width_m,
                req.zone_depth_m,
                req.stand_width_m,
                req.stand_depth_m,
            )
        ):
            calc = calculate_capacity_v1(
                req.zone_width_m,
                req.zone_depth_m,
                req.stand_width_m,
                req.stand_depth_m,
            ).to_dict()
        return {
            "preview": True,
            "grid": dict(grid),
            "block": block,
            "calc": calc,
            "note": "Предпросмотр не изменяет БД",
        }
    finally:
        conn.close()


class AssignRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:coordinator"
    grid_revision_id: int
    row_no: int = Field(..., gt=0)
    col_no: int = Field(..., gt=0)
    exhibitor_id: int = Field(..., gt=0)
    case_id: Optional[int] = None


@app.post("/api/v1/b/assignments/assign")
def assign_seat(req: AssignRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        grid = get_grid_row(conn, revision_id=req.grid_revision_id)
        if not grid:
            raise HTTPException(404, "Редакция сетки не найдена")
        if grid["status"] != "published":
            msg = "Редакция сетки не опубликована"
            resp = {"detail": msg, "error": "grid_not_published"}
            save_command(conn, req.command_id, req.case_id, req.actor, "assign", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        ex = conn.execute(
            "SELECT * FROM exhibitor WHERE id=? AND is_active=1", (req.exhibitor_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(404, "Экспонент не найден или неактивен")

        existing = conn.execute(
            """SELECT a.*, e.code AS ecode, e.name AS ename
               FROM assignment a JOIN exhibitor e ON e.id = a.exhibitor_id
               WHERE a.grid_revision_id=? AND a.row_no=? AND a.col_no=? AND a.status='active'""",
            (req.grid_revision_id, req.row_no, req.col_no),
        ).fetchone()
        if existing:
            msg = (
                f"Адрес (ряд {req.row_no}, колонка {req.col_no}) уже занят "
                f"экспонентом {existing['ecode']} — {existing['ename']}"
            )
            resp = {
                "detail": msg,
                "error": "address_occupied",
                "existing_assignment_id": existing["id"],
            }
            save_command(conn, req.command_id, req.case_id, req.actor, "assign", payload_dict(req), resp, "error")
            log_event(
                conn,
                req.actor,
                "assignment",
                f"{req.grid_revision_id}:{req.row_no}:{req.col_no}",
                "assign_refused",
                None,
                resp,
                msg,
                req.command_id,
            )
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        cur = conn.execute(
            """INSERT INTO assignment
               (grid_revision_id, row_no, col_no, exhibitor_id, status, created_at)
               VALUES (?,?,?,?, 'active', ?)""",
            (req.grid_revision_id, req.row_no, req.col_no, req.exhibitor_id, now_iso()),
        )
        assign_id = cur.lastrowid
        new_state = {
            "assignment_id": assign_id,
            "grid_revision_id": req.grid_revision_id,
            "row_no": req.row_no,
            "col_no": req.col_no,
            "address": f"{req.row_no}-{req.col_no}",
            "exhibitor_id": req.exhibitor_id,
            "exhibitor_code": ex["code"],
            "exhibitor_name": ex["name"],
            "status": "active",
        }
        resp = {
            "ok": True,
            "assignment": new_state,
            "event": {"action": "assign", "entity_type": "assignment", "entity_id": str(assign_id)},
        }
        save_command(conn, req.command_id, req.case_id, req.actor, "assign", payload_dict(req), resp, "ok")
        log_event(conn, req.actor, "assignment", str(assign_id), "assign", None, new_state, None, req.command_id)
        conn.commit()
        return resp
    except sqlite3.IntegrityError as e:
        conn.rollback()
        text = str(e).lower()
        if "unique constraint failed: assignment" in text:
            msg = f"Адрес (ряд {req.row_no}, колонка {req.col_no}) уже занят"
            resp = {"detail": msg, "error": "address_occupied"}
            try:
                save_command(conn, req.command_id, req.case_id, req.actor, "assign", payload_dict(req), resp, "error")
                conn.commit()
            except Exception:
                pass
            return JSONResponse(status_code=409, content=resp)
        resp = {"detail": f"Ошибка целостности данных: {e}", "error": "integrity_error"}
        try:
            save_command(conn, req.command_id, req.case_id, req.actor, "assign", payload_dict(req), resp, "error")
            conn.commit()
        except Exception:
            pass
        return JSONResponse(status_code=400, content=resp)
    finally:
        conn.close()


class ReleaseRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:coordinator"
    assignment_id: Optional[int] = None
    grid_revision_id: Optional[int] = None
    row_no: Optional[int] = None
    col_no: Optional[int] = None


@app.post("/api/v1/b/assignments/release")
def release_seat(req: ReleaseRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        if req.assignment_id:
            row = conn.execute(
                """SELECT a.*, e.code AS ecode, e.name AS ename
                   FROM assignment a JOIN exhibitor e ON e.id = a.exhibitor_id
                   WHERE a.id=?""",
                (req.assignment_id,),
            ).fetchone()
        elif req.grid_revision_id and req.row_no and req.col_no:
            row = conn.execute(
                """SELECT a.*, e.code AS ecode, e.name AS ename
                   FROM assignment a JOIN exhibitor e ON e.id = a.exhibitor_id
                   WHERE a.grid_revision_id=? AND a.row_no=? AND a.col_no=? AND a.status='active'""",
                (req.grid_revision_id, req.row_no, req.col_no),
            ).fetchone()
        else:
            raise HTTPException(400, "Укажите assignment_id или адрес")

        if not row:
            raise HTTPException(404, "Активное назначение не найдено")
        if row["status"] != "active":
            raise HTTPException(409, "Назначение уже снято")

        old_state = {
            "assignment_id": row["id"],
            "grid_revision_id": row["grid_revision_id"],
            "row_no": row["row_no"],
            "col_no": row["col_no"],
            "address": f"{row['row_no']}-{row['col_no']}",
            "exhibitor_id": row["exhibitor_id"],
            "exhibitor_code": row["ecode"],
            "exhibitor_name": row["ename"],
            "status": "active",
        }
        new_state = dict(old_state)
        new_state["status"] = "released"

        conn.execute(
            "UPDATE assignment SET status='released', released_at=? WHERE id=?",
            (now_iso(), row["id"]),
        )

        resp = {
            "ok": True,
            "assignment_id": row["id"],
            "status": "released",
            "address": f"{row['row_no']}-{row['col_no']}",
        }
        save_command(conn, req.command_id, None, req.actor, "release", payload_dict(req), resp, "ok")
        log_event(conn, req.actor, "assignment", str(row["id"]), "release", old_state, new_state, None, req.command_id)
        conn.commit()
        return resp
    finally:
        conn.close()


@app.get("/api/v1/b/cases")
def list_cases():
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT cr.*, e.code AS exhibitor_code, e.name AS exhibitor_name,
                      z.code AS zone_code,
                      (SELECT seats_count FROM case_revision r
                       WHERE r.case_id = cr.id ORDER BY r.version_no DESC LIMIT 1) AS seats_count
               FROM case_record cr
               JOIN exhibitor e ON e.id = cr.exhibitor_id
               JOIN zone z ON z.id = cr.zone_id
               ORDER BY cr.id DESC"""
        ).fetchall()
        return {"cases": [dict(r) for r in rows]}
    finally:
        conn.close()


@app.get("/api/v1/b/cases/{case_id}")
def case_details(case_id: int):
    conn = get_connection()
    try:
        c = conn.execute(
            """SELECT cr.*, e.code AS exhibitor_code, e.name AS exhibitor_name,
                      z.code AS zone_code, z.width_m AS zone_width_m, z.depth_m AS zone_depth_m,
                      z.exhibition_id
               FROM case_record cr
               JOIN exhibitor e ON e.id = cr.exhibitor_id
               JOIN zone z ON z.id = cr.zone_id
               WHERE cr.id=?""",
            (case_id,),
        ).fetchone()
        if not c:
            raise HTTPException(404, "Заявка не найдена")
        rev = conn.execute(
            "SELECT * FROM case_revision WHERE case_id=? ORDER BY version_no DESC, id DESC LIMIT 1",
            (case_id,),
        ).fetchone()
        grid = get_grid_row(conn, zone_id=c["zone_id"])
        plan = {"grid": None, "cells": [], "proposed_block": None, "proposed_addresses": [], "lost_addresses": []}
        if grid:
            cells = build_cells(conn, grid)
            seats = rev["seats_count"] if rev else 1
            block = find_block(conn, grid, seats)
            proposed = block.get("addresses", []) if block.get("found") else []
            pref_row = rev["preferred_row"] if rev else None
            lost = []
            if pref_row:
                lost = [cell["address"] for cell in cells if cell["row"] == pref_row and cell["status"] == "occupied"]
            if not block.get("found"):
                lost = [cell["address"] for cell in cells if cell["status"] == "occupied"]
            plan = {
                "grid": dict(grid),
                "cells": cells,
                "proposed_block": block,
                "proposed_addresses": proposed,
                "lost_addresses": lost,
            }
        return {
            "case_record": dict(c),
            "latest_revision": dict(rev) if rev else None,
            "plan": plan,
        }
    finally:
        conn.close()


class CaseReturnRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:coordinator"
    expected_version: int
    reason: str = Field(..., min_length=2)


@app.post("/api/v1/b/cases/{case_id}/return")
def return_case(case_id: int, req: CaseReturnRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})
        c = conn.execute("SELECT * FROM case_record WHERE id=?", (case_id,)).fetchone()
        if not c:
            raise HTTPException(404, "Заявка не найдена")
        if req.expected_version != c["current_version"]:
            msg = (
                f"Расхождение версий: ожидалась {req.expected_version}, "
                f"текущая {c['current_version']}. Обновите данные."
            )
            resp = {"detail": msg, "error": "version_conflict", "current_version": c["current_version"]}
            save_command(conn, req.command_id, case_id, req.actor, "case_return", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        old = {"state": c["state"], "current_version": c["current_version"]}
        new_version = c["current_version"] + 1
        conn.execute(
            "UPDATE case_record SET state='returned', current_version=?, updated_at=? WHERE id=?",
            (new_version, now_iso(), case_id),
        )
        new = {"state": "returned", "current_version": new_version, "reason": req.reason}
        resp = {"ok": True, "case_id": case_id, "state": "returned", "current_version": new_version}
        save_command(conn, req.command_id, case_id, req.actor, "case_return", payload_dict(req), resp, "ok")
        log_event(conn, req.actor, "case_record", str(case_id), "return_for_correction", old, new, req.reason, req.command_id)
        conn.commit()
        return resp
    finally:
        conn.close()


class CaseApproveRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:coordinator"
    expected_version: int


@app.post("/api/v1/b/cases/{case_id}/approve")
def approve_case(case_id: int, req: CaseApproveRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})
        c = conn.execute("SELECT * FROM case_record WHERE id=?", (case_id,)).fetchone()
        if not c:
            raise HTTPException(404, "Заявка не найдена")
        if req.expected_version != c["current_version"]:
            msg = f"Расхождение версий: ожидалась {req.expected_version}, текущая {c['current_version']}"
            resp = {"detail": msg, "error": "version_conflict", "current_version": c["current_version"]}
            save_command(conn, req.command_id, case_id, req.actor, "case_approve", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        rev = conn.execute(
            "SELECT * FROM case_revision WHERE case_id=? ORDER BY version_no DESC, id DESC LIMIT 1",
            (case_id,),
        ).fetchone()
        if not rev:
            raise HTTPException(400, "У заявки нет редакции")
        grid = get_grid_row(conn, zone_id=c["zone_id"])
        if not grid or grid["status"] != "published":
            raise HTTPException(409, "Нет опубликованной сетки для зоны заявки")
        block = find_block(conn, grid, rev["seats_count"])
        if not block.get("found"):
            msg = block.get("reason", "Не найден непрерывный блок")
            resp = {"detail": msg, "error": "no_contiguous_block", "current_version": c["current_version"]}
            save_command(conn, req.command_id, case_id, req.actor, "case_approve", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        # проверяем, что все адреса свободны на момент подтверждения
        conflicts = []
        for cc in block["cols"]:
            ex_a = conn.execute(
                "SELECT id FROM assignment WHERE grid_revision_id=? AND row_no=? AND col_no=? AND status='active'",
                (grid["id"], block["row"], cc),
            ).fetchone()
            if ex_a:
                conflicts.append(f"{block['row']}-{cc}")
        if conflicts:
            msg = f"Адреса уже заняты: {', '.join(conflicts)}. Данные изменились, обновите карточку."
            resp = {"detail": msg, "error": "conflict_on_confirm", "conflicts": conflicts, "current_version": c["current_version"]}
            save_command(conn, req.command_id, case_id, req.actor, "case_approve", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        created = []
        for cc in block["cols"]:
            cur = conn.execute(
                """INSERT INTO assignment
                   (grid_revision_id, row_no, col_no, exhibitor_id, status, created_at)
                   VALUES (?,?,?,?, 'active', ?)""",
                (grid["id"], block["row"], cc, c["exhibitor_id"], now_iso()),
            )
            aid = cur.lastrowid
            new_state = {
                "assignment_id": aid,
                "grid_revision_id": grid["id"],
                "row_no": block["row"],
                "col_no": cc,
                "address": f"{block['row']}-{cc}",
                "exhibitor_id": c["exhibitor_id"],
                "status": "active",
                "case_id": case_id,
            }
            created.append(new_state)
        new_version = c["current_version"] + 1
        conn.execute(
            "UPDATE case_record SET state='approved', current_version=?, updated_at=? WHERE id=?",
            (new_version, now_iso(), case_id),
        )
        resp = {"ok": True, "case_id": case_id, "state": "approved", "current_version": new_version, "created": created}
        save_command(conn, req.command_id, case_id, req.actor, "case_approve", payload_dict(req), resp, "ok")
        for a in created:
            log_event(conn, req.actor, "assignment", str(a["assignment_id"]), "assign", None, a, None, req.command_id)
        log_event(
            conn,
            req.actor,
            "case_record",
            str(case_id),
            "approve_and_assign",
            {"state": c["state"], "current_version": c["current_version"]},
            {"state": "approved", "current_version": new_version, "addresses": block["addresses"]},
            None,
            req.command_id,
        )
        conn.commit()
        return resp
    finally:
        conn.close()


@app.get("/api/v1/b/history")
def get_history(
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "event_id",
    sort_dir: str = "asc",
):
    conn = get_connection()
    try:
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 20), 200))
        sort_map = {
            "event_id": "ev.event_id",
            "occurred_at": "ev.occurred_at",
        }
        order_col = sort_map.get(sort_by, "ev.event_id")
        direction = "DESC" if str(sort_dir).lower() == "desc" else "ASC"

        where = " WHERE 1=1"
        params = []
        if entity_type:
            where += " AND ev.entity_type=?"
            params.append(entity_type)
        if entity_id:
            where += " AND (ev.entity_id=? OR ev.new_state_json LIKE ? OR ev.old_state_json LIKE ?)"
            params.extend([entity_id, f"%{entity_id}%", f"%{entity_id}%"])
        if search:
            where += " AND (ev.entity_id LIKE ? OR ev.action LIKE ? OR ev.new_state_json LIKE ? OR ev.old_state_json LIKE ?)"
            params.extend([f"%{search}%"] * 4)

        total_count = conn.execute(
            f"SELECT COUNT(*) FROM event_log ev {where}",
            params,
        ).fetchone()[0]
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size

        sql = f"""SELECT ev.*, cl.action AS command_action, cl.status AS command_status,
                         cl.payload_json AS command_payload_json, cl.response_json AS command_response_json
                  FROM event_log ev
                  LEFT JOIN command_log cl ON cl.command_id = ev.command_id
                  {where}
                  ORDER BY {order_col} {direction}, ev.event_id {direction}
                  LIMIT ? OFFSET ?"""
        events = [dict(r) for r in conn.execute(sql, params + [page_size, offset])]
        return {
            "events": events,
            "count": len(events),
            "total_count": total_count,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "sort_by": sort_by,
            "sort_dir": direction.lower(),
        }
    finally:
        conn.close()


@app.get("/api/v1/b/revisions")
def list_revisions():
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT gr.*, z.code AS zone_code, e.code AS exhibition_code,
                      st.code AS stand_type_code
               FROM grid_revision gr
               JOIN zone z ON z.id = gr.zone_id
               JOIN exhibition e ON e.id = z.exhibition_id
               JOIN stand_type st ON st.id = gr.stand_type_id
               ORDER BY gr.zone_id, gr.revision_no DESC"""
        ).fetchall()
        return {"revisions": [dict(r) for r in rows]}
    finally:
        conn.close()

from api.a_routes import router as a_router
app.include_router(a_router)

from api.c_routes import router as c_router, b_orders_router
app.include_router(c_router)
app.include_router(b_orders_router)

from api.v2_routes import router as v2_router
app.include_router(v2_router)

from api.import_routes import router as import_router
app.include_router(import_router)