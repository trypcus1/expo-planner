# Блок-схемы обновления V2: выбор ориентации, предварительная схема и блокировки ячеек

Документ фиксирует алгоритмические правила версии V2 по требованиям Ф-05, Ф-06 и Ф-07 технического задания варианта 03. Схемы построены в нотации Mermaid и отображаются непосредственно на GitHub, а также могут быть экспортированы в PNG через diagrams.net для презентации на защите практики.

## 1. Выбор ориентации сетки с поворотом стендов (Ф-05)

Правило V2 сравнивает исходную прямоугольную раскладку без поворота и раскладку с поворотом всех стендов на 90 градусов. Размеры зоны и стенда передаются в целых метрах, неполные места отбрасываются, стенды не выходят за границы зоны и не ставятся с зазорами. При равной вместимости двух ориентаций сохраняется исходная ориентация `normal`, чтобы не менять привычную схему зала без выигрыша по числу мест. Модуль `calculate_capacity_v2` не обращается к базе данных, не открывает окна и не изменяет входные данные, возвращая структуру с выбранной ориентацией, итоговой вместимостью, размерами рядов и колонок, а также отдельными расчётами для `normal` и `rotated`.

```mermaid
flowchart TD
    Start([Вход: zone_width_m, zone_depth_m, stand_width_m, stand_depth_m]) --> IntCheck{Все значения — целые числа?}
    IntCheck -- Нет --> FailInt[Отказ формата: «размер должен быть целым числом»<br/>field = имя поля]
    IntCheck -- Да --> PosCheck{Все значения > 0?}
    PosCheck -- Нет --> FailPos[Отказ: «размер не положителен»<br/>field = имя поля]
    PosCheck -- Да --> Normal[normal: cols_n = zone_w // stand_w<br/>rows_n = zone_d // stand_d<br/>cap_n = rows_n * cols_n]
    Normal --> Rotated[rotated: cols_r = zone_w // stand_d<br/>rows_r = zone_d // stand_w<br/>cap_r = rows_r * cols_r]
    Rotated --> Compare{cap_r > cap_n?}
    Compare -- Да --> ChooseRot[Выбор: orientation = rotated<br/>capacity = cap_r, rows = rows_r, cols = cols_r]
    Compare -- Нет --> ChooseNorm[Выбор: orientation = normal<br/>capacity = cap_n, rows = rows_n, cols = cols_n]
    ChooseRot --> Ok([Успех: ok = true, вернуть chosen + normal + rotated])
    ChooseNorm --> Ok
    FailInt --> End([Конец])
    FailPos --> End
    Ok --> End