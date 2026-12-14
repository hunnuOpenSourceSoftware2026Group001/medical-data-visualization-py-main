# 成员3：交通风险前端子界面与交通 AI 对话系统设计文档

- **日期**：2026-12-01
- **负责人**：成员 3（前端与 AI 对话负责人）
- **对应课程要求**：
  - **(3)** 增加一些其他子界面，功能自定
  - **(5)** 增加一个子界面，界面内容接入大模型进行对话（使用 WebSocket 技术）
- **协作基准**：基于 `origin/main`（含成员 1 架构文档与成员 2 交通数据库/后端底座）与本地分支 `feature/member3-ai-chat`（含已验证的流式多会话 AI 对话与页面优化底座）。

---

## 一、背景与目标（Intent & Why）

本项目源于老师提供的开源医疗数据可视化系统，团队选题扩展为**道路交通安全与事故风险分析领域**。原有医疗页面不再保留，全站前端与 AI 对话需统一为纯交通主题，向老师和评委展示：

1. 数据库实时更新能力在前端的直观联动（配合要求 2）；
2. 新增的交通可视化分析、数据筛选和实时推送演示子界面（满足要求 3）；
3. 独立新建的交通大模型 WebSocket 流式对话子界面，且回答基于数据库真实统计而非泛泛而谈（满足要求 5）；
4. 清晰的团队边界：成员 3 绝不改动成员 2 负责的交通后端与数据库脚本，减少合并冲突。

### 目标（Goals）
- 将 `origin/main` 中缺失的交通底座（`traffic/`、`database/`、`data/traffic/`、`tests/`、`docs/` 等）无损合入当前分支，完整保留成员 3 已完成的交互底座。
- 统一顶部导航与暗色科技大屏风格，全站切换为纯交通主题（5 个清晰导航栏目）。
- 新增/改造核心页面：**道路风险总览**、**道路风险数据**（多条件筛选 + 分页 + WebSocket 实时刷新）、**实时推送演示**（13 字段表单推 `/traffic/sync/push` + 监听 `/ws/traffic` 自动刷新）、**交通 AI 问答**（新建独立路由与组件，流式、重连、超时、停止、多会话持久化、交通安全免责声明、注入 `/traffic/stats` 真实统计上下文）。
- 为成员 4 的神经网络预测页（`/pred`）保留纯交通主题导航入口与接口对接占位。
- 输出交通版 AI 对话演示用例、页面截图与更新后的成员 3 任务完成清单，并通过 `npm run build` 及全链路联调验证。

### 非目标（Non-Goals）
- **不修改成员 2 的任何代码**：包括 `traffic/` 目录下所有文件、`spiders/`、`tests/test_traffic.py`、`database/`。
- **不修改生产库 `cases` 表**，也不对交通表执行 `DELETE`/`UPDATE`，造数据一律通过 `/traffic/sync/push`。
- 不实现成员 4 的神经网络训练或 `/traffic/predict` 后端接口。
- 不在主导航中保留原医疗页面（「报告生成」「AI医疗助手」等医疗主题页移出导航）。

### 反目标（Anti-Goals）
- 不能直接复用原医疗 AI 提示词或医疗界面文案交差。
- 不能破坏 `origin/main` 已通过的 15 个 `pytest tests/` 用例。
- 不能在前端硬编码写死假数据来充当接口数据（图表、KPI、列表必须真实调用 `/api/traffic/*`）。
- 不能提交 `.env`、`.venv/`、`node_modules/`、`dist/` 或大体积模型权重。

---

## 二、硬性约束与成员 2 接口契约

### 2.1 严格职责边界
- **成员 3 可改范围**：`front-end-template-1-master/`、`websocket_chat.py`、成员 3 专属文档与截图（`docs/`）。
- **成员 2 归属（只读，不可改）**：`traffic/*`、`spiders/*`、`utils/db_config.py`、`tests/*`。
- **冲突文件 `app.py`**：合并 `origin/main` 时以 `origin/main` 的 `app.py` 为准，仅在确实缺少 `machine.tree` 容错导入时做最小保护，不触碰任何交通蓝图或路由逻辑。

