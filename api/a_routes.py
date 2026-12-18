import json
from typing import Optional, List

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.main import (
    get_connection,
    now_iso,
    payload_dict,
    log_event,
    get_idempotent,
    save_command,
    get_grid_row,
    find_block,
    build_cells,
)

router = APIRouter(prefix="/api/v1/a", tags=["A: Кабинет экспонента"])

# В V1 считаем, что в каждом ряду точка питания находится в первой колонке.
# Это позволяет воспроизвести обязательный сценарий: два соседних стенда,
# питание есть только у одного.
POWER_POINT_COL = 1


def annotate_power(block: dict, need_power: bool) -> dict:
    if not block or not block.get("found"):
        return block
    res = dict(block)
    missing = []
    for addr in res.get("addresses", []):
        _, col_s = addr.split("-")
        col = int(col_s)
        if col != POWER_POINT_COL:
            missing.append(addr)
    res["need_power"] = bool(need_power)
    res["power_available"] = (len(missing) == 0) if need_power else True
    res["missing_power_addresses"] = missing if need_power else []
    return res


def find_two_blocks(conn, grid_row, seats_count: int):
    rows = grid_row["rows_count"]
    cols = grid_row["cols_count"]
    occupied = set()
    for r in conn.execute(
        "SELECT row_no, col_no FROM assignment WHERE grid_revision_id=? AND status='active'",
        (grid_row["id"],),
    ):
        occupied.add((r["row_no"], r["col_no"]))

    free_total = rows * cols - len(occupied)
    if seats_count <= 0:
        return (
            {"found": False, "reason": "число мест должно быть больше нуля", "free_total": free_total},
            {"found": False, "reason": "число мест должно быть больше нуля", "free_total": free_total},
        )
    if seats_count > cols:
        reason = f"В ряду только {cols} мест, блок из {seats_count} соседних не помещается"
        return (
            {"found": False, "reason": reason, "free_total": free_total},
            {"found": False, "reason": reason, "free_total": free_total},
        )

    candidates = []
    for r in range(1, rows + 1):
        for c in range(1, cols - seats_count + 2):
            block = [(r, cc) for cc in range(c, c + seats_count)]
            if all(pos not in occupied for pos in block):
                candidates.append(
                    {
                        "found": True,
                        "row": r,
                        "cols": [cc for _, cc in block],
                        "addresses": [f"{r}-{cc}" for _, cc in block],
                        "free_total": free_total,
                    }
                )
                if len(candidates) == 2:
                    break
        if len(candidates) == 2:
            break

    if not candidates:
        reason = f"Нет непрерывного блока из {seats_count} соседних мест в одном ряду"
        return (
            {"found": False, "reason": reason, "free_total": free_total},
            {"found": False, "reason": reason, "free_total": free_total},
        )
    main_block = candidates[0]
    backup_block = candidates[1] if len(candidates) > 1 else {
        "found": False,
        "reason": "Второй непрерывный блок не найден",
        "free_total": free_total,
    }
    return main_block, backup_block


@router.get("/zones/plans")
def a_zones_plans():
    conn = get_connection()
    try:
        zones = [dict(r) for r in conn.execute("SELECT * FROM zone WHERE is_active=1 ORDER BY id")]
        plans = []
        for z in zones:
            grid = get_grid_row(conn, zone_id=z["id"])
            if not grid:
                continue
            cells = build_cells(conn, grid)
            free_cells = [c for c in cells if c["status"] == "free"]
            free_rows_map = {}
            for c in free_cells:
                free_rows_map.setdefault(c["row"], []).append(c["col"])
            free_rows = [
                {"row": r, "free_cols": sorted(cols), "free_count": len(cols)}
                for r, cols in sorted(free_rows_map.items())
            ]
            plans.append(
                {
                    "zone_id": z["id"],
                    "zone_code": z["code"],
                    "width_m": z["width_m"],
                    "depth_m": z["depth_m"],
                    "exhibition_id": z["exhibition_id"],
                    "grid_revision_id": grid["id"],
                    "orientation": grid["orientation"],
                    "rows_count": grid["rows_count"],
                    "cols_count": grid["cols_count"],
                    "capacity": grid["capacity"],
                    "free_count": len(free_cells),
                    "free_rows": free_rows,
                    "published_at": grid["published_at"],
                }
            )
        return {"plans": plans}
    finally:
        conn.close()


