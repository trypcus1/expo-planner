"""
Генератор массового набора данных для испытаний (раздел 2 ТЗ).
Создаёт синтетические дела, назначения, наряды, решения и журнал событий
(не менее 100 связанных событий) без данных реальных людей.
Детерминирован по начальному числу seed.
"""

import argparse
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.migrate_v2 import apply_v2_migration

BASE_DIR = Path(__file__).resolve().parent
INIT_SQL = BASE_DIR / "migrations" / "001_init.sql"
V2_SQL = BASE_DIR / "migrations" / "002_v2.sql"


def _ensure_schema(db_path: Path):
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(INIT_SQL.read_text(encoding="utf-8"))
        if V2_SQL.exists():
            conn.executescript(V2_SQL.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
    apply_v2_migration(db_path, skip_backup=True)


def generate_mass_dataset(db_path: str | Path, seed: int = 20261224, cases_count: int = 40) -> dict:
    path = Path(db_path)
    if path.exists():
        path.unlink()
    _ensure_schema(path)

    rnd = random.Random(seed)
    base_time = datetime(2026, 5, 1, 9, 0, 0, tzinfo=timezone.utc)
    now_iso = lambda offset_sec: (base_time + timedelta(seconds=offset_sec)).isoformat()

    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            "INSERT INTO exhibition (code, name, date_start, date_end) VALUES (?,?,?,?)",
            ("EXPO-MASS", "Массовая выставка (синтетика)", "2026-05-01", "2026-05-10"),
        )
        exhibition_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO zone (exhibition_id, code, width_m, depth_m) VALUES (?,?,?,?)",
            (exhibition_id, "M-H1", 20, 12),
        )
        zone_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO stand_type (code, width_m, depth_m) VALUES (?,?,?)",
            ("STD-M-3x2", 3, 2),
        )
        stand_type_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """INSERT INTO grid_revision
               (zone_id, stand_type_id, orientation, rows_count, cols_count, capacity,
                revision_no, status, created_at, published_at, base_capacity, rotated_capacity)
               VALUES (?,?, 'normal', 6, 6, 36, 1, 'published', ?, ?, 36, 48)""",
            (zone_id, stand_type_id, now_iso(0), now_iso(0)),
        )
        grid_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO mount_order (grid_revision_id, zone_id, status, created_at) VALUES (?,?, 'open', ?)",
            (grid_id, zone_id, now_iso(0)),
        )

        exhibitor_ids = []
        for i in range(1, cases_count + 1):
            code = f"ORG-{i:03d}"
            name = f"Синтетическая организация {i:03d}"
            need_power = 1 if i % 2 == 0 else 0
            conn.execute(
                "INSERT INTO exhibitor (code, name, need_power) VALUES (?,?,?)",
                (code, name, need_power),
            )
            exhibitor_ids.append((conn.execute("SELECT last_insert_rowid()").fetchone()[0], code, need_power))

        events_created = 0
        cases_created = 0
        assignments_created = 0
        cmd_seq = 0
        used_positions = set()

        for i in range(1, cases_count + 1):
            ex_id, ex_code, need_power = exhibitor_ids[i - 1]
            case_code = f"CASE-M-{i:03d}"
            offset = i * 120
            conn.execute(
                """INSERT INTO case_record
                   (case_code, exhibitor_id, zone_id, current_version, state, created_at, updated_at)
                   VALUES (?,?,?,1,'submitted',?,?)""",
                (case_code, ex_id, zone_id, now_iso(offset), now_iso(offset)),
            )
            case_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            cases_created += 1

            seats = rnd.choice([1, 2, 3])
            payload = {"seats_count": seats, "need_power": need_power, "zone_code": "M-H1"}
            conn.execute(
                """INSERT INTO case_revision
                   (case_id, version_no, seats_count, need_power, preferred_row, backup_row,
                    payload_json, created_by, created_at)
                   VALUES (?,1,?,?,?,?,?,?,?)""",
                (
                    case_id,
                    seats,
                    need_power,
                    min(6, rnd.randint(1, 6)),
                    min(6, rnd.randint(1, 6)),
                    str(payload),
                    f"A:{ex_code}",
                    now_iso(offset),
                ),
            )

            cmd_seq += 1
            cmd_id = f"mass-cmd-{seed}-{cmd_seq:04d}"
            conn.execute(
                """INSERT INTO command_log
                   (command_id, case_id, actor, action, payload_json, response_json, status, created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    cmd_id,
                    case_id,
                    f"A:{ex_code}",
                    "a_create_case",
                    str(payload),
                    str({"caseId": case_id, "state": "submitted"}),
                    "ok",
                    now_iso(offset + 5),
                ),
            )
            conn.execute(
                """INSERT INTO event_log
                   (occurred_at, actor_profile, entity_type, entity_id, action,
                    old_state_json, new_state_json, reason, command_id)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    now_iso(offset + 5),
                    f"A:{ex_code}",
                    "case_record",
                    str(case_id),
                    "a_create_case",
                    None,
                    str({"case_code": case_code, "version": 1}),
                    None,
                    cmd_id,
                ),
            )
            events_created += 1

            # Часть дел возвращается из B и отправляется исправлением
            if i % 3 == 0:
                cmd_seq += 1
                cmd_ret = f"mass-cmd-{seed}-{cmd_seq:04d}"
                conn.execute(
                    """INSERT INTO command_log
                       (command_id, case_id, actor, action, payload_json, response_json, status, created_at)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        cmd_ret,
                        case_id,
                        "B:coordinator",
                        "case_return",
                        str({"expected_version": 1}),
                        str({"state": "returned", "current_version": 2}),
                        "ok",
                        now_iso(offset + 20),
                    ),
                )
                conn.execute(
                    """INSERT INTO event_log
                       (occurred_at, actor_profile, entity_type, entity_id, action,
                        old_state_json, new_state_json, reason, command_id)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        now_iso(offset + 20),
                        "B:coordinator",
                        "case_record",
                        str(case_id),
                        "return_for_correction",
                        str({"state": "submitted", "version": 1}),
                        str({"state": "returned", "version": 2}),
                        "Синтетическое замечание: проверьте питание",
                        cmd_ret,
                    ),
                )
                events_created += 1
                conn.execute(
                    "UPDATE case_record SET state='returned', current_version=2, updated_at=? WHERE id=?",
                    (now_iso(offset + 20), case_id),
                )
                cmd_seq += 1
                cmd_resub = f"mass-cmd-{seed}-{cmd_seq:04d}"
                conn.execute(
                    """INSERT INTO case_revision
                       (case_id, version_no, seats_count, need_power, preferred_row, backup_row,
                        payload_json, changed_fields_json, created_by, created_at)
                       VALUES (?,2,?,?,?,?,?,?,?,?)""",
                    (
                        case_id,
                        seats,
                        need_power,
                        min(6, rnd.randint(1, 6)),
                        min(6, rnd.randint(1, 6)),
                        str(payload),
                        '["preferred_row","addresses"]',
                        f"A:{ex_code}",
                        now_iso(offset + 25),
                    ),
                )
                conn.execute(
                    """INSERT INTO command_log
                       (command_id, case_id, actor, action, payload_json, response_json, status, created_at)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        cmd_resub,
                        case_id,
                        f"A:{ex_code}",
                        "a_resubmit_revision",
                        str({"expected_version": 2}),
                        str({"state": "submitted", "current_version": 3}),
                        "ok",
                        now_iso(offset + 25),
                    ),
                )
                conn.execute(
                    """INSERT INTO event_log
                       (occurred_at, actor_profile, entity_type, entity_id, action,
                        old_state_json, new_state_json, reason, command_id)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        now_iso(offset + 25),
                        f"A:{ex_code}",
                        "case_record",
                        str(case_id),
                        "a_resubmit_revision",
                        str({"state": "returned", "version": 2}),
                        str({"state": "submitted", "version": 3}),
                        "Исправление после замечания B",
                        cmd_resub,
                    ),
                )
                events_created += 1
                conn.execute(
                    "UPDATE case_record SET state='submitted', current_version=3, updated_at=? WHERE id=?",
                    (now_iso(offset + 25), case_id),
                )

            # Часть дел проводится и назначается на места
            if i % 2 == 1:
                candidates = []
                for r in range(1, 7):
                    for c in range(1, 6):
                        if (r, c) not in used_positions:
                            candidates.append((r, c))
                rnd.shuffle(candidates)
                seats_to_assign = min(seats, 2, len(candidates))
                placed = []
                for pos in candidates:
                    if len(placed) >= seats_to_assign:
                        break
                    placed.append(pos)
                for (row_no, col_no) in placed:
                    used_positions.add((row_no, col_no))
                    conn.execute(
                        """INSERT INTO assignment
                           (grid_revision_id, row_no, col_no, exhibitor_id, status, created_at, case_id, pinned)
                           VALUES (?,?,?,?, 'active', ?, ?, 1)""",
                        (grid_id, row_no, col_no, ex_id, now_iso(offset + 30), case_id),
                    )
                    assign_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                    assignments_created += 1
                    cmd_seq += 1
                    cmd_as = f"mass-cmd-{seed}-{cmd_seq:04d}"
                    conn.execute(
                        """INSERT INTO command_log
                           (command_id, case_id, actor, action, payload_json, response_json, status, created_at)
                           VALUES (?,?,?,?,?,?,?,?)""",
                        (
                            cmd_as,
                            case_id,
                            "B:coordinator",
                            "case_approve",
                            str({"row_no": row_no, "col_no": col_no}),
                            str({"assignment_id": assign_id}),
                            "ok",
                            now_iso(offset + 30),
                        ),
                    )
                    conn.execute(
                        """INSERT INTO event_log
                           (occurred_at, actor_profile, entity_type, entity_id, action,
                            old_state_json, new_state_json, reason, command_id)
                           VALUES (?,?,?,?,?,?,?,?,?)""",
                        (
                            now_iso(offset + 30),
                            "B:coordinator",
                            "assignment",
                            str(assign_id),
                            "approve_and_assign",
                            None,
                            str({"address": f"{row_no}-{col_no}", "case_id": case_id}),
                            None,
                            cmd_as,
                        ),
                    )
                    events_created += 1
                        
                if placed:
                    conn.execute(
                        "UPDATE case_record SET state='approved', current_version=3, updated_at=? WHERE id=?",
                        (now_iso(offset + 35), case_id),
                    )
                # Решение монтажника по некоторым делам
                if placed and i % 4 == 1:
                    m_row, m_col = placed[0]
                    cmd_seq += 1
                    cmd_c = f"mass-cmd-{seed}-{cmd_seq:04d}"
                    decision = "confirmed" if m_col == 1 else "no_power"
                    conn.execute(
                        """INSERT INTO mount_result
                           (mount_order_id, grid_revision_id, row_no, col_no, exhibitor_id,
                            decision, comment, basis_version, actor, created_at)
                           VALUES ((SELECT id FROM mount_order WHERE grid_revision_id=? ORDER BY id LIMIT 1),
                                   ?,?,?,?,?,?,?,?,?)""",
                        (
                            grid_id,
                            grid_id,
                            m_row,
                            m_col,
                            ex_id,
                            decision,
                            "Синтетическое решение монтажника",
                            grid_id,
                            "C:installer",
                            now_iso(offset + 40),
                        ),
                    )
                    res_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                    conn.execute(
                        """INSERT INTO command_log
                           (command_id, case_id, actor, action, payload_json, response_json, status, created_at)
                           VALUES (?,?,?,?,?,?,?,?)""",
                        (
                            cmd_c,
                            case_id,
                            "C:installer",
                            "c_confirm" if decision == "confirmed" else "c_return_no_power",
                            str({"address": f"{m_row}-{m_col}"}),
                            str({"decision": decision}),
                            "ok",
                            now_iso(offset + 40),
                        ),
                    )
                    conn.execute(
                        """INSERT INTO event_log
                           (occurred_at, actor_profile, entity_type, entity_id, action,
                            old_state_json, new_state_json, reason, command_id)
                           VALUES (?,?,?,?,?,?,?,?,?)""",
                        (
                            now_iso(offset + 40),
                            "C:installer",
                            "mount_result",
                            str(res_id),
                            "c_confirm_mount" if decision == "confirmed" else "c_return_no_power",
                            None,
                            str({"decision": decision, "address": f"{m_row}-{m_col}"}),
                            "Синтетическое замечание по питанию" if decision == "no_power" else None,
                            cmd_c,
                        ),
                    )
                    events_created += 1
                    
        conn.commit()
        return {
            "db_path": str(path),
            "seed": seed,
            "exhibition_id": exhibition_id,
            "zone_id": zone_id,
            "grid_revision_id": grid_id,
            "cases_created": cases_created,
            "assignments_created": assignments_created,
            "events_created": events_created,
        }
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Генератор массового набора данных (детерминированный)")
    parser.add_argument("--db", default=str(BASE_DIR / "mass_test.db"), help="Путь к файлу SQLite")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--cases", type=int, default=30)
    args = parser.parse_args()
    res = generate_mass_dataset(args.db, seed=args.seed, cases_count=args.cases)
    print("Массовый набор создан:", res)


if __name__ == "__main__":
    main()