### 2.2 成员 2 现有后端接口契约（已核对 `origin/main:traffic/api.py`）
前端通过 `src/api/axios.js`（`baseURL: 'http://localhost:8080/api'`，经 `vue.config.js` 代理到 `http://localhost:5000`）访问：

| 接口 | 方法 | 关键入参 / 返回字段 | 用途 |
|---|---|---|---|
| `/traffic/stats` | GET | 返回 `roadRiskTotal`, `avgRisk`, `minRisk`, `maxRisk`, `sampleTotal`, `accidentCount`, `accidentRate`, `byWeather[]`, `byRoadType[]`, `sync{}` | 首页 KPI 与图表、AI 对话真实上下文注入 |
| `/traffic/risk/list` | GET | 入参 `page`, `page_size`, `weather`, `road_type`, `min_risk`；返回 `total`, `page`, `page_size`, `list[]` | 道路风险数据分页筛选表、实时推送最新列表 |
| `/traffic/sync/push` | POST | 入参 `{dataset_code: 'road_risk', record: {13字段}}`；返回 `{status, record_key, ...}` | 实时推送演示页提交新记录 |
| `/traffic/sync/consume` | POST | 无必填入参；返回同步结果并广播 `traffic_synced` | 演示时支持手动立即触发一次增量入库（无需干等调度器） |
| `/traffic/sync/status` | GET | 返回调度器运行状态、最近同步日志等 | 顶部/页面实时同步状态展示 |
| `/traffic/scheduler/start` & `/stop` | POST | `interval_sec`（默认 5） | 实时推送页启停定时消费调度器 |

**WebSocket 实时同步通道**（Socket.IO 4.x，直连 5000 端口）：
- 连接地址：`http://localhost:5000/ws/traffic`
- 监听事件：`traffic_connected`（连接成功）、`traffic_incoming`（新记录入队）、`traffic_synced`（增量入库完成 → 触发列表与 KPI 自动刷新）。

### 2.3 对成员 2 现有后端局限的前端兼容策略（不改 `traffic/*`）
经核对 `origin/main` 的 `traffic/api.py` 与 `traffic/sync_service.py`，在不改动成员 2 任何代码的前提下，以下三处边界由前端侧自行兜底处理（设计决策）：

1. **`/traffic/stats` 缺少光照/分档字段**：
   - 默认稳定展示 `byWeather` 和 `byRoadType` 两张图表；
   - **独立前向兼容槽位**：第 3 槽位优先渲染 `byLighting`（期望格式 `[{name, value}]`，与 `byWeather` 一致，缺失时自动降级展示「高风险路段 Top 8 列表」）；第 4 槽位优先渲染 `riskLevels`（兼容 `[{name, value}]` 数组与 `{low, medium, high}` 对象两种格式，缺失时自动降级展示「实时同步状态与数据集概览卡」）。
2. **后台 5 秒定时调度器不会主动广播 `traffic_synced`**：
   - 经查 `traffic/sync_service.py`，只有手动调用 `/traffic/sync/consume` 和 `/traffic/sync/full` 时才会触发 Socket.IO 的 `traffic_synced`，后台 5 秒定时消费不会发 WS 事件。
   - 因此前端封装**混合监听策略（WS + 短轮询兜底）**：始终监听 `/ws/traffic` 的 `traffic_connected`、`traffic_incoming`、`traffic_synced`；在收到 `traffic_incoming` 后或调度器运行期间，每 3 秒轮询一次 `/api/traffic/sync/status` 与 `/api/traffic/stats`，一旦检测到 `roadRiskTotal` 或最新同步批次 ID 变化，立即去重触发页面刷新（手动消费已触发刷新时不重复刷）。
