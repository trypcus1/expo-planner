# Блок-схема алгоритма расчёта вместимости (Ф-04, V1)

```mermaid
flowchart TD
    A([Начало: zone_w, zone_d, stand_w, stand_d]) --> B{Все значения — целые числа?}
    B -- Нет --> E1[Отказ: «размер должен быть целым числом»<br/>field = имя поля]
    B -- Да --> C{Все значения > 0?}
    C -- Нет --> E2[Отказ: «размер не положителен»<br/>field = имя поля]
    C -- Да --> D[cols = zone_w // stand_w<br/>rows = zone_d // stand_d]
    D --> F{cols > 0 и rows > 0?}
    F -- Нет --> G[Результат: capacity = 0, rows = 0, cols = 0<br/>orientation = normal]
    F -- Да --> H[Результат: capacity = rows * cols<br/>rows, cols, orientation = normal]
    G --> Z([Конец])
    H --> Z
    E1 --> Z
    E2 --> Z