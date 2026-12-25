import tempfile
from pathlib import Path

from api.generate_mass_dataset import generate_mass_dataset


def test_mass_generator_deterministic_and_ge_100_events():
    tmp1 = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp1.close()
    tmp2 = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp2.close()

    res1 = generate_mass_dataset(tmp1.name, seed=12345, cases_count=40)
    res2 = generate_mass_dataset(tmp2.name, seed=12345, cases_count=40)

    assert res1["events_created"] >= 100
    assert res2["events_created"] == res1["events_created"]
    assert res1["cases_created"] >= 20

    import sqlite3

    def dump(path):
        conn = sqlite3.connect(path)
        try:
            rows = conn.execute(
                "SELECT entity_type, entity_id, action, occurred_at, command_id FROM event_log ORDER BY event_id"
            ).fetchall()
            return rows
        finally:
            conn.close()

    assert dump(tmp1.name) == dump(tmp2.name)
    Path(tmp1.name).unlink(missing_ok=True)
    Path(tmp2.name).unlink(missing_ok=True)