3. **`/traffic/risk/list` 固定按 `accident_risk DESC, id ASC` 排序**：
   - 该接口不支持按最新入库时间倒序排序，10 万行数据下普通风险新记录不会出现在第 1 页。
   - 因此 `RealtimePush.vue` 同时提供：**① 本次推送追踪列表**（前端记录提交的 `record_key` 与关键字段，初始状态 `queued`，在检测到 `traffic_synced` 或总数 `+1` 后高亮切换为 `applied` 已入库）；**② 高风险样例一键填充**（默认 `accident_risk = 0.9999`，推送入库后也会直接冲到 `/traffic/risk/list` 第 1 页，方便评委直观看到列表多出一条且总条数实时 `+1`）。

---

## 三、方案对比与选型（Approaches）

### 方案一：融合升级 + 双后端解耦（已选定）
- **做法**：合并 `origin/main` 到当前分支；完全不动 `traffic/`（5000 端口）；保留并升级 `websocket_chat.py`（5001 端口）为交通风险 AI 对话服务（自动拉取 `http://127.0.0.1:5000/traffic/stats` 注入真实统计上下文）；前端基于现有已打磨的 Vue + Element UI + ECharts + Socket.IO 底座全面切换为纯交通主题。
- **优点**：严格遵守团队分工边界，完全不碰成员 2 代码，合并 PR 冲突最低；完整复用成员 3 之前已验证通过的流式、重连、超时、停止生成、多会话和 localStorage 持久化能力。
- **权衡**：本地启动与演示时需同时运行 `app.py`（5000）和 `websocket_chat.py`（5001）两个后端（与原启动方式一致）。

### 方案二：单后端整合（已放弃）
- **做法**：将 DeepSeek 流式对话事件直接并入 5000 端口 `traffic/api.py` 的 `traffic_socketio`。
- **放弃原因**：必须改动成员 2 维护的 `traffic/api.py` 与 `app.py`，违反成员 3 不动他人模块的硬约束，且后续多人合 PR 冲突风险高。

---

## 四、核心功能与页面设计

### 4.1 导航栏与路由改造（`Header.vue` + `src/router/index.js`）
系统标题由「医疗疾病数据分析大屏可视化系统」改为「**道路交通安全风险分析与智能问答系统**」。

原有 5 个医疗栏目与新版 5 个交通栏目对应如下：

| 原医疗导航 | 新交通导航 | 路由 | 组件 | 定位 |
|---|---|---|---|---|
| 首页 (`/`) | **道路风险总览** | `/` | `Index.vue` | 交通 KPI 大屏 + 多维风险图表 + 同步状态 |
| 数据管理 (`/tableData`) | **道路风险数据** | `/tableData` | `TableData.vue` | 多条件筛选表格 + 分页 + WS 自动刷新 |
| *(新增)* | **实时推送演示** | `/realtime-push` | `RealtimePush.vue` | 13 字段表单推入库 + WS 实时联动演示（要求 3） |
| AI医疗助手 (`/ai-chat`) | **交通AI问答** | `/traffic-ai` | `TrafficAiChat.vue` | 独立新建的交通大模型 WS 对话页（要求 5） |
| 在线预测 (`/pred`) | **风险预测** | `/pred` | `Pred.vue` | 交通预测入口与说明占位，预留给成员 4 联调 |
| 报告生成 (`/report`) | *(移出导航)* | — | — | 原医疗病例报告模板，交通版不再展示 |

> 注：保留 `/ai-chat` 重定向至 `/traffic-ai`，防止旧链接 404。

### 4.2 页面 1：道路风险总览（`Index.vue`）
- **顶部 KPI 卡片（来自 `/api/traffic/stats`）**：
  - 道路风险样本总量（`roadRiskTotal`，约 99,973）
  - 平均事故风险（`avgRisk`，约 0.3826）
  - 事故样本数 / 事故率（`sampleTotal`、`accidentRate`）
  - 实时同步状态（调度器运行中/已停止、最近同步时间、来自 `sync` 字段）
