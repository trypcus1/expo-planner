import csv
import io
import json
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from api.calc import calculate_capacity_v2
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

router = APIRouter(tags=["V2: ориентации, блокировки, отчёты"])

POWER_POINT_COL = 1


def _check_broken_groups(conn, grid_row) -> Optional[str]:
    """
    Ф-07: проверяем, не разорваны ли группы стендов в одном ряду подряд.
    Если в ряду есть активные назначения одного дела или подряд идущие занятые ячейки,
    между которыми стоит блокировка прохода, возвращаем код первой разорванной группы.
    """
    rows = grid_row["rows_count"]
    cols = grid_row["cols_count"]
    blocked = set()
    try:
        for b in conn.execute(
            "SELECT row_no, col_no FROM cell_block WHERE grid_revision_id=?",
            (grid_row["id"],),
        ):
            blocked.add((b["row_no"], b["col_no"]))
    except Exception:
        pass

    # Ищем разрывы внутри непрерывных занятых последовательностей одного ряда
    occupied = {}
    for a in conn.execute(
        """SELECT a.id, a.row_no, a.col_no, a.case_id, e.code AS exhibitor_code
           FROM assignment a JOIN exhibitor e ON e.id = a.exhibitor_id
           WHERE a.grid_revision_id=? AND a.status='active'
           ORDER BY a.row_no, a.col_no""",
        (grid_row["id"],),
    ):
        occupied.setdefault(a["row_no"], []).append(dict(a))

    for row_no, items in sorted(occupied.items()):
        by_col = {it["col_no"]: it for it in items}
        for col_no, it in sorted(by_col.items()):
            if (row_no, col_no) in blocked:
                continue
            # Проверяем, есть ли занятая ячейка справа через одну заблокированную
            if (row_no, col_no + 1) in blocked and (row_no, col_no + 2) in by_col:
                return f"GRP-R{row_no}-C{col_no}-{col_no + 2}"
    return None


def _compute_preliminary(conn, zone_id: int, force_mode: str = "auto",
                         new_width: Optional[int] = None,
                         new_depth: Optional[int] = None) -> dict:
    zone = conn.execute("SELECT * FROM zone WHERE id=?", (zone_id,)).fetchone()
    if not zone:
        raise HTTPException(404, "Зона не найдена")
    old_grid = get_grid_row(conn, zone_id=zone_id)
    if not old_grid:
        raise HTTPException(404, "Опубликованная сетка зоны не найдена")
    st = conn.execute("SELECT * FROM stand_type WHERE id=?", (old_grid["stand_type_id"],)).fetchone()
    zw = new_width if new_width is not None else zone["width_m"]
    zd = new_depth if new_depth is not None else zone["depth_m"]
    sw = st["width_m"]
    sd = st["depth_m"]

    calc = calculate_capacity_v2(zw, zd, sw, sd)
    if not calc["ok"]:
        raise HTTPException(400, calc.get("reason") or "Некорректные размеры")

    if force_mode in ("normal", "rotated"):
        chosen = calc[force_mode]
    else:
        chosen = {
            "orientation": calc["orientation"],
            "capacity": calc["capacity"],
            "rows": calc["rows"],
            "cols": calc["cols"],
        }

    new_rows = chosen["rows"]
    new_cols = chosen["cols"]
    new_capacity = chosen["capacity"]
    new_orientation = chosen["orientation"]

    # Закреплённые активные назначения сохраняем по ряду и колонке
    active = conn.execute(
        """SELECT a.id, a.row_no, a.col_no, a.exhibitor_id, a.case_id,
                  e.code AS exhibitor_code, e.name AS exhibitor_name
           FROM assignment a JOIN exhibitor e ON e.id = a.exhibitor_id
           WHERE a.grid_revision_id=? AND a.status='active'
           ORDER BY a.row_no, a.col_no""",
        (old_grid["id"],),
    ).fetchall()

    preserved = []
    lost = []
    for a in active:
        ad = dict(a)
        ad["address"] = f"{a['row_no']}-{a['col_no']}"
        if a["row_no"] <= new_rows and a["col_no"] <= new_cols:
            preserved.append(ad)
        else:
            lost.append(ad)

    # Предварительные ячейки новой сетки
    cells = []
    for r in range(1, new_rows + 1):
        for c in range(1, new_cols + 1):
            cells.append({"row": r, "col": c, "address": f"{r}-{c}"})

    broken_group = _check_broken_groups(conn, old_grid)
    can_publish = (len(lost) == 0) and (broken_group is None)

    return {
        "zone_id": zone_id,
        "zone_code": zone["code"],
        "old_grid_revision_id": old_grid["id"],
        "old_orientation": old_grid["orientation"],
        "old_capacity": old_grid["capacity"],
        "zone_width_m": zw,
        "zone_depth_m": zd,
        "stand_width_m": sw,
        "stand_depth_m": sd,
        "calc_v2": calc,
        "new_orientation": new_orientation,
        "new_rows": new_rows,
        "new_cols": new_cols,
        "new_capacity": new_capacity,
        "preserved": preserved,
        "lost_assignments": lost,
        "broken_group_code": broken_group,
        "can_publish": can_publish,
        "cells": cells,
        "note": "Предварительная схема не изменяет БД",
    }


