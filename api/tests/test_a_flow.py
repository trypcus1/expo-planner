from fastapi.testclient import TestClient
from api.main import app


def test_a_plans_blocks_and_case_flow():
    with TestClient(app) as client:
        plans = client.get("/api/v1/a/zones/plans")
        assert plans.status_code == 200, plans.text
        pdata = plans.json()["plans"]
        assert len(pdata) >= 1
        zone_id = pdata[0]["zone_id"]

        blocks = client.get(
            f"/api/v1/a/zones/{zone_id}/blocks",
            params={"seats_count": 2, "need_power": True},
        )
        assert blocks.status_code == 200, blocks.text
        bdata = blocks.json()
        assert bdata["main_block"]["found"] is True
        assert bdata["main_block"]["need_power"] is True
        assert len(bdata["cells"]) == 6

        payload = {
            "command_id": "a-test-create-1",
            "author": "A:E4",
            "exhibitor_code": "E4",
            "positions": [
                {
                    "zone_id": zone_id,
                    "zone_code": "H1",
                    "seats_count": 2,
                    "need_power": True,
                    "preferred_row": 2,
                    "backup_row": 3,
                    "addresses": ["2-1", "2-2"],
                }
            ],
        }
        r1 = client.post("/api/v1/a/cases", json=payload)
        assert r1.status_code == 200, r1.text
        case_id = r1.json()["caseId"]
        version = r1.json()["version"]

        r1b = client.post("/api/v1/a/cases", json=payload)
        assert r1b.status_code == 200
        assert r1b.json()["caseId"] == case_id

        ret = client.post(
            f"/api/v1/b/cases/{case_id}/return",
            json={
                "command_id": "b-return-a-1",
                "actor": "B:coordinator",
                "expected_version": version,
                "reason": "Адрес 2-2 без питания: питание есть только у 2-1. Предложена замена на 3-1, 3-2",
            },
        )
        assert ret.status_code == 200, ret.text
        new_version = ret.json()["current_version"]

        det = client.get(f"/api/v1/a/cases/{case_id}")
        assert det.status_code == 200
        assert det.json()["case_record"]["state"] == "returned"
        assert det.json()["last_return"]["reason"]

        rev = client.post(
            f"/api/v1/a/cases/{case_id}/revisions",
            json={
                "command_id": "a-test-rev-1",
                "author": "A:E4",
                "expected_version": new_version,
                "positions": [
                    {
                        "zone_id": zone_id,
                        "zone_code": "H1",
                        "seats_count": 2,
                        "need_power": True,
                        "preferred_row": 3,
                        "backup_row": 2,
                        "addresses": ["3-1", "3-2"],
                    }
                ],
                "changed_fields": ["preferred_row", "addresses"],
            },
        )
        assert rev.status_code == 200, rev.text
        assert rev.json()["revision_no"] == 2
        assert rev.json()["version"] == new_version + 1

        rr = client.post(
            f"/api/v1/a/cases/{case_id}/replacement-response",
            json={
                "command_id": "a-test-resp-1",
                "author": "A:E4",
                "expected_version": new_version + 1,
                "decision": "accept",
                "comment": "Согласен на 3-1, 3-2",
            },
        )
        assert rr.status_code == 200, rr.text
        assert rr.json()["state"] == "submitted"
        assert rr.json()["version"] == new_version + 2


def test_a_list_cases_and_history_revisions():
    with TestClient(app) as client:
        cases = client.get("/api/v1/a/cases", params={"exhibitor_code": "E4"})
        assert cases.status_code == 200, cases.text
        data = cases.json()["cases"]
        assert len(data) >= 1
        cid = data[-1]["id"]
        det = client.get(f"/api/v1/a/cases/{cid}")
        assert det.status_code == 200
        assert len(det.json()["revisions"]) >= 1