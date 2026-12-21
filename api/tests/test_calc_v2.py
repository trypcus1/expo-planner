from api.calc import calculate_capacity_v2


def test_v2_repeat_a():
    res = calculate_capacity_v2(8, 6, 3, 2)
    assert res["ok"] is True
    assert res["capacity"] == 8
    assert res["orientation"] == "rotated"
    assert res["rows"] == 2
    assert res["cols"] == 4


def test_v2_case_d_tie_keeps_normal():
    res = calculate_capacity_v2(12, 7, 3, 2)
    assert res["ok"] is True
    assert res["capacity"] == 12
    assert res["orientation"] == "normal"
    assert res["normal"]["capacity"] == 12
    assert res["rotated"]["capacity"] == 12


def test_v2_b_and_c_unchanged():
    rb = calculate_capacity_v2(2, 2, 3, 4)
    assert rb["ok"] is True
    assert rb["capacity"] == 0
    rc = calculate_capacity_v2(8, 6, 3, 0)
    assert rc["ok"] is False
    assert rc["reason"] == "размер не положителен"