- **可视化图表（ECharts 5）**：
  - 天气与平均事故风险柱状图（`byWeather`：rainy / foggy / clear）
  - 道路类型风险对比图（`byRoadType`：urban / highway / rural）
  - 前向兼容槽位：若 `byLighting` 或 `riskLevels` 存在则自动渲染光照风险对比图 / 风险分档图；否则展示「高风险路段 Top 列表」（取 `/api/traffic/risk/list?page=1&page_size=8` 按风险降序）。
- **状态与联动**：支持手动刷新按钮、加载骨架/Loading、异常重试提示；监听 `/ws/traffic` 的 `traffic_synced` 事件自动刷新 KPI 与图表。

### 4.3 页面 2：道路风险数据（`TableData.vue`）
- **筛选区**：
  - 天气下拉（全部 / `clear` / `foggy` / `rainy`）
  - 道路类型下拉（全部 / `urban` / `highway` / `rural`）
  - 最低风险阈值滑块或输入（`min_risk`，0.0 ~ 1.0）
  - 查询、重置、手动刷新按钮 + 最近刷新时间显示
- **数据表与分页**：
  - 调用 `/api/traffic/risk/list`，展示 `id`、道路类型、车道数、曲率、限速、光照、天气、时段、历史事故数、风险值（带低/中/高颜色标签）、更新时间。
  - Element UI 分页器，支持翻页与每页条数切换。
- **实时联动与健壮性**：
  - 订阅 `http://localhost:5000/ws/traffic` 的 `traffic_synced` 事件：收到推送后自动重新拉取当前筛选页并弹出轻量提示（如“检测到数据库实时更新，已自动刷新”）。
  - 具备完整的加载态、空数据态、接口异常提示与一键重试。

### 4.4 页面 3：实时推送演示（`RealtimePush.vue`，新增子界面）
专为直观演示“数据库实时更新（要求 2）+ 新增子界面（要求 3）”设计，左右/上下分栏布局：
- **推送表单区（13 个字段，提供合理默认值与一键填充高风险样例按钮）**：
  - `road_type`（urban/highway/rural）、`num_lanes`（1~4）、`curvature`（0~1）、`speed_limit`（25/35/45/60/70）、`lighting`（daylight/dim/night）、`weather`（clear/foggy/rainy）、`road_signs_present`（0/1）、`public_road`（0/1）、`time_of_day`（morning/afternoon/evening）、`holiday`（0/1）、`school_season`（0/1）、`num_reported_accidents`（0~10）、`accident_risk`（0~1）。
  - 操作按钮：**推送到实时队列**（调 `POST /api/traffic/sync/push`）、**立即消费入库**（调 `POST /api/traffic/sync/consume`，答辩时无需等待 5 秒）、**启动/停止 5 秒定时调度器**（调 `/api/traffic/scheduler/start` 或 `/stop`）。
- **实时通道状态与事件日志区**：
  - 显示 `ws://localhost:5000/ws/traffic` 连接状态徽章（已连接 / 断开重连中）。
  - 实时追加收到的 `traffic_connected`、`traffic_incoming`、`traffic_synced` 事件时间戳与摘要。
- **最新道路风险记录表**：
  - 展示 `/api/traffic/risk/list` 高风险/最新记录，收到 `traffic_synced` 后自动刷新并高亮最新入库变化（含总条数实时跳动）。

### 4.5 页面 4：交通 AI 问答（`TrafficAiChat.vue` + `websocket_chat.py`，要求 5）
- **后端升级（`websocket_chat.py`，5001 端口）**：
  - 系统提示词切换为**道路交通安全与风险分析专家**，明确回答风格、数据引用规范与安全边界。
  - 新增**实时数据上下文注入**：在生成回复前（带短缓存，如 30 秒，失败时降级不阻塞对话），向 `http://127.0.0.1:5000/traffic/stats` 拉取当前真实统计（总条数、平均/最小/最大风险、天气与道路类型均风险、事故样本率等），动态拼入 System Context，让大模型能基于真实库内数据回答（例如“为什么雨雾天或高曲率路段风险更高？”“当前库中样本量与平均风险是多少？”）。
  - 保留并适配原有的安全兜底规则（越狱/提示词注入/危险违法行为拦截）与全部健壮性机制（`stream=True` 逐块推送、首包/无内容超时、停止生成取消事件）。
