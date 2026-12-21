import csv
import io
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
)

router = APIRouter(prefix="/api/v1/b/import", tags=["B: Импорт CSV"])

EXPECTED_HEADER = ["code", "width_m", "depth_m"]


def parse_zones_csv(content: str) -> dict:
    if content.startswith("\ufeff"):
        content = content[1:]
    if not content.strip():
        return {
            "valid": False,
            "rows": [],
            "errors": [{"row": 1, "field": "file", "reason": "Файл пуст"}],
        }

    reader = csv.reader(io.StringIO(content), delimiter=";")
    all_rows = list(reader)
    if not all_rows:
        return {
            "valid": False,
            "rows": [],
            "errors": [{"row": 1, "field": "file", "reason": "Файл пуст"}],
        }

    header = [c.strip() for c in all_rows[0]]
    if header != EXPECTED_HEADER:
        return {
            "valid": False,
            "rows": [],
            "errors": [
                {
                    "row": 1,
                    "field": "header",
                    "reason": f"Ожидался заголовок code;width_m;depth_m, получено: {';'.join(header)}",
                }
            ],
        }

    parsed = []
    errors = []
    for row_no, row in enumerate(all_rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != 3:
            errors.append(
                {
                    "row": row_no,
                    "field": "columns",
                    "reason": "Ожидалось 3 колонки: code;width_m;depth_m",
                    "raw": ";".join(row),
                }
            )
            continue
        code = row[0].strip()
        w_raw = row[1].strip()
        d_raw = row[2].strip()
        if not code:
            errors.append({"row": row_no, "field": "code", "reason": "Код зоны не может быть пустым", "raw": code})
            continue
        try:
            width_m = int(w_raw)
        except ValueError:
            errors.append(
                {
                    "row": row_no,
                    "field": "width_m",
                    "reason": "Ширина зоны должна быть целым числом",
                    "raw": w_raw,
                }
            )
            continue
        try:
            depth_m = int(d_raw)
        except ValueError:
            errors.append(
                {
                    "row": row_no,
                    "field": "depth_m",
                    "reason": "Глубина зоны должна быть целым числом",
                    "raw": d_raw,
                }
            )
            continue
        if width_m <= 0:
            errors.append(
                {
                    "row": row_no,
                    "field": "width_m",
                    "reason": "Ширина зоны должна быть больше нуля",
                    "raw": w_raw,
                }
            )
            continue
        if depth_m <= 0:
            errors.append(
                {
                    "row": row_no,
                    "field": "depth_m",
                    "reason": "Глубина зоны должна быть больше нуля",
                    "raw": d_raw,
                }
            )
            continue
        parsed.append(
            {
                "row": row_no,
                "code": code,
                "width_m": width_m,
                "depth_m": depth_m,
            }
        )

    return {
        "valid": len(errors) == 0,
        "rows": parsed,
        "errors": errors,
    }


def log_import(
    conn,
    filename: str,
    actor: str,
    accepted_rows: int,
    rejected_rows: int,
    reject_reason: Optional[str],
) -> int:
    cur = conn.execute(
        """INSERT INTO import_log
           (filename, actor, accepted_rows, rejected_rows, reject_reason, created_at)
           VALUES (?,?,?,?,?,?)""",
        (filename, actor, accepted_rows, rejected_rows, reject_reason, now_iso()),
    )
    return cur.lastrowid


class ImportPreviewRequest(BaseModel):
    filename: str
    content: str
    exhibition_id: int = 1


@router.post("/zones/preview")
def import_preview(req: ImportPreviewRequest):
    conn = get_connection()
    try:
        ex = conn.execute("SELECT * FROM exhibition WHERE id=?", (req.exhibition_id,)).fetchone()
        if not ex:
            raise HTTPException(404, "Выставка не найдена")
        parsed = parse_zones_csv(req.content)
        results = []
        for r in parsed["rows"]:
            existing = conn.execute(
                "SELECT id, width_m, depth_m FROM zone WHERE exhibition_id=? AND code=?",
                (req.exhibition_id, r["code"]),
            ).fetchone()
            if existing:
                if existing["width_m"] == r["width_m"] and existing["depth_m"] == r["depth_m"]:
                    status = "existing_same"
                    zone_id = existing["id"]
                else:
                    status = "conflict"
                    zone_id = existing["id"]
            else:
                status = "new"
                zone_id = None
            results.append({**r, "status": status, "existing_zone_id": zone_id})

        return {
            "ok": parsed["valid"],
            "filename": req.filename,
            "exhibition_id": req.exhibition_id,
            "exhibition_code": ex["code"],
            "rows_count": len(parsed["rows"]),
            "rows": results,
            "errors": parsed["errors"],
            "can_confirm": parsed["valid"] and len(parsed["rows"]) > 0,
            "note": "Предварительный просмотр не изменяет БД",
        }
    finally:
        conn.close()


class ImportConfirmRequest(BaseModel):
    command_id: str = Field(..., min_length=3)
    actor: str = "B:curator"
    exhibition_id: int = 1
    filename: str
    content: str


@router.post("/zones/confirm")
def import_confirm(req: ImportConfirmRequest):
    conn = get_connection()
    try:
        prev = get_idempotent(conn, req.command_id)
        if prev is not None:
            status, resp = prev
            if status == "ok":
                return resp
            return JSONResponse(status_code=409, content=resp or {"detail": "Повтор отклонённой команды"})

        ex = conn.execute("SELECT * FROM exhibition WHERE id=?", (req.exhibition_id,)).fetchone()
        if not ex:
            raise HTTPException(404, "Выставка не найдена")

        parsed = parse_zones_csv(req.content)
        if not parsed["valid"] or not parsed["rows"]:
            reason = "; ".join(
                f"строка {e['row']}, поле {e['field']}: {e['reason']}"
                for e in parsed["errors"]
            ) or "Нет корректных строк для импорта"
            log_id = log_import(
                conn,
                req.filename,
                req.actor,
                accepted_rows=0,
                rejected_rows=len(parsed["rows"]) + len(parsed["errors"]),
                reject_reason=reason,
            )
            resp = {
                "detail": "Импорт отклонён, данные не загружены",
                "error": "validation_failed",
                "errors": parsed["errors"],
                "import_log_id": log_id,
            }
            save_command(conn, req.command_id, None, req.actor, "import_zones", payload_dict(req), resp, "error")
            log_event(
                conn,
                req.actor,
                "import_log",
                str(log_id),
                "import_zones_rejected",
                None,
                resp,
                reason,
                req.command_id,
            )
            conn.commit()
            return JSONResponse(status_code=422, content=resp)

        # Проверка дублей внутри файла
        seen = {}
        intra_conflicts = []
        for r in parsed["rows"]:
            if r["code"] in seen:
                prev_r = seen[r["code"]]
                if prev_r["width_m"] != r["width_m"] or prev_r["depth_m"] != r["depth_m"]:
                    intra_conflicts.append(
                        {
                            "code": r["code"],
                            "first_row": prev_r["row"],
                            "second_row": r["row"],
                        }
                    )
            else:
                seen[r["code"]] = r

        if intra_conflicts:
            reason = "Конфликт ключей внутри файла: " + ", ".join(
                f"{c['code']} (строки {c['first_row']} и {c['second_row']})" for c in intra_conflicts
            )
            log_id = log_import(
                conn,
                req.filename,
                req.actor,
                accepted_rows=0,
                rejected_rows=len(parsed["rows"]),
                reject_reason=reason,
            )
            resp = {
                "detail": reason,
                "error": "intra_file_conflict",
                "conflicts": intra_conflicts,
                "import_log_id": log_id,
            }
            save_command(conn, req.command_id, None, req.actor, "import_zones", payload_dict(req), resp, "error")
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        # Проверка существующих зон в выбранной выставке
        conflicts = []
        existing_same = []
        new_rows = []
        for r in parsed["rows"]:
            existing = conn.execute(
                "SELECT id, width_m, depth_m FROM zone WHERE exhibition_id=? AND code=?",
                (req.exhibition_id, r["code"]),
            ).fetchone()
            if existing:
                if existing["width_m"] == r["width_m"] and existing["depth_m"] == r["depth_m"]:
                    existing_same.append(
                        {
                            "row": r["row"],
                            "code": r["code"],
                            "width_m": r["width_m"],
                            "depth_m": r["depth_m"],
                            "status": "existing_same",
                            "zone_id": existing["id"],
                        }
                    )
                else:
                    conflicts.append(
                        {
                            "row": r["row"],
                            "code": r["code"],
                            "file_width_m": r["width_m"],
                            "file_depth_m": r["depth_m"],
                            "existing_zone_id": existing["id"],
                            "existing_width_m": existing["width_m"],
                            "existing_depth_m": existing["depth_m"],
                        }
                    )
            else:
                new_rows.append(r)

        if conflicts:
            reason = "Конфликт ключа (выставка + код зоны) с другим содержимым: " + ", ".join(
                f"{c['code']} (строка {c['row']}, существующий id={c['existing_zone_id']})"
                for c in conflicts
            )
            log_id = log_import(
                conn,
                req.filename,
                req.actor,
                accepted_rows=0,
                rejected_rows=len(parsed["rows"]),
                reject_reason=reason,
            )
            resp = {
                "detail": reason,
                "error": "key_conflict",
                "conflicts": conflicts,
                "import_log_id": log_id,
            }
            save_command(conn, req.command_id, None, req.actor, "import_zones", payload_dict(req), resp, "error")
            log_event(
                conn,
                req.actor,
                "import_log",
                str(log_id),
                "import_zones_conflict",
                None,
                resp,
                reason,
                req.command_id,
            )
            conn.commit()
            return JSONResponse(status_code=409, content=resp)

        created = []
        for r in new_rows:
            cur = conn.execute(
                "INSERT INTO zone (exhibition_id, code, width_m, depth_m) VALUES (?,?,?,?)",
                (req.exhibition_id, r["code"], r["width_m"], r["depth_m"]),
            )
            created.append(
                {
                    "row": r["row"],
                    "code": r["code"],
                    "width_m": r["width_m"],
                    "depth_m": r["depth_m"],
                    "status": "created",
                    "zone_id": cur.lastrowid,
                }
            )

        accepted_rows = len(new_rows) + len(existing_same)
        log_id = log_import(
            conn,
            req.filename,
            req.actor,
            accepted_rows=accepted_rows,
            rejected_rows=0,
            reject_reason=None,
        )
        resp = {
            "ok": True,
            "filename": req.filename,
            "exhibition_id": req.exhibition_id,
            "created": created,
            "existing_same": existing_same,
            "import_log_id": log_id,
        }
        save_command(conn, req.command_id, None, req.actor, "import_zones", payload_dict(req), resp, "ok")
        log_event(
            conn,
            req.actor,
            "import_log",
            str(log_id),
            "import_zones_confirmed",
            None,
            resp,
            f"Импорт {req.filename}: принято {accepted_rows}, создано {len(created)}, уже существовало {len(existing_same)}",
            req.command_id,
        )
        conn.commit()
        return resp
    finally:
        conn.close()


@router.get("/log")
def import_log_list(limit: int = 50):
    conn = get_connection()
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM import_log ORDER BY id DESC LIMIT ?", (limit,)
            )
        ]
        return {"log": rows, "count": len(rows)}
    finally:
        conn.close()