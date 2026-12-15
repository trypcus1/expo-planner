```markdown
# Профили, операции и обязательные ссылки (V1)

## Профили
| Профиль | Приложение | Доступные операции |
|---|---|---|
| Представитель компании (Экспонент) | A | Создать/редактировать свою заявку, выбрать зону и число мест, указать питание, сравнить участки, ответить на предложение о замене. Не видит чужие заявки и внутренние заметки. |
| Координатор выставки | B | Карта экспозиции, разбор заявок А, проверка и проведение, назначение/снятие экспонента, история операций. |
| Куратор площадки | B | Всё, что у координатора, плюс ведение справочников, подтверждение импорта CSV (Ф-08), операции Ф-06 и Ф-07 (V2), выгрузка сводки. Решения С видит, но не подменяет. |
| Монтажник | C | План обхода, наряд на сборку, замечания по питанию/доступу, подтверждение монтажа по адресу, отправка решения в B/A. |

## Обязательные ссылки (внешние ключи)
- `zone.exhibition_id -> exhibition.id` (зона всегда принадлежит выставке; ключ импорта — `exhibition_id + code`).
- `grid_revision.zone_id -> zone.id` (редакция сетки принадлежит зоне).
- `grid_revision.stand_type_id -> stand_type.id` (тип стенда обязателен).
- `assignment.grid_revision_id -> grid_revision.id` (адрес без редакции и зоны не идентифицирует стенд).
- `assignment.exhibitor_id -> exhibitor.id` (назначение всегда за конкретным экспонентом).
- `case_record.exhibitor_id -> exhibitor.id`, `case_record.zone_id -> zone.id`.
- `case_revision.case_id -> case_record.id`.
- `mount_order.grid_revision_id -> grid_revision.id`, `mount_order.zone_id -> zone.id`.
- `mount_result.mount_order_id -> mount_order.id`, `mount_result.grid_revision_id -> grid_revision.id`, `mount_result.exhibitor_id -> exhibitor.id`.
- `event_log.command_id -> command_log.command_id` (связь события с командой, породившей его).