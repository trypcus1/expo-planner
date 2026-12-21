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
    build_cells,
)

router = APIRouter(prefix="/api/v1/c", tags=["C: Бюро монтажа"])
b_orders_router = APIRouter(prefix="/api/v1/b", tags=["B: Наряды и замена"])

POWER_POINT_COL = 1


def ensure_open_order(conn, zone_id: int, grid_revision_id: int):
    row = conn.execute(
        """SELECT * FROM mount_order
           WHERE zone_id=? AND grid_revision_id=? AND status='open'
           ORDER BY id DESC LIMIT 1""",
        (zone_id, grid_revision_id),
    ).fetchone()
    if row:
        return dict(row)
    now = now_iso()
    cur = conn.execute(
        "INSERT INTO mount_order (grid_revision_id, zone_id, status, created_at) VALUES (?,?, 'open', ?)",
        (grid_revision_id, zone_id, now),
    )
    conn.commit()
    return {
        "id": cur.lastrowid,
        "grid_revision_id": grid_revision_id,
        "zone_id": zone_id,
        "status": "open",
        "created_at": now,
        "closed_at": None,
    }


def latest_results_for_order(conn, order_id: int):
    rows = conn.execute(
        """SELECT * FROM mount_result
           WHERE mount_order_id=?
           ORDER BY id ASC""",
        (order_id,),
    ).fetchall()
    res = {}
    for r in rows:
        res[(r["row_no"], r["col_no"])] = dict(r)
    return res


def build_plan_payload(conn, order_id: int):
    order = conn.execute(
        """SELECT mo.*, z.code AS zone_code, z.width_m AS zone_width_m, z.depth_m AS zone_depth_m,
                  z.exhibition_id, e.code AS exhibition_code,
                  gr.orientation, gr.rows_count, gr.cols_count, gr.capacity,
                  gr.revision_no, gr.status AS grid_status, gr.published_at,
                  st.code AS stand_type_code, st.width_m AS stand_width_m, st.depth_m AS stand_depth_m
           FROM mount_order mo
           JOIN zone z ON z.id = mo.zone_id
           JOIN exhibition e ON e.id = z.exhibition_id
           JOIN grid_revision gr ON gr.id = mo.grid_revision_id
           JOIN stand_type st ON st.id = gr.stand_type_id
           WHERE mo.id=?""",
        (order_id,),
    ).fetchone()
    if not order:
        raise HTTPException(404, "Наряд не найден")

    grid_row = dict(order)
    grid_row["id"] = order["grid_revision_id"]
    cells = build_cells(conn, grid_row)
    exhibitors = {
        r["id"]: dict(r)
        for r in conn.execute("SELECT id, code, name, need_power FROM exhibitor")
    }
    results = latest_results_for_order(conn, order_id)

    occupied = [c for c in cells if c["status"] == "occupied"]
    occupied.sort(key=lambda c: c["row"])
    route_ordered = []
    rows_map = {}
    for c in occupied:
        rows_map.setdefault(c["row"], []).append(c)
    for row_no in sorted(rows_map.keys()):
        row_cells = rows_map[row_no]
        if row_no % 2 == 1:
            row_cells.sort(key=lambda c: c["col"])
        else:
            row_cells.sort(key=lambda c: c["col"], reverse=True)
        route_ordered.extend(row_cells)

    route_index_map = {}
    route_text_lines = []
    for idx, c in enumerate(route_ordered, start=1):
        route_index_map[(c["row"], c["col"])] = idx
        route_text_lines.append(f"{idx}. Ряд {c['row']}, колонка {c['col']} (адрес {c['address']}, {c['exhibitor_code'] or ''})")

    enriched_cells = []
    for c in cells:
        ex = exhibitors.get(c["exhibitor_id"]) if c["exhibitor_id"] else None
        has_power = c["col"] == POWER_POINT_COL
        needs_power = bool(ex["need_power"]) if ex else False
        res = results.get((c["row"], c["col"]))
        decision = res["decision"] if res else None
        power_ok = (not needs_power) or has_power
        is_closed_position = (
            (decision == "no_power")
            or (c["status"] == "occupied" and needs_power and not has_power)
        )
        ec = dict(c)
        ec.update(
            {
                "has_power": has_power,
                "needs_power": needs_power,
                "power_ok": power_ok,
                "route_index": route_index_map.get((c["row"], c["col"])),
                "result_decision": decision,
                "result_comment": res["comment"] if res else None,
                "is_closed_position": is_closed_position,
                "editable": order["status"] == "open",
            }
        )
        enriched_cells.append(ec)

    return {
        "order": dict(order),
        "basis_version": order["grid_revision_id"],
        "editable": order["status"] == "open",
        "closed_reason": None if order["status"] == "open" else "Наряд закрыт для правок",
        "power_point_col": POWER_POINT_COL,
        "cells": enriched_cells,
        "route_order": [f"{c['row']}-{c['col']}" for c in route_ordered],
        "route_text": "\n".join(route_text_lines) if route_text_lines else "Занятых стендов нет",
        "results": [
            dict(r) for r in results.values()
        ],
    }


