# 交通道路风险系统 · 组长（成员 1）交付物索引

> 负责人：成员 1（组长 / 需求与架构负责人）
> 覆盖课程要求：(1) 需求分析与 UML、(4) 架构与设计模式，并负责最终联调与答辩材料。
> 所有数字均取自 `medicalinfo`（MySQL 8.0 @ 3307）实测，与《交通内核数据库详细说明与团队对接指南》一致。

---

## 一、交付物清单

| 文件 | 内容 | 对应要求 |
|---|---|---|
| `01_需求规格说明书.md` | 系统概述、参与者、UC1~UC8 用例说明、非功能需求、数据依据、覆盖矩阵 | (1) |
| `02_UML设计.md` | 6 张图 Mermaid 渲染版 + 与 puml 的对应说明 | (1) |
| `diagrams/use_case.puml` | 用例图 | (1) |
| `diagrams/class_diagram.puml` | 类图（4 实体 + 策略/单例/DAO/接口/观察者） | (1)(4) |
| `diagrams/sequence_diagram.puml` | 时序图（实时数据更新链路） | (1)(2) |
| `diagrams/activity_diagram.puml` | 活动图（数据处理流程） | (1)(2) |
| `diagrams/deployment_diagram.puml` | 部署图 | (1) |
| `diagrams/er_diagram.puml` | ER 图（4 交通表 + 原 cases，弱关联无外键） | (1) |
| `03_架构与设计模式.md` | 分层结构图、重构路线图、设计模式对照表（11 条，含文件/类名） | (4) |
| `04_接口规范与联调报告.md` | 接口规范、WS 事件、联调报告、答辩演示流程与问答 | (1)(2)(3)(4)(5)(6) |

---

## 二、6 张 UML/ER 图一览

1. **用例图** — 7 个参与者、UC1~UC8，include/extend 关系。
2. **类图** — `RoadRisk/AccidentSample/SyncLog/IncomingRecord` 实体 + `BaseProcessor` 策略 + `TrafficSyncService` 单例+DAO + `traffic_bp` 接口 + `SocketIO` 观察者。
3. **时序图** — 上游 push → 队列表 → 调度器 consume → 事实表 upsert → 日志 → WS 广播 → 前端刷新。
4. **活动图** — 读取 → 去重/缺失处理 → 幂等键 → 全量/增量入库 → 写日志 → 广播。
5. **部署图** — 浏览器 / Flask+SocketIO / MySQL(4 交通表 + cases) / DeepSeek。
6. **ER 图** — 4 张交通表字段 + 弱关联（record_key / batch_id 逻辑关联，无物理外键）。

> 渲染方式：`.puml` 用 PlantUML 插件打开；或直接看 `02_UML设计.md` 的 Mermaid 版本（IDE 内联预览）。

---

## 三、六项课程要求 → 交付路径映射

| 要求 | 组长负责部分 | 交付物/代码位置 |
|---|---|---|
| (1) 需求分析与 UML | 需求说明书 + 6 张图 | `01_需求规格说明书.md`、`02_UML设计.md`、`diagrams/*.puml` |
| (2) 数据库实时更新 | 时序图/活动图 + 联调核对 | `diagrams/sequence_diagram.puml`、`04_接口规范与联调报告.md`；代码 `traffic/sync_service.py` |
| (3) 新增子界面 | 接口规范供数 + 联调 | `04_接口规范与联调报告.md`；接口 `traffic/api.py` `/stats` `/risk/list` |
| (4) 架构与设计模式 | 分层图 + 重构 + 模式对照表 | `03_架构与设计模式.md` |
| (5) 大模型对话子界面 | 接口/异常规范 + 联调 | `04_接口规范与联调报告.md` UC5 |
| (6) 神经网络预测 | 接口规范 + 联调顺序 | `04_接口规范与联调报告.md` UC4、联调顺序 |

---

## 四、快速验收命令

```bash
# 交通表行数（应为 99973 / 784 / 4 / 1）
python traffic/init_traffic_db.py --verify

# 全部测试（15 用例）
python -m pytest tests/ -q

# 启动后端（含 /traffic/* 与 /ws/traffic）
python app.py

# 一致性核对
curl http://127.0.0.1:5000/traffic/stats
curl http://127.0.0.1:5000/traffic/sync/status
```

---

## 五、与医疗版文档的关系

`docs/` 根目录下的 `overview.md`、`use_cases.md`、`design_patterns.md`、`api_spec.md` 等为**原医疗业务**的分层重构文档；本目录 `docs/traffic/` 为**交通业务域**对应的组长交付物，两者相互独立、互不覆盖。交通改造全程未改动原 `cases` 表（328 条，回归用例守护）。