- **前端新建（`TrafficAiChat.vue` + 复用/适配 `AiChatModern.css`）**：
  - 路由 `/traffic-ai`，独立组件与本地存储键（如 `traffic_ai_chat_sessions_v1`），与原医疗存储完全隔离。
  - 完整保留已验证的交互能力：单 Socket.IO 连接、自动与手动重连、流式逐字渲染、Markdown 安全渲染、停止生成并保留已生成内容、30 秒首包/60 秒超时提示、多会话新建/切换/重命名/删除与 `localStorage` 持久化。
  - 交通化定制：欢迎页交通主题视觉、4~6 个交通快捷提问卡片（如“当前数据库道路风险总体情况如何？”“雨天、雾天和晴天风险差异大吗？”“夜间高曲率高速路段怎么降低事故风险？”“实时推送的道路记录如何影响统计？”）、页面底部固定**交通安全免责声明**（“AI 分析与风险建议仅供参考，请严格遵守交通法规并以实际路况及交管部门指引为准”）。

### 4.6 页面 5：风险预测占位（`Pred.vue`）
- 保持原有路由 `/pred`，页面文案和视觉风格调整为**道路事故风险在线预测**（工程决策：采用可交互对接形态，按 `traffic_road_risk` 的 12 个道路/环境特征提供表单预览与提交按钮，提交时请求 `POST /api/traffic/predict`；在成员 4 尚未上线该接口返回 404/不可用时，界面优雅提示“预测接口 `/traffic/predict` 待成员 4 模型联调接入”，页面无任何医疗残留字样）。

---

## 五、交付物与验收标准

1. **代码交付**：
   - `origin/main` 已合入当前分支且工作区干净、不含敏感或忽略文件。
   - 前端 5 个交通页面全部可访问且样式统一，无医疗文案残留。
   - `traffic/` 目录零改动；`python -m pytest tests/ -q` 全部 15 个用例通过。
   - 前端 `npm run build` 构建通过。
2. **联调验收**：
   - 本机导入 `database/medicalinfo_full.sql.zip`，验证 `traffic_road_risk`（99,973 条）与 `cases`（328 条未改动）。
   - 在实时推送演示页推送 1 条高风险记录，点击立即消费（触发 WS `traffic_synced`）或等待后台 5 秒定时调度器（WS + 短轮询兜底）后，本次推送追踪状态自动变为已入库，且总条数与高风险列表自动刷新。
   - 在交通 AI 问答页验证：流式回复引用真实库内统计、多轮追问、多会话切换与刷新持久化、停止生成、断线重连、安全兜底。
3. **文档与演示材料**：
   - `docs/交通AI对话演示用例.md`（含推荐演示流程与实测记录）
   - `docs/screenshots/`（交通总览、风险数据筛选、实时推送演示、交通 AI 流式回答与免责声明截图）
   - 更新 `docs/成员3-任务完成清单.md`

---

## 六、留给实现者决定的细节（Left to the Builder）

- ECharts 图表的具体配色、渐变与 tooltip 样式（与现有暗色科技大屏保持一致即可）。
- 实时推送表单中“一键填充高风险样例”的具体预设数值组合。
- `websocket_chat.py` 拉取 `/traffic/stats` 的缓存时长与环境变量名（如 `TRAFFIC_API_BASE`，默认 `http://127.0.0.1:5000`）。
- 各页面内部组件拆分与公共 Socket 封装方式（如抽离轻量 `src/utils/trafficSocket.js`）。
