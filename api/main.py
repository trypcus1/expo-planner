from datetime import datetime, timezone
from fastapi import FastAPI
from pydantic import BaseModel, Field

from api.calc import calculate_capacity_v1
from api.db import get_connection, init_db_if_needed, DB_PATH
import sqlite3

app = FastAPI(
    title="Планировщик экспозиции по зонам (Вариант 03)",
    version="1.0.0",
)

SCHEMA_VERSION = "001_init"


@app.on_event("startup")
def on_startup() -> None:
    init_db_if_needed()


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
                "SELECT command_id, action, status, created_at FROM command_log "
                "ORDER BY created_at DESC, command_id DESC LIMIT 1"
            ).fetchone()
            if row:
                last_cmd = row["command_id"]
            err = conn.execute(
                "SELECT reason FROM event_log WHERE reason IS NOT NULL "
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
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


class CalcPreviewRequest(BaseModel):
    zone_width_m: int = Field(..., gt=0, description="Ширина зоны, м")
    zone_depth_m: int = Field(..., gt=0, description="Глубина зоны, м")
    stand_width_m: int = Field(..., gt=0, description="Ширина стенда, м")
    stand_depth_m: int = Field(..., gt=0, description="Глубина стенда, м")


@app.post("/api/v1/calc/preview")
def calc_preview(req: CalcPreviewRequest):
    """
    Предпросмотр расчёта без записи в БД.
    Проверяет формат (Pydantic) и вызывает изолированное правило V1.
    """
    res = calculate_capacity_v1(
        req.zone_width_m,
        req.zone_depth_m,
        req.stand_width_m,
        req.stand_depth_m,
    )
    return res.to_dict()