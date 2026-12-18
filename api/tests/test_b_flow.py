from fastapi.testclient import TestClient
from api.main import app


def test_p01_and_block_flow():
    with TestClient(app) as client:
        r = client.get("/api/v1/b/map", params={"zone_id": 1})
        assert r.status_code == 200, r.text
        data = r.json()
        grid_id = data["grid"]["id"]
        assert data["total_count"] == 6
        last = [c for c in data["cells"] if c["row"] == 3 and c["col"] == 2][0]
        assert last["status"] == "free"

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

        r3 = client.post(
            "/api/v1/b/assignments/release",
            json={
                "command_id": "test-p01-release-1",
                "actor": "B:coordinator",
                "assignment_id": assign_id,
            },
        )
        assert r3.status_code == 200, r3.text

        r3b = client.post(
            "/api/v1/b/assignments/release",
            json={
                "command_id": "test-p01-release-1",
                "actor": "B:coordinator",
                "assignment_id": assign_id,
            },
        )
        assert r3b.status_code == 200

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

        h = client.get(
            "/api/v1/b/history",
            params={"entity_type": "assignment", "entity_id": str(assign_id)},
        )
        assert h.status_code == 200
        actions = [e["action"] for e in h.json()["events"]]
        assert "assign" in actions
        assert "release" in actions

        b = client.get(
            "/api/v1/b/block/propose",
            params={"grid_revision_id": grid_id, "seats_count": 2},
        )
        assert b.status_code == 200
        assert b.json()["found"] is True