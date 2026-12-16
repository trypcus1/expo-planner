import atexit
import os
import tempfile

_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
_tmp.close()
os.environ["EXPO_DB_PATH"] = _tmp.name

from fastapi.testclient import TestClient
from api.main import app
from api.db import DB_PATH


def _cleanup():
    try:
        os.unlink(_tmp.name)
    except OSError:
        pass


atexit.register(_cleanup)


def test_p01_and_block_flow():
    # убеждаемся, что используется временная БД
    assert str(DB_PATH) == _tmp.name, f"DB_PATH={DB_PATH}, expected={_tmp.name}"

    with TestClient(app) as client:
        # 1. Карта: 6 мест, последнее место ряда свободно
        r = client.get("/api/v1/b/map", params={"zone_id": 1})
        assert r.status_code == 200, r.text
        data = r.json()
        grid_id = data["grid"]["id"]
        assert data["total_count"] == 6
        last = [c for c in data["cells"] if c["row"] == 3 and c["col"] == 2][0]
        assert last["status"] == "free"

        # 2. Назначаем E2 (id=2) на последнее место ряда
        r1 = client.post(
            "/api/v1/b/assignments/assign",
            json={
                "command_id": "test-p01-assign-1",
                "actor": "B:coordinator",
                "grid_revision_id": grid_id,
                "row_no": 3,
                "col_no": 2,
                "exhibitor_id": 2,
            },
        )
        assert r1.status_code == 200, r1.text
        assign_id = r1.json()["assignment"]["assignment_id"]

        # 3. Повторное назначение другого участника на тот же адрес -> 409
        r2 = client.post(
            "/api/v1/b/assignments/assign",
            json={
                "command_id": "test-p01-assign-2",
                "actor": "B:coordinator",
                "grid_revision_id": grid_id,
                "row_no": 3,
                "col_no": 2,
                "exhibitor_id": 3,
            },
        )
        assert r2.status_code == 409, r2.text
        assert "занят" in r2.text.lower()

        # 4. Снимаем первое назначение
        r3 = client.post(
            "/api/v1/b/assignments/release",
            json={
                "command_id": "test-p01-release-1",
                "actor": "B:coordinator",
                "assignment_id": assign_id,
            },
        )
        assert r3.status_code == 200, r3.text

        # 4б. Повторная отправка той же команды идемпотентна
        r3b = client.post(
            "/api/v1/b/assignments/release",
            json={
                "command_id": "test-p01-release-1",
                "actor": "B:coordinator",
                "assignment_id": assign_id,
            },
        )
        assert r3b.status_code == 200

        # 5. Адрес снова свободен, назначаем E3
        r4 = client.post(
            "/api/v1/b/assignments/assign",
            json={
                "command_id": "test-p01-assign-3",
                "actor": "B:coordinator",
                "grid_revision_id": grid_id,
                "row_no": 3,
                "col_no": 2,
                "exhibitor_id": 3,
            },
        )
        assert r4.status_code == 200, r4.text

        # 6. История по ключу объекта содержит assign и release
        h = client.get(
            "/api/v1/b/history",
            params={"entity_type": "assignment", "entity_id": str(assign_id)},
        )
        assert h.status_code == 200
        actions = [e["action"] for e in h.json()["events"]]
        assert "assign" in actions
        assert "release" in actions

        # 7. Ф-02: первый непрерывный блок из 2 мест
        b = client.get(
            "/api/v1/b/block/propose",
            params={"grid_revision_id": grid_id, "seats_count": 2},
        )
        assert b.status_code == 200
        assert b.json()["found"] is True