import sqlite3
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from api.main import app
from api.migrate_v2 import apply_v2_migration

MIGRATION_001 = Path(__file__).resolve().parents[1] / "migrations" / "001_init.sql"


def _init_temp_db(path: str):
    conn = sqlite3.connect(path)
    try:
        conn.executescript(MIGRATION_001.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def test_v2_migration_idempotent():
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    _init_temp_db(tmp.name)

    res1 = apply_v2_migration(tmp.name, skip_backup=True)

    conn = sqlite3.connect(tmp.name)
    count1 = conn.execute("SELECT COUNT(*) FROM grid_revision").fetchone()[0]
    conn.close()

    res2 = apply_v2_migration(tmp.name, skip_backup=True)

    conn = sqlite3.connect(tmp.name)
    count2 = conn.execute("SELECT COUNT(*) FROM grid_revision").fetchone()[0]
    cols = {r[1] for r in conn.execute("PRAGMA table_info(grid_revision)")}
    conn.close()

    assert res1["applied"] and res2["applied"]
    assert count1 == count2
    assert "base_capacity" in cols
    assert "rotated_capacity" in cols
    Path(tmp.name).unlink(missing_ok=True)


def test_p02_lost_assignment_and_publish():
    with TestClient(app) as client:
        r_map = client.get("/api/v1/b/map", params={"zone_id": 1})
        assert r_map.status_code == 200, r_map.text
        grid_id = r_map.json()["grid"]["id"]

        r_assign = client.post(
            "/api/v1/b/assignments/assign",
            json={
                "command_id": "p02-assign-3-1",
                "actor": "B:coordinator",
                "grid_revision_id": grid_id,
                "row_no": 3,
                "col_no": 1,
                "exhibitor_id": 2,
            },
        )
        assert r_assign.status_code == 200, r_assign.text
        assign_id = r_assign.json()["assignment"]["assignment_id"]

        pre = client.post(
            "/api/v1/b/v2/grids/preliminary",
            json={"zone_id": 1, "force_mode": "auto"},
        )
        assert pre.status_code == 200, pre.text
        pdata = pre.json()
        assert pdata["new_capacity"] == 8
        assert pdata["new_orientation"] == "rotated"
        assert any(x["address"] == "3-1" for x in pdata["lost_assignments"])
        assert pdata["can_publish"] is False

        pub_bad = client.post(
            "/api/v1/b/v2/grids/publish",
            json={
                "command_id": "p02-publish-1",
                "actor": "B:curator",
                "zone_id": 1,
                "force_mode": "auto",
            },
        )
        assert pub_bad.status_code == 409
        assert pub_bad.json()["error"] == "lost_assignments"

        rel = client.post(
            "/api/v1/b/assignments/release",
            json={
                "command_id": "p02-release-3-1",
                "actor": "B:coordinator",
                "assignment_id": assign_id,
            },
        )
        assert rel.status_code == 200, rel.text

        pub_ok = client.post(
            "/api/v1/b/v2/grids/publish",
            json={
                "command_id": "p02-publish-2",
                "actor": "B:curator",
                "zone_id": 1,
                "force_mode": "auto",
            },
        )
        assert pub_ok.status_code == 200, pub_ok.text
        assert pub_ok.json()["capacity"] == 8
        assert pub_ok.json()["orientation"] == "rotated"


def test_p03_block_second_of_four_and_propose():
    with TestClient(app) as client:
        pub = client.post(
            "/api/v1/b/v2/grids/publish",
            json={
                "command_id": "p03-publish-v2",
                "actor": "B:curator",
                "zone_id": 1,
                "force_mode": "auto",
            },
        )
        assert pub.status_code == 200, pub.text
        gid = pub.json()["new_grid_revision_id"]

        blk = client.post(
            "/api/v1/b/v2/blocks",
            json={
                "command_id": "p03-block-1-2",
                "actor": "B:curator",
                "grid_revision_id": gid,
                "row_no": 1,
                "col_no": 2,
                "reason": "Проход",
            },
        )
        assert blk.status_code == 200, blk.text

        for idx, col in enumerate((1, 2, 3), start=1):
            r = client.post(
                "/api/v1/b/v2/blocks",
                json={
                    "command_id": f"p03-block-row2-{idx}",
                    "actor": "B:curator",
                    "grid_revision_id": gid,
                    "row_no": 2,
                    "col_no": col,
                    "reason": "Проход",
                },
            )
            assert r.status_code == 200, r.text

        b3 = client.get(
            "/api/v1/b/block/propose",
            params={"grid_revision_id": gid, "seats_count": 3},
        )
        assert b3.status_code == 200, b3.text
        assert b3.json()["found"] is False

        b2 = client.get(
            "/api/v1/b/block/propose",
            params={"grid_revision_id": gid, "seats_count": 2},
        )
        assert b2.status_code == 200, b2.text
        assert b2.json()["found"] is True
        assert b2.json()["addresses"] == ["1-3", "1-4"]