@router.get("/orders")
def c_list_orders():
    conn = get_connection()
    try:
        zones = [dict(r) for r in conn.execute("SELECT * FROM zone WHERE is_active=1 ORDER BY id")]
        for z in zones:
            grid = get_grid_row(conn, zone_id=z["id"])
            if grid:
                ensure_open_order(conn, z["id"], grid["id"])
        orders = conn.execute(
            """SELECT mo.*, z.code AS zone_code, z.width_m AS zone_width_m, z.depth_m AS zone_depth_m,
                      gr.orientation, gr.rows_count, gr.cols_count, gr.capacity,
                      gr.revision_no, gr.status AS grid_status
               FROM mount_order mo
               JOIN zone z ON z.id = mo.zone_id
               JOIN grid_revision gr ON gr.id = mo.grid_revision_id
               ORDER BY mo.id DESC"""
        ).fetchall()
        result = []
        for o in orders:
            od = dict(o)
            counts = conn.execute(
                """SELECT decision, COUNT(*) AS cnt
                   FROM mount_result
                   WHERE mount_order_id=?
                   GROUP BY decision""",
                (od["id"],),
            ).fetchall()
            cmap = {r["decision"]: r["cnt"] for r in counts}
            od["confirmed_count"] = cmap.get("confirmed", 0)
            od["no_power_count"] = cmap.get("no_power", 0)
            od["occupied_count"] = conn.execute(
                "SELECT COUNT(*) FROM assignment WHERE grid_revision_id=? AND status='active'",
                (od["grid_revision_id"],),
            ).fetchone()[0]
            result.append(od)
        return {"orders": result}
    finally:
        conn.close()


@router.get("/orders/{order_id}/plan")
def c_order_plan(order_id: int):
    conn = get_connection()
    try:
        return build_plan_payload(conn, order_id)
    finally:
        conn.close()


class CConfirmRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "C:installer"
    basis_version: int
    row_no: int = Field(..., gt=0)
    col_no: int = Field(..., gt=0)
    area_ok: bool = True
    power_ok: bool = True
    comment: str = ""


