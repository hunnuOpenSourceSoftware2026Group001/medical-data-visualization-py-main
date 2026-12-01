# 交通道路风险系统 — UML / ER 设计说明

> 负责人：成员 1（组长） ｜ 对应要求：(1) 需求分析与 UML、可辅助 (4) 架构
> PlantUML 源文件位于 `docs/traffic/diagrams/*.puml`，可直接用 PlantUML 插件或 plantuml.com 渲染。
> 本文给出对应的 Mermaid 版本，便于在 IDE / 文档中直接预览。

交付的 6 张图：**用例图、类图、时序图、活动图、部署图、ER 图**。

| 图 | PlantUML | Mermaid |
|---|---|---|
| 用例图 | `diagrams/use_case.puml` | 下方 1 |
| 类图 | `diagrams/class_diagram.puml` | 下方 2 |
| 时序图（实时更新） | `diagrams/sequence_diagram.puml` | 下方 3 |
| 活动图（数据处理） | `diagrams/activity_diagram.puml` | 下方 4 |
| 部署图 | `diagrams/deployment_diagram.puml` | 下方 5 |
| ER 图 | `diagrams/er_diagram.puml` | 下方 6 |

---

## 1. 用例图

```mermaid
graph LR
    Analyst[交通数据分析员]
    Viewer[交通管理者/浏览用户]
    Admin[系统管理员]
    Upstream[上游数据源系统 模拟]
    AiUser[AI 问答用户]
    PredUser[预测使用者]
    LLM((DeepSeek 大模型))

    UC1[UC1 道路风险查询]
    UC2[UC2 数据可视化大屏]
    UC3[UC3 实时数据更新]
    UC4[UC4 道路风险与事故预测]
    UC5[UC5 交通 AI 咨询]
    UC6[UC6 同步状态与日志监控]
    UC7[UC7 全量重导入 幂等]
    UC8[(UC8 统一异常处理)]

    Analyst --> UC1 & UC2
    Viewer --> UC2
    Admin --> UC6 & UC7
    Upstream --> UC3
    AiUser --> UC5
    PredUser --> UC4

    UC4 -. include .-> UC1
    UC5 -.-> LLM
    UC3 -. include .-> UC6
    UC1 -. extend .-> UC8
    UC3 -. extend .-> UC8
    UC4 -. extend .-> UC8
    UC5 -. extend .-> UC8
```

**说明**：UC4 预测时 `include` 取相似风险记录（复用 UC1）；UC3 实时链路消费时 `include` 写同步日志（UC6 数据来源）；各用例的异常统一 `extend` 到 UC8。

---

## 2. 类图

```mermaid
classDiagram
    class BaseProcessor {
      <<strategy>>
      +dataset_code
      +table
      +read()
      +clean(df)
      +transform(df)
      +process(batch_id)
    }
    class RoadRiskProcessor {
      dataset_code = road_risk
      +clean(df)
      +transform(df)
    }
    class AccidentSampleProcessor {
      dataset_code = accident_sample
      +clean(df)
      +transform(df)
    }
    class TrafficSyncService {
      <<singleton>>
      -_instance
      +full_import(dataset_code, trigger)
      +push_incoming(dataset_code, record)
      +consume_incoming(limit, trigger)
      +status()
      +start_scheduler(interval_sec)
      +stop_scheduler()
    }
    class Blueprint {
      <<interface>>
      +/stats
      +/risk/list
      +/sample/list
      +/sync/status
      +/sync/push
      +/sync/full
    }
    class SocketIO {
      <<observer>>
      +emit(traffic_synced)
      +emit(traffic_incoming)
    }
    class RoadRisk {
      +record_key
      +road_type
      +weather
      +lighting
      +accident_risk
    }
    class AccidentSample {
      +record_key
      +weather
      +accident
      +data_quality
    }
    class SyncLog {
      +batch_id
      +dataset_code
      +trigger_type
      +status
    }
    class IncomingRecord {
      +dataset_code
      +payload
      +record_key
      +status
    }
    class ApplicationFacade {
      <<facade,singleton>>
      +instance()
    }
    class BaseRepository {
      <<repository>>
      +list_all()
      +insert()
      +update()
      +delete()
    }

    BaseProcessor <|-- RoadRiskProcessor
    BaseProcessor <|-- AccidentSampleProcessor
    TrafficSyncService --> BaseProcessor : 按 dataset_code 选处理器
    TrafficSyncService ..> RoadRisk
    TrafficSyncService ..> AccidentSample
    TrafficSyncService ..> SyncLog
    TrafficSyncService ..> IncomingRecord
    Blueprint --> TrafficSyncService
    Blueprint ..> SocketIO
    ApplicationFacade --> BaseRepository
```

**说明**：实体类字段取自 4 张交通表的 `SHOW CREATE TABLE`；`TrafficSyncService` 同时体现单例与 DAO；医疗分层侧的 `ApplicationFacade`/`BaseRepository` 作为“门面 + Repository”复用示范。

---

## 3. 时序图（实时数据更新链路）

```mermaid
sequenceDiagram
    autonumber
    actor Up as 上游系统/前端表单
    participant API as traffic_bp 接口层
    participant Svc as TrafficSyncService 单例
    participant Q as traffic_incoming
    participant F as traffic_road_risk
    participant L as traffic_sync_log
    participant WS as /ws/traffic
    participant FE as 前端 Vue

    Up->>API: POST /traffic/sync/push {dataset_code, record}
    API->>Svc: push_incoming()
    Svc->>Svc: processor.clean/transform 生成 record_key
    Svc->>Q: INSERT (status=pending)
    Svc-->>API: {status:'queued'}
    API->>WS: emit traffic_incoming
    API-->>Up: 200 {message,code,data}
    WS-->>FE: traffic_incoming

    loop 每 5 秒
        Svc->>Q: SELECT ... FOR UPDATE SKIP LOCKED
        Q-->>Svc: pending 记录
        Svc->>F: INSERT ... ON DUPLICATE KEY UPDATE
        Svc->>Q: UPDATE status='applied'
        Svc->>L: INSERT 同步日志
    end

    Svc->>WS: emit traffic_synced
    WS-->>FE: traffic_synced
    FE->>API: GET /traffic/risk/list 刷新
    API-->>FE: {total, list}
    Note over FE: 实测 3 秒内新记录出现
```

