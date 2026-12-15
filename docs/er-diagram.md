# ER-диаграмма (Вариант 03, V1)

```mermaid
erDiagram
    EXHIBITION ||--o{ ZONE : "содержит"
    EXHIBITION ||--o{ CASE_RECORD : "обслуживает"
    ZONE ||--o{ GRID_REVISION : "имеет редакции"
    ZONE ||--o{ CASE_RECORD : "принимает заявки"
    ZONE ||--o{ MOUNT_ORDER : "передаётся в наряд"
    STAND_TYPE ||--o{ GRID_REVISION : "используется"
    GRID_REVISION ||--o{ ASSIGNMENT : "содержит места"
    GRID_REVISION ||--o{ MOUNT_ORDER : "основание наряда"
    GRID_REVISION ||--o{ MOUNT_RESULT : "фиксируется в решении"
    EXHIBITOR ||--o{ ASSIGNMENT : "занимает"
    EXHIBITOR ||--o{ CASE_RECORD : "подаёт"
    EXHIBITOR ||--o{ MOUNT_RESULT : "проверяется"
    CASE_RECORD ||--o{ CASE_REVISION : "имеет редакции"
    MOUNT_ORDER ||--o{ MOUNT_RESULT : "содержит решения"
    COMMAND_LOG ||--o{ EVENT_LOG : "порождает"

    EXHIBITION {
        int id PK
        text code UK
        text name
        text date_start
        text date_end
    }
    ZONE {
        int id PK
        int exhibition_id FK
        text code
        int width_m
        int depth_m
    }
    STAND_TYPE {
        int id PK
        text code UK
        int width_m
        int depth_m
    }
    GRID_REVISION {
        int id PK
        int zone_id FK
        int stand_type_id FK
        text orientation
        int rows_count
        int cols_count
        int capacity
        text status
    }
    EXHIBITOR {
        int id PK
        text code UK
        text name
        int need_power
    }
    ASSIGNMENT {
        int id PK
        int grid_revision_id FK
        int row_no
        int col_no
        int exhibitor_id FK
        text status
    }
    CASE_RECORD {
        int id PK
        text case_code UK
        int exhibitor_id FK
        int zone_id FK
        int current_version
        text state
    }
    CASE_REVISION {
        int id PK
        int case_id FK
        int version_no
        int seats_count
        int need_power
    }
    MOUNT_ORDER {
        int id PK
        int grid_revision_id FK
        int zone_id FK
        text status
    }
    MOUNT_RESULT {
        int id PK
        int mount_order_id FK
        int grid_revision_id FK
        int row_no
        int col_no
        int exhibitor_id FK
        text decision
        int basis_version
        text actor
    }
    COMMAND_LOG {
        text command_id PK
        int case_id FK
        text actor
        text action
        text status
    }
    EVENT_LOG {
        int event_id PK
        text occurred_at
        text actor_profile
        text entity_type
        text entity_id
        text action
    }