"""
Расчётное ядро V1 (Ф-04).
Правило: прямоугольная сетка без зазоров, без поворота, без выхода за границы.
Неполные места не учитываются. Все размеры в целых метрах.
Модуль не открывает окна, не обращается к БД и не изменяет входные данные.
"""

from dataclasses import dataclass, asdict
from typing import Optional


@dataclass(frozen=True)
class CalcResult:
    ok: bool
    capacity: Optional[int]
    rows: Optional[int]
    cols: Optional[int]
    orientation: str
    reason: Optional[str] = None
    field: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


def calculate_capacity_v1(
    zone_width_m: int,
    zone_depth_m: int,
    stand_width_m: int,
    stand_depth_m: int,
) -> CalcResult:
    """
    V1: стенды ставятся без поворота.
    Ряды идут вдоль ширины зоны, число рядов определяется глубиной:
      cols = zone_width_m // stand_width_m
      rows = zone_depth_m // stand_depth_m
    """
    values = {
        "zone_width_m": zone_width_m,
        "zone_depth_m": zone_depth_m,
        "stand_width_m": stand_width_m,
        "stand_depth_m": stand_depth_m,
    }
    for name, value in values.items():
        if not isinstance(value, int) or isinstance(value, bool):
            return CalcResult(
                ok=False,
                capacity=None,
                rows=None,
                cols=None,
                orientation="normal",
                reason="размер должен быть целым числом",
                field=name,
            )
        if value <= 0:
            return CalcResult(
                ok=False,
                capacity=None,
                rows=None,
                cols=None,
                orientation="normal",
                reason="размер не положителен",
                field=name,
            )

    cols = zone_width_m // stand_width_m
    rows = zone_depth_m // stand_depth_m

    if cols == 0 or rows == 0:
        return CalcResult(
            ok=True,
            capacity=0,
            rows=0,
            cols=0,
            orientation="normal",
            reason=None,
        )

    return CalcResult(
        ok=True,
        capacity=rows * cols,
        rows=rows,
        cols=cols,
        orientation="normal",
        reason=None,
    )