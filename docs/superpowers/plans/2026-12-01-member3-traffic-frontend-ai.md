# 成员3：交通风险前端子界面与交通 AI 对话实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 `origin/main` 的交通后端底座无损合入成员 3 分支，在不改动成员 2 任何代码的前提下，把前端与 WebSocket AI 对话全面改造为纯交通风险分析与智能问答系统，交付课程要求 (3) 与 (5)。

**Architecture:** 保持双后端解耦架构：5000 端口 `app.py`（含成员 2 的 `traffic/` 蓝图与 `/ws/traffic`）严格只读复用；5001 端口 `websocket_chat.py` 升级为交通风险专家流式对话服务并自动拉取 `/traffic/stats` 注入真实库内统计；前端 Vue 2 + Element UI + ECharts + Socket.IO 通过封装的混合同步客户端（WS + 短轮询兜底）串联 5 个纯交通导航页面。

**Tech Stack:** Vue 2.6, Vue Router 3, Element UI 2.15, ECharts 5.4, Socket.IO Client 4.5, Marked 4.3, Python 3.13, Flask-SocketIO, OpenAI SDK (DeepSeek), Pytest.

**Spec:** [2026-12-01-member3-traffic-frontend-ai-design.md](file:///d:/Project/medical-data-visualization-py/medical-data-visualization-py-main/docs/superpowers/specs/2026-12-01-member3-traffic-frontend-ai-design.md)

## Global Constraints

- **严格零改动边界**：严禁修改成员 2 归属文件（`traffic/*`、`spiders/*`、`utils/db_config.py`、`tests/test_traffic.py`、`tests/test_sync.py`、`tests/test_api.py`、`tests/conftest.py`、`database/*`）。
- **数据库只读原则**：绝不修改生产库 `cases` 表（保持 328 条），不对交通表执行 `DELETE`/`UPDATE`，造数据仅走 `POST /traffic/sync/push`。
- **零新增前端依赖**：仅使用 `front-end-template-1-master/package.json` 现有依赖（`vue`、`element-ui`、`echarts`、`socket.io-client`、`axios`、`marked`）。
- **前端构建环境**：Node 24 运行 `npm run build` / `npm run serve` 需设置 `$env:NODE_OPTIONS='--openssl-legacy-provider'`。
- **纯交通视觉与文案**：导航栏和 5 个主页面不得残留医疗主题文案（原「报告生成」「AI医疗助手」移出导航，`/ai-chat` 重定向至 `/traffic-ai`）。
- **Git 提交禁忌**：严禁提交 `.env`、`.venv/`、`node_modules/`、`dist/`、`mysql-data/` 或模型权重。

## Review Focus

- **5000 端口离线或 `/traffic/stats` 超时**：`websocket_chat.py` 必须降级使用无实时数据的兜底交通提示词，不得抛出异常阻塞对话（Task 6 单元测试覆盖）。
- **后台 5 秒定时调度器不广播 `traffic_synced`**：`createTrafficSyncClient` 必须在收到 `traffic_incoming` 或调度器运行期间通过 3 秒短轮询检测 `roadRiskTotal` / 同步批次变化，且对已由 WS 触发的刷新去重（Task 2 验证）。
- **`/traffic/stats` 前向兼容字段部分缺失或格式差异**：`byLighting` 和 `riskLevels` 需各自独立判断，`riskLevels` 同时兼容数组 `[{name, value}]` 与对象 `{low, medium, high}`，缺失时优雅降级不报错（Task 3 验证）。
- **列表筛选边界值与空结果**：`weather`/`road_type` 为空字符串时不传参，`min_risk` 为 `0` 或 `1` 时正常序列化，返回空数组时展示清晰空状态而非报错（Task 4 验证）。
- **成员 4 `/traffic/predict` 尚未上线返回 404**：`Pred.vue` 提交预测时必须捕获 404/网络错误并展示友好的联调等待横幅，不出现未捕获 Promise 拒绝（Task 7 验证）。

---

## File Structure

| 文件 | 动作 | 职责 |
|---|---|---|
| `app.py`、`README.md` | 合并解决冲突 | 以 `origin/main` 为准保留全部交通蓝图，仅保留 `app.py` 顶层 `machine.tree` 容错保护 |
| `front-end-template-1-master/src/utils/trafficSync.js` | 新建 | 封装 `/ws/traffic` Socket.IO 连接 + 推送后 3 秒短轮询兜底与去重通知 |
| `front-end-template-1-master/src/components/Header.vue` | 修改 | 标题与导航统一为交通系统 5 栏目 |
| `front-end-template-1-master/src/router/index.js` | 修改 | 5 个交通路由 + `/ai-chat` 重定向到 `/traffic-ai` |
| `front-end-template-1-master/src/views/Index.vue` | 改造 | 道路风险总览页（KPI、天气/道路图表、前向兼容光照/分档槽位、WS 自动刷新） |
| `front-end-template-1-master/src/views/TableData.vue` | 改造 | 道路风险数据页（多条件筛选、分页、风险标签、WS 自动刷新） |
| `front-end-template-1-master/src/views/RealtimePush.vue` | 新建 | 实时推送演示页（13 字段表单、高风险预设、推队列/立即消费/调度器开关、WS 日志、推送追踪与列表） |
| `websocket_chat.py` | 升级 | 交通风险专家 Prompt、`/traffic/stats` 30 秒 TTL 缓存注入与降级、保留流式/停止/超时/安全兜底 |
| `tests/test_traffic_chat.py` | 新建 | 覆盖 `websocket_chat.py` 统计注入、离线降级、安全拦截、历史清洗的 pytest 单元测试 |
| `front-end-template-1-master/src/views/TrafficAiChat.vue` | 新建 | 交通 AI 问答页（独立存储键、交通欢迎/快捷问题、流式多会话、交通安全免责声明） |
| `front-end-template-1-master/src/views/AiChatModern.css` | 微调 | 适配交通 AI 问答页配色与免责声明样式 |
| `front-end-template-1-master/src/views/Pred.vue` | 改造 | 交通道路风险 12 特征在线预测对接页（调 `/api/traffic/predict` + 404 友好提示） |
| `docs/交通AI对话演示用例.md`、`docs/成员3-任务完成清单.md`、`docs/screenshots/` | 新建/更新 | 交通版演示用例、页面截图与成员 3 交付清单 |

---

### Task 1: 合并 `origin/main` 与验证本地交通数据库/测试基线

**Files:**
- Modify: `medical-data-visualization-py-main/app.py` (仅解决合并冲突，保留 `origin/main` 交通代码 + `machine.tree` 容错)
- Modify: `medical-data-visualization-py-main/README.md` (解决合并冲突)

**Interfaces:**
- Produces: 工作区具备完整 `traffic/`、`database/medicalinfo_full.sql.zip`、`tests/`，且 `origin/main` 全部 15 个测试可运行。

- [ ] **Step 1: 在 `feature/member3-ai-chat` 分支合并 `origin/main`**

Run in `d:\Project\medical-data-visualization-py\medical-data-visualization-py-main`:
```powershell
git merge origin/main --no-edit
```
如遇 `app.py` 或 `README.md` 冲突：
- `app.py` 采用 `origin/main` 版本，仅注释掉顶层 `from machine.tree import *`（因为下方已有 `try ... except ImportError` 保护）。
- `README.md` 采用 `origin/main` 版本。
- 严禁修改任何 `traffic/` 或 `tests/` 文件。

- [ ] **Step 2: 核对 `traffic/` 与 `origin/main` 零差异**

Run:
```powershell
git diff origin/main -- traffic/ spiders/ tests/
```
Expected: 无任何输出（完全一致）。

- [ ] **Step 3: 核对本地 MySQL 交通表与 `cases` 表状态**

Run:
```powershell
.\.venv\Scripts\python.exe -c "from utils.db_config import get_db_connection; c=get_db_connection(); cur=c.cursor(); [(cur.execute(f'SELECT COUNT(*) FROM {t}'), print(t, cur.fetchone()[0])) for t in ['cases','traffic_road_risk','traffic_accident_sample','traffic_sync_log','traffic_incoming']]"
```
Expected: 若交通表已存在，输出 `cases 328`、`traffic_road_risk >= 99973`、`traffic_accident_sample 784`；若表不存在，解压 `database/medicalinfo_full.sql.zip` 并按 `database/README.md` 导入后再复核一次。

- [ ] **Step 4: 运行成员 2 的全部 pytest 用例验证基线**

Run:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```
Expected: 15 passed。

- [ ] **Step 5: 提交合并结果**

```powershell
git status --short
git commit -m "chore(member3): merge origin/main traffic backend baseline"
```
（若 `git merge` 已自动生成合并提交则跳过手动 commit。）

---

### Task 2: 封装混合实时同步工具并改造顶部导航与路由

**Files:**
- Create: `front-end-template-1-master/src/utils/trafficSync.js`
- Modify: `front-end-template-1-master/src/components/Header.vue`
- Modify: `front-end-template-1-master/src/router/index.js`

**Interfaces:**
- Produces:
  - `createTrafficSyncClient(options)` in `src/utils/trafficSync.js`:
    - `options`: `{ http, onStatusChange?: (status: 'connecting'|'connected'|'disconnected') => void, onEvent?: (evt: { type: string, payload: any, time: string }) => void, onDataUpdated?: (reason: string, stats?: object) => void }`
    - Returns `{ connect(), disconnect(), notifyPushed(), setSchedulerActive(active: boolean), getStatus() }`
    - Connects Socket.IO to `process.env.VUE_APP_TRAFFIC_WS_URL || 'http://localhost:5000/ws/traffic'`.
    - Listens to `connect`, `disconnect`, `connect_error`, `traffic_connected`, `traffic_incoming`, `traffic_synced`.
    - On `traffic_incoming` or `notifyPushed()` or `setSchedulerActive(true)`, runs a 3-second polling check against `http.get('/traffic/stats')` comparing `roadRiskTotal` and `sync.recent_logs[0].batch_id`; triggers `onDataUpdated` once per change and deduplicates against `traffic_synced` within 1.5s.
  - Routes in `src/router/index.js`: `/` (`道路风险总览`), `/tableData` (`道路风险数据`), `/realtime-push` (`实时推送演示`), `/traffic-ai` (`交通AI问答`), `/pred` (`风险预测`), plus `{ path: '/ai-chat', redirect: '/traffic-ai' }` (hidden from nav via `meta.hidden: true`).

- [ ] **Step 1: 创建 `front-end-template-1-master/src/utils/trafficSync.js`**

实现 `createTrafficSyncClient(options)`，包含 Socket.IO 连接、事件时间格式化、`notifyPushed()` 触发 15 秒窗口内每 3 秒短轮询、以及 1.5 秒去重防抖。

- [ ] **Step 2: 更新 `front-end-template-1-master/src/router/index.js`**

注册 5 个交通路由（延迟/占位引用尚未创建的 `RealtimePush.vue` 和 `TrafficAiChat.vue` 时，先在该步一起创建最小占位组件或在 Task 5/7 前保持路由可编译；更佳做法是本任务先为 `RealtimePush.vue` 与 `TrafficAiChat.vue` 建骨架文件，保证每步 `npm run build` 都绿），并将 `/ai-chat` 重定向至 `/traffic-ai`（带 `meta: { hidden: true }`）。

- [ ] **Step 3: 更新 `front-end-template-1-master/src/components/Header.vue`**

标题改为「道路交通安全风险分析与智能问答系统」，`routerLink` 过滤掉 `item.meta && item.meta.hidden` 的路由项，保持现有高亮同步与响应式样式。

- [ ] **Step 4: 验证前端构建通过**

Run in `front-end-template-1-master`:
```powershell
$env:NODE_OPTIONS='--openssl-legacy-provider'; npm run build
```
Expected: `Build complete.` 且退出码 0。

- [ ] **Step 5: Commit**

```powershell
git add front-end-template-1-master/src/utils/trafficSync.js front-end-template-1-master/src/router/index.js front-end-template-1-master/src/components/Header.vue front-end-template-1-master/src/views/RealtimePush.vue front-end-template-1-master/src/views/TrafficAiChat.vue
git commit -m "feat(member3): add traffic sync client and unified traffic navigation"
```

---

### Task 3: 改造道路风险总览页（`Index.vue`）

**Files:**
- Modify: `front-end-template-1-master/src/views/Index.vue`

**Interfaces:**
- Consumes: `createTrafficSyncClient` from `src/utils/trafficSync.js`, `GET /api/traffic/stats`, `GET /api/traffic/risk/list?page=1&page_size=8`.
- Produces: 纯交通总览大屏组件，含兼容 `byLighting` / `riskLevels` 的工具方法 `normalizeRiskLevels(raw)`。

- [ ] **Step 1: 重写 `Index.vue` 为纯交通道路风险总览大屏**

实现要点：
- 顶部 4 张 KPI 卡：`roadRiskTotal`（道路风险样本总量）、`avgRisk`（平均事故风险）、`sampleTotal` / `accidentRate`（事故预测样本与事故率）、`sync`（实时同步调度器状态与最近更新时间）。
- 4 个独立可视化槽位（2x2 网格，ECharts 5 + 窗口 resize 监听）：
  1. 天气与平均事故风险柱状图（`byWeather`）
  2. 道路类型风险对比图（`byRoadType`）
  3. 前向兼容槽位 A：若 `stats.byLighting` 非空则画光照风险柱状图，否则展示「高风险路段 Top 8 表格」（来自 `/api/traffic/risk/list?page=1&page_size=8`）
  4. 前向兼容槽位 B：若 `stats.riskLevels` 存在（通过 `normalizeRiskLevels` 同时兼容 `[{name, value}]` 与 `{low, medium, high}`）则画风险分档饼图，否则展示「实时同步日志与数据集概览」面板
- 顶部工具条含手动刷新按钮、最近刷新时间、WS 连接状态徽章、加载态与异常重试横幅；通过 `createTrafficSyncClient` 在 `onDataUpdated` 时自动刷新。

- [ ] **Step 2: 验证前端构建通过**

Run in `front-end-template-1-master`:
```powershell
$env:NODE_OPTIONS='--openssl-legacy-provider'; npm run build
```
Expected: `Build complete.` 且退出码 0。

- [ ] **Step 3: Commit**

```powershell
git add front-end-template-1-master/src/views/Index.vue
git commit -m "feat(member3): rebuild Index.vue as traffic road risk overview dashboard"
```

---

### Task 4: 改造道路风险数据管理页（`TableData.vue`）

**Files:**
- Modify: `front-end-template-1-master/src/views/TableData.vue`

**Interfaces:**
- Consumes: `createTrafficSyncClient` from `src/utils/trafficSync.js`, `GET /api/traffic/risk/list`.
- Produces: 带多条件筛选、分页与 WS 实时刷新的道路风险数据管理页面。

- [ ] **Step 1: 重写 `TableData.vue` 对接 `/api/traffic/risk/list`**

实现要点：
- 筛选区：`weather`（全部/`clear`/`foggy`/`rainy`）、`road_type`（全部/`urban`/`highway`/`rural`）、`min_risk`（0~1 数字输入/滑块，支持 0 和 1 边界值）；构造查询参数时省略空字符串，避免传递非法筛选值。
- 操作区：查询、重置、手动刷新按钮、最近刷新时间、WS 实时联动状态。
- 表格区：展示 `id`、`road_type`、`num_lanes`、`curvature`、`speed_limit`、`lighting`、`weather`、`time_of_day`、`num_reported_accidents`、`accident_risk`（按 `<0.3` 低 / `0.3~0.7` 中 / `>=0.7` 高带颜色标签）、`updated_at`。
- 分页器支持页码和 `page_size`（10/20/50）切换；完整的加载态、空数据态、请求失败提示与一键重试。
- 订阅 `createTrafficSyncClient`，收到更新后自动重新拉取当前筛选页并提示“检测到数据库实时更新，列表已自动刷新”。

- [ ] **Step 2: 验证前端构建通过**

Run in `front-end-template-1-master`:
```powershell
$env:NODE_OPTIONS='--openssl-legacy-provider'; npm run build
```
Expected: `Build complete.` 且退出码 0。

- [ ] **Step 3: Commit**

```powershell
git add front-end-template-1-master/src/views/TableData.vue
git commit -m "feat(member3): rebuild TableData.vue with traffic filters and live WS refresh"
```

---

### Task 5: 实现实时推送演示页（`RealtimePush.vue`）

**Files:**
- Modify: `front-end-template-1-master/src/views/RealtimePush.vue`

**Interfaces:**
- Consumes: `createTrafficSyncClient` from `src/utils/trafficSync.js`, `POST /api/traffic/sync/push`, `POST /api/traffic/sync/consume`, `POST /api/traffic/scheduler/start`, `POST /api/traffic/scheduler/stop`, `GET /api/traffic/stats`, `GET /api/traffic/risk/list`.
- Produces: 完整的实时推送演示子界面（要求 3 + 展示要求 2）。

- [ ] **Step 1: 实现 `RealtimePush.vue`**

实现要点：
- 顶部状态栏：实时总条数（`roadRiskTotal`）、WebSocket 连接状态徽章、定时调度器运行状态与「启动 5 秒调度器 / 停止调度器」切换按钮。
- 左侧 13 字段表单：全部 13 个 `traffic_road_risk` 特征字段，提供合理默认值 + 「一键填充高风险样例（`accident_risk: 0.9999`，带随机微小曲率避免 `record_key` 重复）」按钮；提交调 `POST /api/traffic/sync/push`（`{ dataset_code: 'road_risk', record }`），同时提供「立即消费入库」按钮调 `POST /api/traffic/sync/consume`。
- 右侧上半区：
  - **本次推送追踪表**：提交后立即记录 `{ record_key, road_type, weather, lighting, accident_risk, pushedAt, status: 'queued' }`；调用 `syncClient.notifyPushed()`；当 `onDataUpdated` 触发后，将 `queued` 项更新为 `applied`（已入库）并高亮显示。
  - **WebSocket 实时事件日志**：时间倒序展示 `traffic_connected`、`traffic_incoming`、`traffic_synced`、`poll_detected` 事件摘要。
- 右侧下半区：**高风险路段实时列表**（`/api/traffic/risk/list?page=1&page_size=10`），在入库更新后自动刷新并显示最新总数变化。

- [ ] **Step 2: 验证前端构建通过**

Run in `front-end-template-1-master`:
```powershell
$env:NODE_OPTIONS='--openssl-legacy-provider'; npm run build
```
Expected: `Build complete.` 且退出码 0。

- [ ] **Step 3: Commit**

```powershell
git add front-end-template-1-master/src/views/RealtimePush.vue
git commit -m "feat(member3): implement RealtimePush.vue for live database sync demo"
```

---

### Task 6: 升级交通 AI 问答后端（`websocket_chat.py`）与单元测试

**Files:**
- Modify: `medical-data-visualization-py-main/websocket_chat.py`
- Create: `medical-data-visualization-py-main/tests/test_traffic_chat.py`

**Interfaces:**
- Consumes: `GET http://127.0.0.1:5000/traffic/stats` (可通过环境变量 `TRAFFIC_API_BASE` 覆盖)。
- Produces:
  - `fetch_traffic_stats(force: bool = False) -> dict | None`（30 秒 TTL 内存缓存，超时 2 秒，异常时返回 `None` 不抛错）
  - `build_traffic_system_prompt(stats: dict | None) -> str`（将实时 `roadRiskTotal`/`avgRisk`/`byWeather`/`byRoadType`/`byLighting`/`accidentRate` 拼入交通专家 Prompt；`stats` 为 `None` 时平稳降级）
  - `check_safety_guardrail(text: str) -> str | None`（拦截越狱/提示词注入与危险违法行为，返回交通场景安全回复）
  - 保留原有全部 Socket.IO 事件协议（`send_message`、`stop_generation`、`ai_chunk`、`ai_response`、`ai_stopped`、`error`）供 `TrafficAiChat.vue` 无缝对接。

- [ ] **Step 1: 编写失败的单元测试 `tests/test_traffic_chat.py`**

测试覆盖：
1. `test_build_system_prompt_injects_real_stats`：传入模拟 `/traffic/stats` JSON，断言输出包含 `99973`、`0.3826`、`rainy`、`highway` 及交通安全免责约束。
2. `test_build_system_prompt_degrades_when_stats_unavailable`：传入 `None`，断言不报错且仍包含交通专家身份与安全边界。
3. `test_fetch_traffic_stats_handles_connection_error`：mock `requests.get` 抛连接错误，断言返回 `None` 不抛异常。
4. `test_safety_guardrail_blocks_prompt_injection_and_illegal`：断言越狱指令返回拦截提示，正常交通提问（如“夜间雨天高速如何降低事故风险？”）返回 `None`。

- [ ] **Step 2: 运行测试确认当前失败**

Run:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_traffic_chat.py -v
```
Expected: FAIL（`fetch_traffic_stats` / `build_traffic_system_prompt` / `check_safety_guardrail` 尚未定义）。

- [ ] **Step 3: 升级 `websocket_chat.py` 为交通风险 AI 问答服务**

实现 `fetch_traffic_stats`、`build_traffic_system_prompt`、`check_safety_guardrail`，更新 `SYSTEM_PROMPT` 与安全回复文案为交通领域，在流式调用 DeepSeek 前动态组装带实时统计的系统提示词，完整保留流式推送、停止生成、超时保护与历史清洗逻辑。

- [ ] **Step 4: 运行全部 pytest 验证（含成员 2 的 15 个原有测试）**

Run:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
```
Expected: 15 个原有测试 + 新增交通对话测试全部 PASS。

- [ ] **Step 5: Commit**

```powershell
git add websocket_chat.py tests/test_traffic_chat.py
git commit -m "feat(member3): upgrade websocket_chat.py for traffic AI with live stats context"
```

---

### Task 7: 实现交通 AI 问答页（`TrafficAiChat.vue`）与风险预测对接页（`Pred.vue`）

**Files:**
- Modify: `front-end-template-1-master/src/views/TrafficAiChat.vue`
- Modify: `front-end-template-1-master/src/views/AiChatModern.css`
- Modify: `front-end-template-1-master/src/views/Pred.vue`

**Interfaces:**
- Consumes: `http://localhost:5001` Socket.IO 事件（`send_message`/`stop_generation`/`ai_chunk`/`ai_response`/`ai_stopped`/`error`）、`GET /api/traffic/stats`（展示当前已注入的库内统计摘要条）、`POST /api/traffic/predict`（`Pred.vue` 联调入口）。
- Produces: 独立交通 AI 问答子界面（`localStorage` 键 `traffic_ai_chat_sessions_v1`）与交通版风险预测对接页。

- [ ] **Step 1: 实现 `TrafficAiChat.vue` 并微调 `AiChatModern.css`**

基于 `AiChat.vue` 已验证的流式、断线重连、30 秒首包/60 秒超时、停止生成、Markdown 安全渲染与多会话持久化架构构建独立交通问答页：
- 存储键改为 `traffic_ai_chat_sessions_v1`（与医疗版彻底隔离）。
- 顶部显示当前已关联的交通库数据摘要胶囊（从 `/api/traffic/stats` 获取，如“已接入 99,973 条道路风险数据 · 平均风险 0.3826”）。
- 欢迎区改为交通风险 AI 助手主题 + 4 个交通快捷提问卡片（如“当前数据库道路风险总体情况如何？”“雨天、雾天和晴天的事故风险差异有多大？”“夜间高曲率高速路段怎么降低事故风险？”“如何解读曲率、限速与事故风险的关系？”）。
- 底部固定**交通安全免责声明**：“AI 分析与风险建议仅供参考，请严格遵守交通法规，以实际路况及交管部门指引为准”。

- [ ] **Step 2: 改造 `Pred.vue` 为交通风险预测对接页**

替换为基于 `traffic_road_risk` 12 个特征的纯交通表单（`road_type`、`num_lanes`、`curvature`、`speed_limit`、`lighting`、`weather`、`road_signs_present`、`public_road`、`time_of_day`、`holiday`、`school_season`、`num_reported_accidents`），提交时调用 `POST /api/traffic/predict`：
- 若成员 4 接口已就绪，展示返回的风险值、风险档位、置信度及相似风险记录；
- 若返回 404/500/网络异常，在页面结果区优雅展示“神经网络预测接口 `/traffic/predict` 待成员 4 模型联调接入”状态横幅，无未捕获异常、无医疗文案残留。

- [ ] **Step 3: 验证前端构建通过**

Run in `front-end-template-1-master`:
```powershell
$env:NODE_OPTIONS='--openssl-legacy-provider'; npm run build
```
Expected: `Build complete.` 且退出码 0。

- [ ] **Step 4: Commit**

```powershell
git add front-end-template-1-master/src/views/TrafficAiChat.vue front-end-template-1-master/src/views/AiChatModern.css front-end-template-1-master/src/views/Pred.vue
git commit -m "feat(member3): implement TrafficAiChat.vue and traffic-ready Pred.vue"
```

---

### Task 8: 全链路实测验证、交通演示用例文档与截图交付

**Files:**
- Create: `medical-data-visualization-py-main/docs/交通AI对话演示用例.md`
- Modify: `medical-data-visualization-py-main/docs/成员3-任务完成清单.md`
- Create: `medical-data-visualization-py-main/docs/screenshots/traffic-*.png`

**Interfaces:**
- Consumes: 本地运行的 `app.py`（5000）、`websocket_chat.py`（5001）、前端开发服务（8080）。
- Produces: 经实测的演示用例文档、关键页面截图、更新后的成员 3 交付清单与最终回归报告。

- [ ] **Step 1: 启动三端服务并做端到端功能验证**

验证以下 6 项并记录真实输出：
1. `/api/traffic/stats` 返回 200，总览页 KPI 与图表真实渲染；
2. 道路风险数据页按 `weather=rainy`、`road_type=highway`、`min_risk=0.7` 筛选正常，清空筛选与无结果态正常；
3. 实时推送演示页推送 1 条高风险记录，立即消费后收到 `traffic_synced` 且追踪状态变为 `applied`、总条数 `+1`；
4. 交通 AI 问答页提问“当前数据库道路风险总体情况如何？”，流式回答能准确引用库内真实统计；验证多轮追问、停止生成、多会话刷新持久化与安全兜底；
5. 风险预测页提交时对 404 优雅提示，无医疗文案残留；
6. 核对 `cases` 表仍为 328 条。

- [ ] **Step 2: 截取页面演示截图并更新文档**

保存截图到 `docs/screenshots/`（总览、数据筛选、实时推送、交通 AI 回答），编写 `docs/交通AI对话演示用例.md` 并更新 `docs/成员3-任务完成清单.md`。

- [ ] **Step 3: 最终静态与回归检查**

Run:
```powershell
git diff origin/main -- traffic/ spiders/
.\.venv\Scripts\python.exe -m pytest tests/ -q
```
以及在 `front-end-template-1-master` 中运行：
```powershell
$env:NODE_OPTIONS='--openssl-legacy-provider'; npm run build
```
Expected: `traffic/` 与 `spiders/` 零改动；pytest 全部通过；`npm run build` 通过；`git status --short` 不含 `.env`/模型/构建产物。

- [ ] **Step 4: Commit**

```powershell
git add docs/交通AI对话演示用例.md docs/成员3-任务完成清单.md docs/screenshots/
git commit -m "docs(member3): add traffic AI demo cases, screenshots and completion checklist"
```