@router.get("/zones/{zone_id}/blocks")
def a_zone_blocks(zone_id: int, seats_count: int = 2, need_power: bool = True):
    conn = get_connection()
    try:
        grid = get_grid_row(conn, zone_id=zone_id)
        if not grid:
            raise HTTPException(404, "Опубликованная редакция сетки для зоны не найдена")
        main_block, backup_block = find_two_blocks(conn, grid, seats_count)
        main_block = annotate_power(main_block, need_power)
        backup_block = annotate_power(backup_block, need_power)
        cells = build_cells(conn, grid)
        for cell in cells:
            cell["has_power"] = cell["col"] == POWER_POINT_COL
        return {
            "grid": dict(grid),
            "cells": cells,
            "main_block": main_block,
            "backup_block": backup_block,
            "power_point_col": POWER_POINT_COL,
        }
    finally:
        conn.close()


class PositionIn(BaseModel):
    zone_id: Optional[int] = None
    zone_code: Optional[str] = None
    seats_count: int = Field(..., gt=0)
    need_power: bool = False
    preferred_row: Optional[int] = Field(None, gt=0)
    backup_row: Optional[int] = Field(None, gt=0)
    addresses: List[str] = Field(default_factory=list)


class CaseCreateRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    author: str = "A:E4"
    exhibitor_id: Optional[int] = None
    exhibitor_code: Optional[str] = None
    positions: List[PositionIn] = Field(..., min_length=1)