---

## 4. 活动图（数据处理流程）

```mermaid
flowchart TD
    A[读取 CSV] --> B{数据集类型?}
    B -->|A 道路风险| C1[drop_duplicates 去重]
    C1 --> C2[布尔字段转 0/1]
    C2 --> C3[文本 trim+lower]
    C3 --> C4[risk 转数值 clip 0~1 丢弃空标签]
    B -->|B 事故样本| D1[drop_duplicates 去重]
    D1 --> D2[文本 trim, 空值转 NA]
    D2 --> D3[数值 to_numeric]
    D3 --> D4[仅留 Accident∈0,1 丢42行缺标签]
    D4 --> D5[标记 data_quality complete/partial]
    C4 --> E[transform 生成统一 dict]
    D5 --> E
    E --> F[make_key 生成 MD5 幂等键]
    F --> G[process 汇总统计]
    G --> H{触发方式?}
    H -->|全量| I1[executemany upsert]
    H -->|增量| I2[写入 traffic_incoming pending]
    I2 --> I3[调度器 consume 取出并 upsert]
    I1 --> J[写 traffic_sync_log]
    I3 --> J
    J --> K[commit]
    K --> L[WebSocket 广播 traffic_synced]
```

---

## 5. 部署图

```mermaid
graph TD
    Browser[用户浏览器 Vue 前端 8080]
    subgraph Server[Web 服务器 Flask + SocketIO 5000]
        TrafficApi[traffic/api.py Blueprint /traffic + WS /ws/traffic]
        Sync[traffic/sync_service.py 单例 + 调度器]
        Proc[traffic/processor.py 策略/工厂/模板方法]
        Main[app.py 主应用挂载交通蓝图]
    end
    subgraph DB[MySQL 8.0 medicalinfo @3307]
        T1[(traffic_road_risk 99,973)]
        T2[(traffic_accident_sample 784)]
        T3[(traffic_sync_log 4)]
        T4[(traffic_incoming 1)]
        T5[(cases 328 原医疗表不改)]
    end
    LLM((DeepSeek API 可选))

    Browser -->|HTTP /api| Server
    Browser -->|WebSocket ws://5000/ws/traffic| Server
    Server -->|utils/db_config| DB
    Server -.->|HTTPS 交通AI问答| LLM
    style Server fill:#e1f5fe
```

---

## 6. ER 图（实体-关系）

```mermaid
erDiagram
    traffic_road_risk {
        bigint id PK
        varchar record_key UK "13特征MD5"
        varchar road_type
        tinyint num_lanes
        decimal curvature
        smallint speed_limit
        varchar lighting
        varchar weather
        tinyint road_signs_present
        tinyint public_road
        varchar time_of_day
        tinyint holiday
        tinyint school_season
        smallint num_reported_accidents
        decimal accident_risk
        varchar batch_id
    }
    traffic_accident_sample {
        bigint id PK
        varchar record_key UK "14字段MD5"
        varchar weather
        varchar road_type
        varchar time_of_day
        decimal traffic_density
        smallint speed_limit
        tinyint driver_alcohol
        tinyint accident
        varchar data_quality
        varchar batch_id
    }
    traffic_sync_log {
        bigint id PK
        varchar batch_id
        varchar dataset_code
        varchar trigger_type
        varchar status
        int inserted
        int updated
        datetime sync_time
    }
    traffic_incoming {
        bigint id PK
        varchar dataset_code
        json payload
        varchar record_key
        varchar status
        datetime received_at
        datetime applied_at
    }
    cases {
        int id PK
        varchar type
        varchar detailUrl UK
    }

    traffic_incoming ||..o{ traffic_road_risk : "upsert(record_key)"
    traffic_incoming ||..o{ traffic_accident_sample : "upsert(record_key)"
    traffic_sync_log }o..|| traffic_road_risk : "batch_id"
    traffic_sync_log }o..|| traffic_accident_sample : "batch_id"
    cases ||..o{ traffic_road_risk : "同库不同域 无关联"
```

**说明**：4 张交通表与原 `cases` 同库不同业务域，**无物理外键**，仅以 `record_key`/`batch_id` 形成**逻辑弱关联**，避免耦合与误删风险。

---

## 7. 图与代码/数据的对应关系

| 图元素 | 代码/数据依据 |
|---|---|
| 实体字段 | `traffic/schema.sql` 的 `SHOW CREATE TABLE` |
| 策略 + 模板方法 | `traffic/processor.py` 的 `BaseProcessor.process()` |
| 工厂 | `traffic/processor.py` 的 `PROCESSORS` 字典 |
| 单例 + DAO | `traffic/sync_service.py` 的 `TrafficSyncService.__new__` 与 `INSERT_TEMPLATES` |
| 观察者 | `traffic/api.py` 的 `traffic_socketio.emit('traffic_synced'/'traffic_incoming')` |
| 时序 | `push_incoming` → `consume_incoming` → `write_log` |
| 门面 + Repository | `medical_system/service/facade.py`、`medical_system/repository/base_repository.py` |
