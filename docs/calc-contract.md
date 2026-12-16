```markdown
# Контракт разработчика: граница «форма → операция → расчёт» (V1)

## Граница 1: форма (UI) → прикладная операция (API)
**Маршрут:** `POST /api/v1/calc/preview`
**Тип:** JSON, `application/json`
**Назначение:** предварительный расчёт без изменения БД.

| Поле | Тип | Единицы | Обязательно | Пример |
|---|---|---|---|---|
| zone_width_m | int | метры | да | 8 |
| zone_depth_m | int | метры | да | 6 |
| stand_width_m | int | метры | да | 3 |
| stand_depth_m | int | метры | да | 2 |

**Ответ 200 (успех/штатный отказ правила):**
```json
{"ok": true, "capacity": 6, "rows": 3, "cols": 2, "orientation": "normal", "reason": null, "field": null}