@router.post("/cases")
def a_create_case(req: CaseCreateRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        ex = None
        if req.exhibitor_id:
            ex = conn.execute("SELECT * FROM exhibitor WHERE id=?", (req.exhibitor_id,)).fetchone()
        elif req.exhibitor_code:
            ex = conn.execute("SELECT * FROM exhibitor WHERE code=?", (req.exhibitor_code,)).fetchone()
        else:
            ex = conn.execute("SELECT * FROM exhibitor WHERE code='E4'").fetchone()
        if not ex:
            raise HTTPException(404, "Экспонент не найден")

        first = req.positions[0]
        zone = None
        if first.zone_id:
            zone = conn.execute("SELECT * FROM zone WHERE id=?", (first.zone_id,)).fetchone()
        elif first.zone_code:
            zone = conn.execute("SELECT * FROM zone WHERE code=?", (first.zone_code,)).fetchone()
        if not zone:
            raise HTTPException(404, "Зона не найдена")

        max_num = conn.execute("SELECT COALESCE(MAX(id),0) FROM case_record").fetchone()[0] + 1
        case_code = f"CASE-{max_num:03d}"
        now = now_iso()
        cur = conn.execute(
            """INSERT INTO case_record
               (case_code, exhibitor_id, zone_id, current_version, state, created_at, updated_at)
               VALUES (?,?,?,1,'submitted',?,?)""",
            (case_code, ex["id"], zone["id"], now, now),
        )
        case_id = cur.lastrowid

        payload = {
            "positions": [payload_dict(p) for p in req.positions],
            "zone_code": zone["code"],
            "exhibitor_code": ex["code"],
        }
        total_seats = sum(p.seats_count for p in req.positions)
        need_power_any = 1 if any(p.need_power for p in req.positions) else 0
        conn.execute(
            """INSERT INTO case_revision
               (case_id, version_no, seats_count, need_power, preferred_row, backup_row,
                payload_json, changed_fields_json, created_by, created_at)
               VALUES (?,1,?,?,?,?,?,?,?,?)""",
            (
                case_id,
                total_seats,
                need_power_any,
                first.preferred_row,
                first.backup_row,
                json.dumps(payload, ensure_ascii=False),
                None,
                req.author,
                now,
            ),
        )

        resp = {
            "ok": True,
            "caseId": case_id,
            "case_code": case_code,
            "version": 1,
            "state": "submitted",
        }
        save_command(
            conn, req.command_id, case_id, req.author, "a_create_case", payload_dict(req), resp, "ok"
        )
        log_event(
            conn,
            req.author,
            "case_record",
            str(case_id),
            "a_create_case",
            None,
            {"case_code": case_code, "version": 1, "state": "submitted", "positions": payload["positions"]},
            None,
            req.command_id,
        )
        conn.commit()
        return resp
    finally:
        conn.close()


@router.get("/cases")
def a_list_cases(exhibitor_code: str = "E4"):
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT cr.*, e.code AS exhibitor_code, e.name AS exhibitor_name, z.code AS zone_code,
                      (SELECT seats_count FROM case_revision r WHERE r.case_id=cr.id ORDER BY r.version_no DESC LIMIT 1) AS seats_count,
                      (SELECT need_power FROM case_revision r WHERE r.case_id=cr.id ORDER BY r.version_no DESC LIMIT 1) AS need_power
               FROM case_record cr
               JOIN exhibitor e ON e.id = cr.exhibitor_id
               JOIN zone z ON z.id = cr.zone_id
               WHERE e.code = ?
               ORDER BY cr.id DESC""",
            (exhibitor_code,),
        ).fetchall()
        return {"cases": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/cases/{case_id}")
def a_case_details(case_id: int):
    conn = get_connection()
    try:
        c = conn.execute(
            """SELECT cr.*, e.code AS exhibitor_code, e.name AS exhibitor_name, z.code AS zone_code
               FROM case_record cr
               JOIN exhibitor e ON e.id = cr.exhibitor_id
               JOIN zone z ON z.id = cr.zone_id
               WHERE cr.id=?""",
            (case_id,),
        ).fetchone()
        if not c:
            raise HTTPException(404, "Заявка не найдена")
        revisions = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM case_revision WHERE case_id=? ORDER BY version_no ASC, id ASC",
                (case_id,),
            )
        ]
        last_return = conn.execute(
            """SELECT occurred_at, reason, old_state_json, new_state_json
               FROM event_log
               WHERE entity_type='case_record' AND entity_id=? AND action='return_for_correction'
               ORDER BY event_id DESC LIMIT 1""",
            (str(case_id),),
        ).fetchone()
        last_resubmit = conn.execute(
            """SELECT occurred_at, old_state_json, new_state_json, reason
               FROM event_log
               WHERE entity_type='case_record' AND entity_id=? AND action='a_resubmit_revision'
               ORDER BY event_id DESC LIMIT 1""",
            (str(case_id),),
        ).fetchone()
        assigned = [
            dict(r)
            for r in conn.execute(
                """SELECT a.id, a.row_no, a.col_no, a.status,
                          (a.row_no || '-' || a.col_no) AS address
                   FROM assignment a
                   JOIN grid_revision gr ON gr.id = a.grid_revision_id
                   WHERE gr.zone_id = ? AND a.exhibitor_id = ? AND a.status = 'active'
                   ORDER BY a.row_no, a.col_no""",
                (c["zone_id"], c["exhibitor_id"]),
            )
        ]
        changed_fields = []
        if last_resubmit and last_resubmit["new_state_json"]:
            try:
                ns = json.loads(last_resubmit["new_state_json"])
                changed_fields = ns.get("changed_fields", [])
            except Exception:
                changed_fields = []
        return {
            "case_record": dict(c),
            "revisions": revisions,
            "last_return": dict(last_return) if last_return else None,
            "last_resubmit": dict(last_resubmit) if last_resubmit else None,
            "assigned_addresses": assigned,
            "changed_fields": changed_fields,
        }
    finally:
        conn.close()


class CaseRevisionRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    author: str = "A:E4"
    expected_version: int
    positions: List[PositionIn] = Field(..., min_length=1)
    changed_fields: List[str] = Field(default_factory=list)


@router.post("/cases/{case_id}/revisions")
def a_submit_revision(case_id: int, req: CaseRevisionRequest):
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
            save_command(conn, req.command_id, case_id, req.author, "a_resubmit_revision", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        last_rev = conn.execute(
            "SELECT * FROM case_revision WHERE case_id=? ORDER BY version_no DESC LIMIT 1",
            (case_id,),
        ).fetchone()
        new_version_no = (last_rev["version_no"] if last_rev else 0) + 1
        new_case_version = c["current_version"] + 1
        first = req.positions[0]
        payload = {
            "positions": [payload_dict(p) for p in req.positions],
            "changed_fields": req.changed_fields,
        }
        total_seats = sum(p.seats_count for p in req.positions)
        need_power_any = 1 if any(p.need_power for p in req.positions) else 0
        conn.execute(
            """INSERT INTO case_revision
               (case_id, version_no, seats_count, need_power, preferred_row, backup_row,
                payload_json, changed_fields_json, created_by, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                case_id,
                new_version_no,
                total_seats,
                need_power_any,
                first.preferred_row,
                first.backup_row,
                json.dumps(payload, ensure_ascii=False),
                json.dumps(req.changed_fields, ensure_ascii=False),
                req.author,
                now_iso(),
            ),
        )
        conn.execute(
            "UPDATE case_record SET state='submitted', current_version=?, updated_at=? WHERE id=?",
            (new_case_version, now_iso(), case_id),
        )
        resp = {
            "ok": True,
            "caseId": case_id,
            "version": new_case_version,
            "revision_no": new_version_no,
            "state": "submitted",
        }
        save_command(conn, req.command_id, case_id, req.author, "a_resubmit_revision", payload_dict(req), resp, "ok")
        log_event(
            conn,
            req.author,
            "case_record",
            str(case_id),
            "a_resubmit_revision",
            {"state": c["state"], "current_version": c["current_version"]},
            {"state": "submitted", "current_version": new_case_version, "changed_fields": req.changed_fields},
            "Исправление после замечания B",
            req.command_id,
        )
        conn.commit()
        return resp
    finally:
        conn.close()


class ReplacementResponseRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    author: str = "A:E4"
    expected_version: int
    decision: str = Field(..., pattern="^(accept|decline)$")
    comment: str = ""


@router.post("/cases/{case_id}/replacement-response")
def a_replacement_response(case_id: int, req: ReplacementResponseRequest):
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
            resp = {
                "detail": f"Расхождение версий: ожидалась {req.expected_version}, текущая {c['current_version']}",
                "error": "version_conflict",
                "current_version": c["current_version"],
            }
            save_command(conn, req.command_id, case_id, req.author, "a_replacement_response", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        new_version = c["current_version"] + 1
        new_state = "submitted" if req.decision == "accept" else "rejected"
        conn.execute(
            "UPDATE case_record SET state=?, current_version=?, updated_at=? WHERE id=?",
            (new_state, new_version, now_iso(), case_id),
        )
        resp = {"ok": True, "caseId": case_id, "version": new_version, "state": new_state}
        save_command(conn, req.command_id, case_id, req.author, "a_replacement_response", payload_dict(req), resp, "ok")
        log_event(
            conn,
            req.author,
            "case_record",
            str(case_id),
            "a_replacement_response",
            {"state": c["state"], "current_version": c["current_version"]},
            {"state": new_state, "current_version": new_version, "decision": req.decision, "comment": req.comment},
            f"Ответ на предложение о замене: {req.decision}",
            req.command_id,
        )
        conn.commit()
        return resp
    finally:
        conn.close()