@router.post("/orders/{order_id}/confirm")
def c_confirm(order_id: int, req: CConfirmRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        order = conn.execute("SELECT * FROM mount_order WHERE id=?", (order_id,)).fetchone()
        if not order:
            raise HTTPException(404, "Наряд не найден")
        if order["status"] != "open":
            resp = {
                "detail": "Наряд закрыт для правок",
                "error": "order_closed",
                "order_status": order["status"],
            }
            save_command(conn, req.command_id, None, req.actor, "c_confirm", payload_dict(req), resp, "error")
            log_event(conn, req.actor, "mount_order", str(order_id), "c_confirm_refused_closed", None, resp, resp["detail"], req.command_id)
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        if req.basis_version != order["grid_revision_id"]:
            resp = {
                "detail": f"Устаревшая версия основания: ожидалась {order['grid_revision_id']}, передана {req.basis_version}",
                "error": "stale_basis",
                "current_basis_version": order["grid_revision_id"],
            }
            save_command(conn, req.command_id, None, req.actor, "c_confirm", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        ass = conn.execute(
            """SELECT a.*, e.code AS ecode, e.name AS ename, e.need_power
               FROM assignment a JOIN exhibitor e ON e.id = a.exhibitor_id
               WHERE a.grid_revision_id=? AND a.row_no=? AND a.col_no=? AND a.status='active'""",
            (order["grid_revision_id"], req.row_no, req.col_no),
        ).fetchone()
        if not ass:
            raise HTTPException(404, "Активное назначение по адресу не найдено")

        has_power = req.col_no == POWER_POINT_COL
        if ass["need_power"] and not has_power:
            resp = {
                "detail": f"У адреса {req.row_no}-{req.col_no} нет требуемого питания; верните место без питания",
                "error": "power_missing_use_return",
                "address": f"{req.row_no}-{req.col_no}",
            }
            save_command(conn, req.command_id, None, req.actor, "c_confirm", payload_dict(req), resp, "error")
            log_event(conn, req.actor, "assignment", str(ass["id"]), "c_confirm_refused_no_power", None, resp, resp["detail"], req.command_id)
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        if not req.area_ok:
            resp = {"detail": "Проверка площади не пройдена", "error": "area_not_ok"}
            save_command(conn, req.command_id, None, req.actor, "c_confirm", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        cur = conn.execute(
            """INSERT INTO mount_result
               (mount_order_id, grid_revision_id, row_no, col_no, exhibitor_id,
                decision, comment, basis_version, actor, created_at)
               VALUES (?,?,?,?,?, 'confirmed', ?, ?, ?, ?)""",
            (
                order_id,
                order["grid_revision_id"],
                req.row_no,
                req.col_no,
                ass["exhibitor_id"],
                req.comment or "Площадь и питание проверены",
                order["grid_revision_id"],
                req.actor,
                now_iso(),
            ),
        )
        res_id = cur.lastrowid
        resp = {
            "ok": True,
            "result_id": res_id,
            "order_id": order_id,
            "basis_version": order["grid_revision_id"],
            "address": f"{req.row_no}-{req.col_no}",
            "decision": "confirmed",
        }
        save_command(conn, req.command_id, None, req.actor, "c_confirm", payload_dict(req), resp, "ok")
        log_event(
            conn,
            req.actor,
            "mount_result",
            str(res_id),
            "c_confirm_mount",
            None,
            resp,
            f"Адрес {req.row_no}-{req.col_no} подтверждён монтажником",
            req.command_id,
        )
        conn.commit()
        return resp
    finally:
        conn.close()


class CReturnNoPowerRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "C:installer"
    basis_version: int
    row_no: int = Field(..., gt=0)
    col_no: int = Field(..., gt=0)
    comment: str = Field(..., min_length=2)


@router.post("/orders/{order_id}/return-no-power")
def c_return_no_power(order_id: int, req: CReturnNoPowerRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        order = conn.execute("SELECT * FROM mount_order WHERE id=?", (order_id,)).fetchone()
        if not order:
            raise HTTPException(404, "Наряд не найден")
        if order["status"] != "open":
            resp = {
                "detail": "Наряд закрыт для правок",
                "error": "order_closed",
                "order_status": order["status"],
            }
            save_command(conn, req.command_id, None, req.actor, "c_return_no_power", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)
        if req.basis_version != order["grid_revision_id"]:
            resp = {
                "detail": f"Устаревшая версия основания: ожидалась {order['grid_revision_id']}, передана {req.basis_version}",
                "error": "stale_basis",
                "current_basis_version": order["grid_revision_id"],
            }
            save_command(conn, req.command_id, None, req.actor, "c_return_no_power", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        ass = conn.execute(
            """SELECT a.*, e.code AS ecode, e.name AS ename, e.need_power
               FROM assignment a JOIN exhibitor e ON e.id = a.exhibitor_id
               WHERE a.grid_revision_id=? AND a.row_no=? AND a.col_no=? AND a.status='active'""",
            (order["grid_revision_id"], req.row_no, req.col_no),
        ).fetchone()
        if not ass:
            raise HTTPException(404, "Активное назначение по адресу не найдено")

        cur = conn.execute(
            """INSERT INTO mount_result
               (mount_order_id, grid_revision_id, row_no, col_no, exhibitor_id,
                decision, comment, basis_version, actor, created_at)
               VALUES (?,?,?,?,?, 'no_power', ?, ?, ?, ?)""",
            (
                order_id,
                order["grid_revision_id"],
                req.row_no,
                req.col_no,
                ass["exhibitor_id"],
                req.comment,
                order["grid_revision_id"],
                req.actor,
                now_iso(),
            ),
        )
        res_id = cur.lastrowid
        resp = {
            "ok": True,
            "result_id": res_id,
            "order_id": order_id,
            "basis_version": order["grid_revision_id"],
            "address": f"{req.row_no}-{req.col_no}",
            "decision": "no_power",
        }
        save_command(conn, req.command_id, None, req.actor, "c_return_no_power", payload_dict(req), resp, "ok")
        log_event(
            conn,
            req.actor,
            "mount_result",
            str(res_id),
            "c_return_no_power",
            None,
            resp,
            f"Возврат без питания по адресу {req.row_no}-{req.col_no}: {req.comment}",
            req.command_id,
        )
        conn.commit()
        return resp
    finally:
        conn.close()


@router.get("/zones/handed")
def c_handed_zones():
    conn = get_connection()
    try:
        zones = [dict(r) for r in conn.execute("SELECT * FROM zone WHERE is_active=1 ORDER BY id")]
        out = []
        for z in zones:
            grid = get_grid_row(conn, zone_id=z["id"])
            if not grid:
                continue
            order = ensure_open_order(conn, z["id"], grid["id"])
            plan = build_plan_payload(conn, order["id"])
            occupied = [c for c in plan["cells"] if c["status"] == "occupied"]
            blocking = []
            confirmed = 0
            no_power = 0
            for c in plan["cells"]:
                if c.get("result_decision") == "confirmed":
                    confirmed += 1
                if c.get("result_decision") == "no_power":
                    no_power += 1
                if c["status"] == "occupied" and (
                    c.get("result_decision") == "no_power"
                    or (c.get("needs_power") and not c.get("has_power"))
                ):
                    blocking.append(c["address"])
            out.append(
                {
                    "zone_id": z["id"],
                    "zone_code": z["code"],
                    "order_id": order["id"],
                    "order_status": order["status"],
                    "grid_revision_id": grid["id"],
                    "occupied_count": len(occupied),
                    "confirmed_count": confirmed,
                    "no_power_count": no_power,
                    "blocking_addresses": blocking,
                    "accepted": len(blocking) == 0 and (len(occupied) == 0 or confirmed >= len(occupied)),
                }
            )
        return {"zones": out}
    finally:
        conn.close()


@router.get("/summary")
def c_summary(only_decision: bool = False, zone_code: Optional[str] = None):
    conn = get_connection()
    try:
        snapshot_id = now_iso()
        zones = [dict(r) for r in conn.execute("SELECT * FROM zone WHERE is_active=1 ORDER BY id")]
        out = []
        for z in zones:
            if zone_code and z["code"] != zone_code:
                continue
            revs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM grid_revision WHERE zone_id=? ORDER BY revision_no DESC, id DESC",
                    (z["id"],),
                )
            ]
            if not revs:
                continue
            current = revs[0]
            old = revs[1] if len(revs) > 1 else None
            grid = get_grid_row(conn, zone_id=z["id"])
            cells = build_cells(conn, {**grid, "id": grid["id"]}) if grid else []
            occupied = sum(1 for c in cells if c["status"] == "occupied")
            free = sum(1 for c in cells if c["status"] == "free")
            order = ensure_open_order(conn, z["id"], grid["id"]) if grid else None
            results = latest_results_for_order(conn, order["id"]) if order else {}
            need_decision = []
            decision_details = []
            for c in cells:
                if c["status"] == "occupied":
                    ex = conn.execute(
                        "SELECT need_power, code, name FROM exhibitor WHERE id=?",
                        (c["exhibitor_id"],),
                    ).fetchone()
                    needs = bool(ex["need_power"]) if ex else False
                    dec = results.get((c["row"], c["col"]))
                    has_power = c["col"] == POWER_POINT_COL
                    if (dec and dec["decision"] == "no_power") or (needs and not has_power):
                        need_decision.append(c["address"])
                        decision_details.append(
                            {
                                "address": c["address"],
                                "row": c["row"],
                                "col": c["col"],
                                "exhibitor_code": c["exhibitor_code"],
                                "exhibitor_name": c["exhibitor_name"],
                                "needs_power": needs,
                                "has_power": has_power,
                                "decision": dec["decision"] if dec else "pending",
                            }
                        )
            if only_decision and not need_decision:
                continue
            out.append(
                {
                    "zone_id": z["id"],
                    "zone_code": z["code"],
                    "old_capacity": old["capacity"] if old else 0,
                    "new_capacity": current["capacity"],
                    "occupied": occupied,
                    "free": free,
                    "addresses_requiring_decision": sorted(need_decision),
                    "decision_details": decision_details,
                }
            )
        return {
            "snapshot_id": snapshot_id,
            "filter": {"only_decision": only_decision, "zone_code": zone_code},
            "summary": out,
            "count": len(out),
        }
    finally:
        conn.close()
        

class BReplacementRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:curator"
    problem_row: int = Field(..., gt=0)
    problem_col: int = Field(..., gt=0)
    new_row: int = Field(..., gt=0)
    new_col: int = Field(..., gt=0)
    case_id: Optional[int] = None
    comment: str = ""


@b_orders_router.post("/orders/{order_id}/publish-replacement")
def b_publish_replacement(order_id: int, req: BReplacementRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        order = conn.execute("SELECT * FROM mount_order WHERE id=?", (order_id,)).fetchone()
        if not order:
            raise HTTPException(404, "Наряд не найден")
        if order["status"] != "open":
            resp = {"detail": "Наряд уже закрыт", "error": "order_already_closed"}
            save_command(conn, req.command_id, req.case_id, req.actor, "b_publish_replacement", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        old_grid = conn.execute("SELECT * FROM grid_revision WHERE id=?", (order["grid_revision_id"],)).fetchone()
        if not old_grid:
            raise HTTPException(404, "Редакция сетки не найдена")

        prob_ass = conn.execute(
            """SELECT * FROM assignment
               WHERE grid_revision_id=? AND row_no=? AND col_no=? AND status='active'""",
            (order["grid_revision_id"], req.problem_row, req.problem_col),
        ).fetchone()
        if not prob_ass:
            raise HTTPException(404, "Проблемное назначение не найдено")
        exhibitor_id = prob_ass["exhibitor_id"]

        if not (1 <= req.new_row <= old_grid["rows_count"] and 1 <= req.new_col <= old_grid["cols_count"]):
            resp = {"detail": "Новый адрес вне границ сетки", "error": "out_of_bounds"}
            save_command(conn, req.command_id, req.case_id, req.actor, "b_publish_replacement", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=400, content=resp)

        existing_new = conn.execute(
            """SELECT id FROM assignment
               WHERE grid_revision_id=? AND row_no=? AND col_no=? AND status='active'""",
            (order["grid_revision_id"], req.new_row, req.new_col),
        ).fetchone()
        if existing_new or (req.new_row == req.problem_row and req.new_col == req.problem_col):
            resp = {"detail": f"Новый адрес {req.new_row}-{req.new_col} уже занят", "error": "new_address_occupied"}
            save_command(conn, req.command_id, req.case_id, req.actor, "b_publish_replacement", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        max_rev = conn.execute(
            "SELECT COALESCE(MAX(revision_no), 0) FROM grid_revision WHERE zone_id=?",
            (old_grid["zone_id"],),
        ).fetchone()[0]
        now = now_iso()
        cur = conn.execute(
            """INSERT INTO grid_revision
               (zone_id, stand_type_id, orientation, rows_count, cols_count, capacity,
                revision_no, status, created_at, published_at)
               VALUES (?,?,?,?,?,?,?, 'published', ?, ?)""",
            (
                old_grid["zone_id"],
                old_grid["stand_type_id"],
                old_grid["orientation"],
                old_grid["rows_count"],
                old_grid["cols_count"],
                old_grid["capacity"],
                max_rev + 1,
                now,
                now,
            ),
        )
        new_grid_id = cur.lastrowid
        conn.execute(
            "UPDATE grid_revision SET status='archived' WHERE id=?",
            (order["grid_revision_id"],),
        )

        active_assignments = conn.execute(
            "SELECT * FROM assignment WHERE grid_revision_id=? AND status='active'",
            (order["grid_revision_id"],),
        ).fetchall()
        for a in active_assignments:
            if a["id"] == prob_ass["id"]:
                conn.execute(
                    "UPDATE assignment SET status='released', released_at=? WHERE id=?",
                    (now, a["id"]),
                )
            else:
                conn.execute(
                    """INSERT INTO assignment
                       (grid_revision_id, row_no, col_no, exhibitor_id, status, created_at)
                       VALUES (?,?,?,?, 'active', ?)""",
                    (new_grid_id, a["row_no"], a["col_no"], a["exhibitor_id"], now),
                )
        new_assign_cur = conn.execute(
            """INSERT INTO assignment
               (grid_revision_id, row_no, col_no, exhibitor_id, status, created_at)
               VALUES (?,?,?,?, 'active', ?)""",
            (new_grid_id, req.new_row, req.new_col, exhibitor_id, now),
        )
        new_assign_id = new_assign_cur.lastrowid

        conn.execute(
            "UPDATE mount_order SET status='closed', closed_at=? WHERE id=?",
            (now, order_id),
        )
        new_order_cur = conn.execute(
            "INSERT INTO mount_order (grid_revision_id, zone_id, status, created_at) VALUES (?,?, 'open', ?)",
            (new_grid_id, old_grid["zone_id"], now),
        )
        new_order_id = new_order_cur.lastrowid

        if req.case_id:
            c = conn.execute("SELECT * FROM case_record WHERE id=?", (req.case_id,)).fetchone()
            if c:
                new_ver = c["current_version"] + 1
                conn.execute(
                    "UPDATE case_record SET state='approved', current_version=?, updated_at=? WHERE id=?",
                    (new_ver, now, req.case_id),
                )

        resp = {
            "ok": True,
            "old_order_id": order_id,
            "old_order_status": "closed",
            "new_order_id": new_order_id,
            "new_grid_revision_id": new_grid_id,
            "released_address": f"{req.problem_row}-{req.problem_col}",
            "new_address": f"{req.new_row}-{req.new_col}",
            "exhibitor_id": exhibitor_id,
            "new_assignment_id": new_assign_id,
        }
        save_command(conn, req.command_id, req.case_id, req.actor, "b_publish_replacement", payload_dict(req), resp, "ok")
        log_event(conn, req.actor, "assignment", str(prob_ass["id"]), "b_release_problem_address", None, {"address": f"{req.problem_row}-{req.problem_col}"}, req.comment, req.command_id)
        log_event(conn, req.actor, "assignment", str(new_assign_id), "b_assign_replacement", None, {"address": f"{req.new_row}-{req.new_col}", "exhibitor_id": exhibitor_id}, req.comment, req.command_id)
        log_event(conn, req.actor, "mount_order", str(order_id), "b_close_old_order", {"status": "open"}, {"status": "closed"}, req.comment, req.command_id)
        log_event(conn, req.actor, "mount_order", str(new_order_id), "b_open_new_order", None, {"status": "open", "grid_revision_id": new_grid_id}, req.comment, req.command_id)
        log_event(conn, req.actor, "grid_revision", str(new_grid_id), "b_publish_new_revision", {"old_grid_revision_id": order["grid_revision_id"]}, {"new_grid_revision_id": new_grid_id, "revision_no": max_rev + 1}, req.comment, req.command_id)
        conn.commit()
        return resp
    finally:
        conn.close()