import copy
import pytest
from api.calc import calculate_capacity_v1


def test_example_a_v1():
    """Тест A из ТЗ: 8; 6; 3; 2 -> 6 мест."""
    res = calculate_capacity_v1(8, 6, 3, 2)
    assert res.ok is True
    assert res.capacity == 6
    assert res.rows == 3
    assert res.cols == 2
    assert res.orientation == "normal"


def test_example_b_v1():
    """Тест B из ТЗ: 2; 2; 3; 4 -> 0 мест."""
    res = calculate_capacity_v1(2, 2, 3, 4)
    assert res.ok is True
    assert res.capacity == 0
    assert res.rows == 0
    assert res.cols == 0


def test_example_c_v1_refusal():
    """Тест C из ТЗ: 8; 6; 3; 0 -> отказ: размер не положителен."""
    res = calculate_capacity_v1(8, 6, 3, 0)
    assert res.ok is False
    assert res.capacity is None
    assert res.reason == "размер не положителен"
    assert res.field == "stand_depth_m"


def test_boundary_exact_fit():
    """Собственная граничная проверка: зона точно равна стенду -> 1 место."""
    res = calculate_capacity_v1(8, 6, 8, 6)
    assert res.ok is True
    assert res.capacity == 1
    assert res.rows == 1
    assert res.cols == 1


def test_boundary_stand_larger_than_zone():
    """Стенд шире зоны -> штатное решение 0 мест, без ошибки."""
    res = calculate_capacity_v1(8, 6, 9, 6)
    assert res.ok is True
    assert res.capacity == 0


def test_inputs_not_mutated():
    """Модуль не должен изменять переданные данные."""
    args = [8, 6, 3, 2]
    args_copy = copy.deepcopy(args)
    calculate_capacity_v1(*args)
    assert args == args_copy