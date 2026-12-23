```markdown
# Диаграмма классов (V1)

```mermaid
classDiagram
    class Exhibition {
        +int id
        +str code
        +str name
        +date date_start
        +date date_end
        +bool is_active
    }
    class Zone {
        +int id
        +int exhibition_id
        +str code
        +int width_m
        +int depth_m
        +bool is_active
    }
    class StandType {
        +int id
        +str code
        +int width_m
        +int depth_m
    }
    class GridRevision {
        +int id
        +int zone_id
        +int stand_type_id
        +str orientation
        +int rows_count
        +int cols_count
        +int capacity
        +str status
    }
    class Exhibitor {
        +int id
        +str code
        +str name
        +bool need_power
    }
    class Assignment {
        +int id
        +int grid_revision_id
        +int row_no
        +int col_no
        +int exhibitor_id
        +str status
    }
    class CaseRecord {
        +int id
        +str case_code
        +int exhibitor_id
        +int zone_id
        +int current_version
        +str state
    }
    class CaseRevision {
        +int id
        +int case_id
        +int version_no
        +int seats_count
        +bool need_power
    }
    class MountOrder {
        +int id
        +int grid_revision_id
        +int zone_id
        +str status
    }
    class MountResult {
        +int id
        +int mount_order_id
        +int grid_revision_id
        +int row_no
        +int col_no
        +int exhibitor_id
        +str decision
        +int basis_version
    }

    Exhibition "1" --> "*" Zone : содержит
    Zone "1" --> "*" GridRevision : имеет редакции
    StandType "1" --> "*" GridRevision : используется
    GridRevision "1" --> "*" Assignment : содержит места
    Exhibitor "1" --> "*" Assignment : занимает
    Exhibitor "1" --> "*" CaseRecord : подаёт
    CaseRecord "1" --> "*" CaseRevision : редакции
    GridRevision "1" --> "*" MountOrder : основание
    MountOrder "1" --> "*" MountResult : решения