class V2CalcRequest(BaseModel):
    zone_width_m: int = Field(..., gt=0)
    zone_depth_m: int = Field(..., gt=0)
    stand_width_m: int = Field(..., gt=0)
    stand_depth_m: int = Field(..., gt=0)


@router.post("/api/v1/b/v2/calc/preview")
def v2_calc_preview(req: V2CalcRequest):
    return calculate_capacity_v2(
        req.zone_width_m, req.zone_depth_m, req.stand_width_m, req.stand_depth_m
    )


class V2PreliminaryRequest(BaseModel):
    zone_id: int
    force_mode: str = "auto"
    new_width_m: Optional[int] = None
    new_depth_m: Optional[int] = None


@router.post("/api/v1/b/v2/grids/preliminary")
def v2_preliminary(req: V2PreliminaryRequest):
    conn = get_connection()
    try:
        return _compute_preliminary(
            conn, req.zone_id, req.force_mode, req.new_width_m, req.new_depth_m
        )
    finally:
        conn.close()


class V2PublishRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:curator"
    zone_id: int
    force_mode: str = "auto"
    new_width_m: Optional[int] = None
    new_depth_m: Optional[int] = None
    comment: str = ""


@router.post("/api/v1/b/v2/grids/publish")
def v2_publish(req: V2PublishRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        pre = _compute_preliminary(
            conn, req.zone_id, req.force_mode, req.new_width_m, req.new_depth_m
        )
        if pre["lost_assignments"]:
            resp = {
                "detail": "Есть потерянные назначения, сначала снимите или перенесите их",
                "error": "lost_assignments",
                "lost_assignments": pre["lost_assignments"],
            }
            save_command(conn, req.command_id, None, req.actor, "v2_publish", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        if pre["broken_group_code"]:
            resp = {
                "detail": f"Группа стендов разорвана: {pre['broken_group_code']}",
                "error": "broken_group",
                "broken_group_code": pre["broken_group_code"],
            }
            save_command(conn, req.command_id, None, req.actor, "v2_publish", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        zone = conn.execute("SELECT * FROM zone WHERE id=?", (req.zone_id,)).fetchone()
        old_grid = conn.execute(
            "SELECT * FROM grid_revision WHERE id=?", (pre["old_grid_revision_id"],)
        ).fetchone()
        now = now_iso()
        if req.new_width_m is not None or req.new_depth_m is not None:
            conn.execute(
                "UPDATE zone SET width_m=?, depth_m=? WHERE id=?",
                (pre["zone_width_m"], pre["zone_depth_m"], req.zone_id),
            )
        max_rev = conn.execute(
            "SELECT COALESCE(MAX(revision_no), 0) FROM grid_revision WHERE zone_id=?",
            (req.zone_id,),
        ).fetchone()[0]
        cur = conn.execute(
            """INSERT INTO grid_revision
               (zone_id, stand_type_id, orientation, rows_count, cols_count, capacity,
                revision_no, status, created_at, published_at,
                parent_revision_id, base_capacity, rotated_capacity,
                stand_width_m_snapshot, stand_depth_m_snapshot)
               VALUES (?,?,?,?,?,?,?, 'published', ?, ?, ?, ?, ?, ?, ?)""",
            (
                req.zone_id,
                old_grid["stand_type_id"],
                pre["new_orientation"],
                pre["new_rows"],
                pre["new_cols"],
                pre["new_capacity"],
                max_rev + 1,
                now,
                now,
                old_grid["id"],
                pre["old_capacity"],
                pre["calc_v2"]["rotated"]["capacity"] if pre["calc_v2"]["rotated"] else pre["new_capacity"],
                pre["stand_width_m"],
                pre["stand_depth_m"],
            ),
        )
        new_grid_id = cur.lastrowid
        conn.execute("UPDATE grid_revision SET status='archived' WHERE id=?", (old_grid["id"],))
        for p in pre["preserved"]:
            conn.execute(
                """INSERT INTO assignment
                   (grid_revision_id, row_no, col_no, exhibitor_id, status, created_at, case_id, pinned)
                   VALUES (?,?,?,?, 'active', ?, ?, 1)""",
                (new_grid_id, p["row_no"], p["col_no"], p["exhibitor_id"], now, p["case_id"]),
            )
        # Закрываем открытые наряды старой сетки и создаём новый
        conn.execute(
            "UPDATE mount_order SET status='closed', closed_at=? WHERE grid_revision_id=? AND status='open'",
            (now, old_grid["id"]),
        )
        conn.execute(
            "INSERT INTO mount_order (grid_revision_id, zone_id, status, created_at) VALUES (?,?, 'open', ?)",
            (new_grid_id, req.zone_id, now),
        )
        resp = {
            "ok": True,
            "new_grid_revision_id": new_grid_id,
            "orientation": pre["new_orientation"],
            "capacity": pre["new_capacity"],
            "rows": pre["new_rows"],
            "cols": pre["new_cols"],
            "preserved_count": len(pre["preserved"]),
        }
        save_command(conn, req.command_id, None, req.actor, "v2_publish", payload_dict(req), resp, "ok")
        log_event(
            conn, req.actor, "grid_revision", str(new_grid_id), "v2_publish_grid",
            {"old_grid_revision_id": old_grid["id"], "capacity": pre["old_capacity"]},
            resp, req.comment, req.command_id
        )
        conn.commit()
        return resp
    finally:
        conn.close()


class BlockCellRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:curator"
    grid_revision_id: int
    row_no: int = Field(..., gt=0)
    col_no: int = Field(..., gt=0)
    reason: str = Field(..., min_length=2)


@router.post("/api/v1/b/v2/blocks")
def v2_block_cell(req: BlockCellRequest):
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
        if not (1 <= req.row_no <= grid["rows_count"] and 1 <= req.col_no <= grid["cols_count"]):
            raise HTTPException(400, "Адрес вне границ сетки")
        occ = conn.execute(
            """SELECT id, exhibitor_id FROM assignment
               WHERE grid_revision_id=? AND row_no=? AND col_no=? AND status='active'""",
            (req.grid_revision_id, req.row_no, req.col_no),
        ).fetchone()
        if occ:
            resp = {"detail": f"Нельзя заблокировать занятый адрес {req.row_no}-{req.col_no}", "error": "address_occupied"}
            save_command(conn, req.command_id, None, req.actor, "v2_block_cell", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        cur = conn.execute(
            """INSERT INTO cell_block (grid_revision_id, row_no, col_no, reason, created_by, created_at)
               VALUES (?,?,?,?,?,?)""",
            (req.grid_revision_id, req.row_no, req.col_no, req.reason, req.actor, now_iso()),
        )
        block_id = cur.lastrowid
        broken = _check_broken_groups(conn, grid)
        resp = {"ok": True, "block_id": block_id, "address": f"{req.row_no}-{req.col_no}", "broken_group_code": broken}
        save_command(conn, req.command_id, None, req.actor, "v2_block_cell", payload_dict(req), resp, "ok")
        conn.commit()
        return resp
    finally:
        conn.close()


@router.get("/api/v1/b/v2/blocks/{grid_revision_id}")
def v2_list_blocks(grid_revision_id: int):
    conn = get_connection()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM cell_block WHERE grid_revision_id=? ORDER BY row_no, col_no", (grid_revision_id,))]
        return {"blocks": rows}
    finally:
        conn.close()


@router.get("/api/v1/b/v2/continuity/{grid_revision_id}")
def v2_continuity(grid_revision_id: int):
    conn = get_connection()
    try:
        grid = get_grid_row(conn, revision_id=grid_revision_id)
        if not grid:
            raise HTTPException(404, "Редакция сетки не найдена")
        broken = _check_broken_groups(conn, grid)
        return {"grid_revision_id": grid_revision_id, "broken_group_code": broken, "ok": broken is None}
    finally:
        conn.close()


class SavedFilterRequest(BaseModel):
    code: str = Field(..., min_length=2)
    profile: str = "C:installer"
    filter_json: Dict[str, Any]


@router.post("/api/v1/c/filters")
def c_save_filter(req: SavedFilterRequest):
    conn = get_connection()
    try:
        conn.execute(
            """INSERT OR REPLACE INTO saved_filter (code, profile, filter_json, created_at)
               VALUES (?,?,?,?)""",
            (req.code, req.profile, json.dumps(req.filter_json, ensure_ascii=False), now_iso()),
        )
        conn.commit()
        return {"ok": True, "code": req.code}
    finally:
        conn.close()


@router.get("/api/v1/c/filters/{code}")
def c_get_filter(code: str):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM saved_filter WHERE code=?", (code,)).fetchone()
        if not row:
            raise HTTPException(404, "Отбор с таким кодом не найден")
        d = dict(row)
        d["filter_json"] = json.loads(d["filter_json"])
        return d
    finally:
        conn.close()


@router.get("/api/v1/b/report.csv")
def b_report_csv(filter_code: Optional[str] = None):
    conn = get_connection()
    try:
        filter_data = {}
        if filter_code:
            row = conn.execute("SELECT filter_json FROM saved_filter WHERE code=?", (filter_code,)).fetchone()
            if row:
                filter_data = json.loads(row["filter_json"])
        zone_filter = filter_data.get("zone_code")
        only_decision = bool(filter_data.get("only_decision", False))

        zones = conn.execute("SELECT * FROM zone WHERE is_active=1 ORDER BY id").fetchall()
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";")
        writer.writerow([
            "snapshot_id",
            "zone_code",
            "old_capacity_seats",
            "new_capacity_seats",
            "occupied_seats",
            "free_seats",
            "decision_addresses",
        ])
        snapshot_id = now_iso()
        matched = 0
        for z in zones:
            if zone_filter and z["code"] != zone_filter:
                continue
            revs = conn.execute(
                "SELECT * FROM grid_revision WHERE zone_id=? ORDER BY revision_no DESC, id DESC",
                (z["id"],),
            ).fetchall()
            if not revs:
                continue
            current = revs[0]
            old = revs[1] if len(revs) > 1 else None
            grid = get_grid_row(conn, zone_id=z["id"])
            cells = build_cells(conn, {**dict(grid)}) if grid else []
            occupied = sum(1 for c in cells if c["status"] == "occupied")
            free = sum(1 for c in cells if c["status"] == "free")
            order = conn.execute(
                "SELECT id FROM mount_order WHERE zone_id=? AND status='open' ORDER BY id DESC LIMIT 1",
                (z["id"],),
            ).fetchone()
            results = {}
            if order:
                for r in conn.execute(
                    "SELECT * FROM mount_result WHERE mount_order_id=? ORDER BY id ASC",
                    (order["id"],),
                ):
                    results[(r["row_no"], r["col_no"])] = dict(r)
            need_dec = []
            for c in cells:
                if c["status"] == "occupied":
                    ex = conn.execute(
                        "SELECT need_power FROM exhibitor WHERE id=?", (c["exhibitor_id"],)
                    ).fetchone()
                    needs = bool(ex["need_power"]) if ex else False
                    dec = results.get((c["row"], c["col"]))
                    if (dec and dec["decision"] == "no_power") or (needs and c["col"] != POWER_POINT_COL):
                        need_dec.append(c["address"])
            if only_decision and not need_dec:
                continue
            matched += 1
            writer.writerow([
                snapshot_id,
                z["code"],
                old["capacity"] if old else 0,
                current["capacity"],
                occupied,
                free,
                ",".join(need_dec) if need_dec else "",
            ])
        return Response(
            content=out.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="report.csv"',
                "X-Snapshot-Id": snapshot_id,
            },
        )
    finally:
        conn.close()


class CompareRequest(BaseModel):
    from_version: int = Field(..., ge=1)
    to_version: int = Field(..., ge=1)


@router.get("/api/v1/a/cases/{case_id}/compare")
def a_compare_revisions(case_id: int, from_version: int = 1, to_version: int = 2):
    conn = get_connection()
    try:
        r1 = conn.execute(
            "SELECT * FROM case_revision WHERE case_id=? AND version_no=?",
            (case_id, from_version),
        ).fetchone()
        r2 = conn.execute(
            "SELECT * FROM case_revision WHERE case_id=? AND version_no=?",
            (case_id, to_version),
        ).fetchone()
        if not r1 or not r2:
            raise HTTPException(404, "Одна из редакций не найдена")
        diff = []
        for field in ("seats_count", "need_power", "preferred_row", "backup_row", "payload_json"):
            if r1[field] != r2[field]:
                diff.append({"field": field, "from": r1[field], "to": r2[field]})
        return {
            "case_id": case_id,
            "from_version": from_version,
            "to_version": to_version,
            "changed_fields": [d["field"] for d in diff],
            "diff": diff,
        }
    finally:
        conn.close()