from fastapi.testclient import TestClient
from api.main import app


def test_c_orders_plan_and_mandatory_replacement():
    with TestClient(app) as client:
        # 1. В B проводим заявку CASE-001 для E4 (2 места, нужно питание):
        #    сетка H1 3x2, первая свободная пара в ряду 2 -> адреса 2-1 (питание) и 2-2 (без питания)
        appr = client.post(
            "/api/v1/b/cases/1/approve",
            json={
                "command_id": "c-test-approve-case-1",
                "actor": "B:coordinator",
                "expected_version": 1,
            },
        )
        assert appr.status_code == 200, appr.text

        # 2. В C получаем список нарядов; для опубликованной сетки должен быть открытый наряд
        orders_resp = client.get("/api/v1/c/orders")
        assert orders_resp.status_code == 200, orders_resp.text
        orders = orders_resp.json()["orders"]
        open_order = [o for o in orders if o["status"] == "open"][0]
        order_id = open_order["id"]
        basis_version = open_order["grid_revision_id"]

        # 3. План обхода: проверяем маршрут по рядам с чередованием направления и точки питания
        plan = client.get(f"/api/v1/c/orders/{order_id}/plan")
        assert plan.status_code == 200, plan.text
        pdata = plan.json()
        assert pdata["editable"] is True
        cells = {(c["row"], c["col"]): c for c in pdata["cells"]}
        assert cells[(2, 1)]["has_power"] is True
        assert cells[(2, 2)]["has_power"] is False
        assert cells[(2, 2)]["needs_power"] is True
        assert cells[(2, 2)]["is_closed_position"] is True
        # Маршрут: 1-1 (ряд 1 слева направо), затем ряд 2 справа налево (2-2, 2-1)
        route = pdata["route_order"]
        assert route.index("1-1") < route.index("2-2") < route.index("2-1")

        # 4. C пытается подтвердить место 2-2 без питания -> отказ
        conf_bad = client.post(
            f"/api/v1/c/orders/{order_id}/confirm",
            json={
                "command_id": "c-test-confirm-bad",
                "actor": "C:installer",
                "basis_version": basis_version,
                "row_no": 2,
                "col_no": 2,
                "area_ok": True,
                "power_ok": True,
                "comment": "",
            },
        )
        assert conf_bad.status_code == 409, conf_bad.text
        assert conf_bad.json()["error"] == "power_missing_use_return"

        # 5. C подтверждает место 2-1 с питанием -> успех
        conf_ok = client.post(
            f"/api/v1/c/orders/{order_id}/confirm",
            json={
                "command_id": "c-test-confirm-ok",
                "actor": "C:installer",
                "basis_version": basis_version,
                "row_no": 2,
                "col_no": 1,
                "area_ok": True,
                "power_ok": True,
                "comment": "Площадь и питание в порядке",
            },
        )
        assert conf_ok.status_code == 200, conf_ok.text

        # 6. C возвращает проблемное место 2-2 без питания
        ret = client.post(
            f"/api/v1/c/orders/{order_id}/return-no-power",
            json={
                "command_id": "c-test-return-no-power",
                "actor": "C:installer",
                "basis_version": basis_version,
                "row_no": 2,
                "col_no": 2,
                "comment": "Точка питания недоступна на 2-2",
            },
        )
        assert ret.status_code == 200, ret.text
        assert ret.json()["decision"] == "no_power"

        # 7. Решение C видно в истории B
        hist = client.get("/api/v1/b/history", params={"search": "c_return_no_power"})
        assert hist.status_code == 200
        assert any(e["action"] == "c_return_no_power" for e in hist.json()["events"])

        # 8. B публикует замену: проблемное 2-2 -> новое 3-1, закрывает старый наряд C
        repl = client.post(
            f"/api/v1/b/orders/{order_id}/publish-replacement",
            json={
                "command_id": "b-test-publish-replacement",
                "actor": "B:curator",
                "problem_row": 2,
                "problem_col": 2,
                "new_row": 3,
                "new_col": 1,
                "case_id": 1,
                "comment": "Замена 2-2 на 3-1 с питанием",
            },
        )
        assert repl.status_code == 200, repl.text
        rdata = repl.json()
        assert rdata["old_order_status"] == "closed"
        assert rdata["new_address"] == "3-1"
        new_order_id = rdata["new_order_id"]
        new_basis = rdata["new_grid_revision_id"]

        # 9. Ф-17: в старом наряде C подтверждать монтаж уже нельзя
        old_confirm = client.post(
            f"/api/v1/c/orders/{order_id}/confirm",
            json={
                "command_id": "c-test-old-order-closed",
                "actor": "C:installer",
                "basis_version": basis_version,
                "row_no": 2,
                "col_no": 1,
                "area_ok": True,
                "power_ok": True,
                "comment": "",
            },
        )
        assert old_confirm.status_code == 409
        assert old_confirm.json()["error"] == "order_closed"

        # 10. Новый наряд открыт, новое основание действует, монтаж 3-1 подтверждается
        new_plan = client.get(f"/api/v1/c/orders/{new_order_id}/plan")
        assert new_plan.status_code == 200
        assert new_plan.json()["editable"] is True
        new_conf = client.post(
            f"/api/v1/c/orders/{new_order_id}/confirm",
            json={
                "command_id": "c-test-new-confirm",
                "actor": "C:installer",
                "basis_version": new_basis,
                "row_no": 3,
                "col_no": 1,
                "area_ok": True,
                "power_ok": True,
                "comment": "Монтаж по новому адресу подтверждён",
            },
        )
        assert new_conf.status_code == 200, new_conf.text

        # 11. В A виден новый адрес 3-1 у E4
        a_case = client.get("/api/v1/a/cases/1")
        assert a_case.status_code == 200
        addresses = [a["address"] for a in a_case.json()["assigned_addresses"]]
        assert "3-1" in addresses
        assert "2-1" in addresses
        assert "2-2" not in addresses

        # 12. C4 и сводка отвечают
        handed = client.get("/api/v1/c/zones/handed")
        assert handed.status_code == 200
        summary = client.get("/api/v1/c/summary")
        assert summary.status_code == 200