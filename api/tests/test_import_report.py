from fastapi.testclient import TestClient
from api.main import app

INPUT_CSV = "code;width_m;depth_m\nH1;8;6\nH2;12;10\n"
INVALID_CSV = "code;width_m;depth_m\nH1;8;6\nH2;12;10\nH3;0;10\n"
CONFLICT_CSV = "code;width_m;depth_m\nH1;9;6\n"


def test_p04_import_flow():
    with TestClient(app) as client:
        # 1. Неверный файл: строка 4, поле width_m, причина, первые строки не попали в БД
        before = client.get("/api/v1/b/meta").json()["zones"]
        r_bad = client.post(
            "/api/v1/b/import/zones/confirm",
            json={
                "command_id": "p04-invalid-1",
                "actor": "B:curator",
                "exhibition_id": 1,
                "filename": "invalid.csv",
                "content": INVALID_CSV,
            },
        )
        assert r_bad.status_code == 422, r_bad.text
        body = r_bad.json()
        assert body["errors"][0]["row"] == 4
        assert body["errors"][0]["field"] == "width_m"
        assert "Ширина зоны должна быть больше нуля" in body["errors"][0]["reason"]
        after_bad = client.get("/api/v1/b/meta").json()["zones"]
        assert len(after_bad) == len(before)

        # 2. Предпросмотр input.csv: две корректные строки
        r_prev = client.post(
            "/api/v1/b/import/zones/preview",
            json={"filename": "input.csv", "content": INPUT_CSV, "exhibition_id": 1},
        )
        assert r_prev.status_code == 200, r_prev.text
        pdata = r_prev.json()
        assert pdata["ok"] is True
        assert pdata["rows_count"] == 2
        assert pdata["can_confirm"] is True

        # Подтверждение импорта куратором площадки
        r_ok = client.post(
            "/api/v1/b/import/zones/confirm",
            json={
                "command_id": "p04-confirm-1",
                "actor": "B:curator",
                "exhibition_id": 1,
                "filename": "input.csv",
                "content": INPUT_CSV,
            },
        )
        assert r_ok.status_code == 200, r_ok.text
        ok_data = r_ok.json()
        assert len(ok_data["created"]) == 1
        assert ok_data["created"][0]["code"] == "H2"
        assert len(ok_data["existing_same"]) == 1
        assert ok_data["existing_same"][0]["code"] == "H1"

        # 3. Повторный импорт того же файла не создаёт дублей
        r_rep = client.post(
            "/api/v1/b/import/zones/confirm",
            json={
                "command_id": "p04-confirm-2",
                "actor": "B:curator",
                "exhibition_id": 1,
                "filename": "input.csv",
                "content": INPUT_CSV,
            },
        )
        assert r_rep.status_code == 200, r_rep.text
        assert len(r_rep.json()["created"]) == 0
        assert len(r_rep.json()["existing_same"]) == 2

        # Конфликт ключа с другим содержимым отклоняется без перезаписи
        r_conf = client.post(
            "/api/v1/b/import/zones/confirm",
            json={
                "command_id": "p04-conflict-1",
                "actor": "B:curator",
                "exhibition_id": 1,
                "filename": "conflict.csv",
                "content": CONFLICT_CSV,
            },
        )
        assert r_conf.status_code == 409, r_conf.text
        assert r_conf.json()["error"] == "key_conflict"

        # Журнал импорта заполняется
        log = client.get("/api/v1/b/import/log").json()["log"]
        assert len(log) >= 3


def test_c_summary_filter_and_report_csv():
    with TestClient(app) as client:
        # C сохраняет отбор по коду
        saved = client.post(
            "/api/v1/c/filters",
            json={
                "code": "FILTER-H1",
                "profile": "C:installer",
                "filter_json": {"zone_code": "H1", "only_decision": False},
            },
        )
        assert saved.status_code == 200, saved.text

        summary = client.get("/api/v1/c/summary", params={"zone_code": "H1"})
        assert summary.status_code == 200
        sdata = summary.json()
        assert sdata["count"] == 1
        assert sdata["snapshot_id"]

        # Выгрузка report.csv по коду отбора
        rep = client.get("/api/v1/b/report.csv", params={"filter_code": "FILTER-H1"})
        assert rep.status_code == 200
        assert "zone_code" in rep.text
        assert "H1" in rep.text

        # Пустая выборка даёт только заголовок
        client.post(
            "/api/v1/c/filters",
            json={
                "code": "FILTER-EMPTY",
                "profile": "C:installer",
                "filter_json": {"zone_code": "NO-SUCH-ZONE"},
            },
        )
        rep_empty = client.get("/api/v1/b/report.csv", params={"filter_code": "FILTER-EMPTY"})
        assert rep_empty.status_code == 200
        lines = [ln for ln in rep_empty.text.strip().splitlines() if ln]
        assert len(lines) == 1
        assert "zone_code" in lines[0]