<template>
  <div class="traffic-overview">
    <div class="overview-toolbar">
      <div class="toolbar-left">
        <span class="badge-ws" :class="wsStatus">
          <span class="dot"></span>
          {{ wsStatusLabel }}
        </span>
        <span class="refresh-time" v-if="lastUpdated">
          最近刷新：{{ lastUpdated }}
        </span>
        <span class="sync-notice" v-if="autoRefreshNotice">
          {{ autoRefreshNotice }}
        </span>
      </div>
      <div class="toolbar-right">
        <el-button
          size="small"
          type="primary"
          icon="el-icon-refresh"
          :loading="loading"
          @click="loadAll(false)"
        >
          刷新数据
        </el-button>
        <el-button
          size="small"
          plain
          @click="$router.push('/realtime-push')"
        >
          前往实时推送演示
        </el-button>
      </div>
    </div>

    <div v-if="errorMessage" class="error-banner">
      <span>{{ errorMessage }}</span>
      <el-button size="mini" type="danger" plain @click="loadAll(false)">
        重试
      </el-button>
    </div>

    <!-- KPI 卡片 -->
    <div class="kpi-grid" v-loading="loading">
      <div class="kpi-card">
        <div class="kpi-label">道路风险样本总量</div>
        <div class="kpi-value">{{ formatNumber(stats.roadRiskTotal) }}</div>
        <div class="kpi-sub">数据表：traffic_road_risk</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">平均事故风险指数</div>
        <div class="kpi-value highlight-warn">
          {{ formatFixed(stats.avgRisk, 4) }}
        </div>
        <div class="kpi-sub">
          区间：{{ formatFixed(stats.minRisk, 2) }} ~ {{ formatFixed(stats.maxRisk, 2) }}
        </div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">事故预测样本 / 事故率</div>
        <div class="kpi-value highlight-accent">
          {{ formatNumber(stats.sampleTotal) }}
          <span class="kpi-unit">
            ({{ (Number(stats.accidentRate || 0) * 100).toFixed(2) }}%)
          </span>
        </div>
        <div class="kpi-sub">
          正样本（发生事故）：{{ formatNumber(stats.accidentCount) }} 条
        </div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">实时同步调度状态</div>
        <div class="kpi-value" :class="syncRunning ? 'highlight-ok' : 'highlight-muted'">
          {{ syncRunning ? '运行中' : '待机' }}
        </div>
        <div class="kpi-sub">
          待处理队列：{{ pendingIncomingCount }} 条 · 同步日志 {{ recentLogs.length }} 条
        </div>
      </div>
    </div>

    <!-- 2x2 图表与兼容槽位 -->
    <div class="charts-grid">
      <div class="panel-card">
        <div class="panel-header">
          <h3>不同天气条件平均事故风险</h3>
          <span class="panel-tag">/traffic/stats · byWeather</span>
        </div>
        <div ref="weatherChart" class="chart-box"></div>
      </div>

      <div class="panel-card">
        <div class="panel-header">
          <h3>不同道路类型平均事故风险</h3>
          <span class="panel-tag">/traffic/stats · byRoadType</span>
        </div>
        <div ref="roadTypeChart" class="chart-box"></div>
      </div>

      <!-- 前向兼容槽位 A：有 byLighting 画光照对比图，否则展示高风险路段 Top 8 -->
      <div class="panel-card">
        <div class="panel-header">
          <h3>{{ hasLightingData ? '不同光照条件平均事故风险' : '高风险路段 Top 8 实时监控' }}</h3>
          <span class="panel-tag">
            {{ hasLightingData ? '/traffic/stats · byLighting' : '/traffic/risk/list · TOP 8' }}
          </span>
        </div>
        <div v-if="hasLightingData" ref="lightingChart" class="chart-box"></div>
        <div v-else class="top-table-wrap">
          <el-table
            :data="topRiskList"
            size="mini"
            class="dark-table"
            max-height="290"
            empty-text="暂无高风险路段数据"
          >
            <el-table-column prop="id" label="ID" width="76" />
            <el-table-column prop="road_type" label="道路类型" width="90">
              <template slot-scope="{ row }">{{ translateRoadType(row.road_type) }}</template>
            </el-table-column>
            <el-table-column prop="weather" label="天气" width="76">
              <template slot-scope="{ row }">{{ translateWeather(row.weather) }}</template>
            </el-table-column>
            <el-table-column prop="lighting" label="光照" width="76">
              <template slot-scope="{ row }">{{ translateLighting(row.lighting) }}</template>
            </el-table-column>
            <el-table-column prop="speed_limit" label="限速" width="66" />
            <el-table-column prop="curvature" label="曲率" width="72">
              <template slot-scope="{ row }">{{ formatFixed(row.curvature, 2) }}</template>
            </el-table-column>
            <el-table-column prop="accident_risk" label="风险值" width="88">
              <template slot-scope="{ row }">
                <span class="risk-pill" :class="riskClass(row.accident_risk)">
                  {{ formatFixed(row.accident_risk, 4) }}
                </span>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>

      <!-- 前向兼容槽位 B：有 riskLevels 画风险分档图，否则展示实时同步日志概览 -->
      <div class="panel-card">
        <div class="panel-header">
          <h3>{{ normalizedRiskLevels.length ? '道路风险分档分布' : '实时同步日志与数据概览' }}</h3>
          <span class="panel-tag">
            {{ normalizedRiskLevels.length ? '/traffic/stats · riskLevels' : '/traffic/stats · sync' }}
          </span>
        </div>
        <div v-if="normalizedRiskLevels.length" ref="riskLevelChart" class="chart-box"></div>
        <div v-else class="sync-overview">
          <div class="sync-summary-row">
            <div class="summary-item">
              <span class="label">数据链路</span>
              <span class="val">push → 队列 → 消费入库 → WS 广播</span>
            </div>
            <div class="summary-item">
              <span class="label">最近同步批次</span>
              <span class="val">{{ latestLog ? latestLog.batch_id : '暂无记录' }}</span>
            </div>
          </div>
          <div class="log-list" v-if="recentLogs.length">
            <div class="log-item" v-for="(log, idx) in recentLogs.slice(0, 6)" :key="idx">
              <span class="log-badge" :class="log.status === 'success' ? 'ok' : 'warn'">
                {{ log.status || 'done' }}
              </span>
              <span class="log-dataset">{{ log.dataset_code || 'road_risk' }}</span>
              <span class="log-counts">
                新增 {{ log.inserted !== undefined ? log.inserted : (log.rows_inserted || 0) }} / 更新 {{ log.updated !== undefined ? log.updated : (log.rows_updated || 0) }}
              </span>
              <span class="log-time">{{ log.sync_time || log.finished_at || log.started_at || '' }}</span>
            </div>
          </div>
          <div v-else class="empty-sync">暂无同步日志记录</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import * as echarts from 'echarts'
import { createTrafficSyncClient } from '../utils/trafficSync'

const WEATHER_LABELS = {
  rainy: '雨天 (rainy)',
  foggy: '雾天 (foggy)',
  clear: '晴天 (clear)',
}

const ROAD_LABELS = {
  urban: '城市道路',
  highway: '高速公路',
  rural: '乡村道路',
}

const LIGHTING_LABELS = {
  night: '夜间',
  dim: '昏暗',
  daylight: '白天',
}

export default {
  name: 'TrafficOverview',
  data() {
    return {
      loading: false,
      errorMessage: '',
      lastUpdated: '',
      autoRefreshNotice: '',
      wsStatus: 'disconnected',
      stats: {
        roadRiskTotal: 0,
        avgRisk: 0,
        minRisk: 0,
        maxRisk: 0,
        sampleTotal: 0,
        accidentCount: 0,
        accidentRate: 0,
        byWeather: [],
        byRoadType: [],
        byLighting: [],
        riskLevels: null,
        sync: {},
      },
      topRiskList: [],
      charts: {
        weather: null,
        roadType: null,
        lighting: null,
        riskLevel: null,
      },
      syncClient: null,
      noticeTimer: null,
    }
  },
  computed: {
    wsStatusLabel() {
      if (this.wsStatus === 'connected') return 'WS 实时通道已连接'
      if (this.wsStatus === 'connecting') return 'WS 连接中...'
      return 'WS 未连接（支持手动刷新）'
    },
    syncRunning() {
      const sync = this.stats.sync || {}
      return Boolean(
        sync.scheduler_running !== undefined ? sync.scheduler_running : sync.running
      )
    },
    pendingIncomingCount() {
      const sync = this.stats.sync || {}
      if (sync.pending !== undefined) return sync.pending
      return sync.pending_incoming || 0
    },
    recentLogs() {
      return (this.stats.sync && this.stats.sync.recent_logs) || []
    },
    latestLog() {
      return this.recentLogs.length ? this.recentLogs[0] : null
    },
    hasLightingData() {
      return Array.isArray(this.stats.byLighting) && this.stats.byLighting.length > 0
    },
    normalizedRiskLevels() {
      return this.normalizeRiskLevels(this.stats.riskLevels)
    },
  },
  mounted() {
    this.loadAll(false)
    this.initSyncClient()
    window.addEventListener('resize', this.handleResize)
  },
  beforeDestroy() {
    window.removeEventListener('resize', this.handleResize)
    if (this.syncClient) {
      this.syncClient.disconnect()
      this.syncClient = null
    }
    if (this.noticeTimer) {
      clearTimeout(this.noticeTimer)
    }
    Object.keys(this.charts).forEach((key) => {
      if (this.charts[key]) {
        this.charts[key].dispose()
        this.charts[key] = null
      }
    })
  },
  methods: {
    normalizeRiskLevels(raw) {
      if (!raw) return []
      if (Array.isArray(raw)) {
        return raw
          .filter((item) => item && item.name !== undefined)
          .map((item) => ({
            name: String(item.name),
            value: Number(item.value || 0),
          }))
      }
      if (typeof raw === 'object') {
        const map = { low: '低风险 (<0.3)', medium: '中风险 (0.3~0.7)', high: '高风险 (≥0.7)' }
        return Object.keys(raw).map((k) => ({
          name: map[k] || k,
          value: Number(raw[k] || 0),
        }))
      }
      return []
    },
    initSyncClient() {
      this.syncClient = createTrafficSyncClient({
        http: this.$http,
        onStatusChange: (status) => {
          this.wsStatus = status
        },
        onDataUpdated: () => {
          this.loadAll(true)
        },
      })
      this.syncClient.connect()
    },
    async loadAll(isAuto) {
      this.loading = true
      this.errorMessage = ''
      try {
        const [statsRes, listRes] = await Promise.all([
          this.$http.get('/traffic/stats'),
          this.$http.get('/traffic/risk/list', { params: { page: 1, page_size: 8 } }),
        ])
        if (statsRes && statsRes.code === 200 && statsRes.data) {
          this.stats = Object.assign(
            {
              roadRiskTotal: 0,
              avgRisk: 0,
              minRisk: 0,
              maxRisk: 0,
              sampleTotal: 0,
              accidentCount: 0,
              accidentRate: 0,
              byWeather: [],
              byRoadType: [],
              byLighting: [],
              riskLevels: null,
              sync: {},
            },
            statsRes.data
          )
          if (this.syncClient) {
            this.syncClient.seedBaseline(this.stats)
            this.syncClient.setSchedulerActive(this.syncRunning)
          }
        } else {
          throw new Error((statsRes && statsRes.message) || '获取交通统计失败')
        }

        if (listRes && listRes.code === 200 && listRes.data) {
          this.topRiskList = listRes.data.list || []
        }

        this.lastUpdated = this.formatNow()
        if (isAuto) {
          this.showAutoNotice('检测到数据库实时更新，大屏数据已自动刷新')
        }
        this.$nextTick(() => {
          this.renderCharts()
        })
      } catch (err) {
        this.errorMessage = `数据加载失败：${(err && err.message) || '请确认 Flask 后端（5000 端口）与 MySQL 已启动'}`
      } finally {
        this.loading = false
      }
    },
    showAutoNotice(text) {
      this.autoRefreshNotice = text
      if (this.noticeTimer) clearTimeout(this.noticeTimer)
      this.noticeTimer = setTimeout(() => {
        this.autoRefreshNotice = ''
      }, 5000)
    },
    renderCharts() {
      this.renderBarChart(
        'weather',
        this.$refs.weatherChart,
        (this.stats.byWeather || []).map((i) => ({
          name: WEATHER_LABELS[i.name] || i.name,
          value: Number(i.value || 0),
        })),
        ['#38bdf8', '#f59e0b', '#34d399']
      )

      this.renderBarChart(
        'roadType',
        this.$refs.roadTypeChart,
        (this.stats.byRoadType || []).map((i) => ({
          name: ROAD_LABELS[i.name] || i.name,
          value: Number(i.value || 0),
        })),
        ['#818cf8', '#22d3ee', '#fb7185']
      )

      if (this.hasLightingData && this.$refs.lightingChart) {
        this.renderBarChart(
          'lighting',
          this.$refs.lightingChart,
          this.stats.byLighting.map((i) => ({
            name: LIGHTING_LABELS[i.name] || i.name,
            value: Number(i.value || 0),
          })),
          ['#f43f5e', '#f59e0b', '#38bdf8']
        )
      }

      if (this.normalizedRiskLevels.length && this.$refs.riskLevelChart) {
        this.renderPieChart('riskLevel', this.$refs.riskLevelChart, this.normalizedRiskLevels)
      }
    },
    renderBarChart(key, el, items, colors) {
      if (!el) return
      if (!this.charts[key]) {
        this.charts[key] = echarts.init(el)
      }
      const option = {
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          backgroundColor: 'rgba(15, 23, 42, 0.92)',
          borderColor: '#334155',
          textStyle: { color: '#e2e8f0' },
        },
        grid: { left: 48, right: 24, top: 28, bottom: 36 },
        xAxis: {
          type: 'category',
          data: items.map((i) => i.name),
          axisLine: { lineStyle: { color: '#334155' } },
          axisLabel: { color: '#cbd5e1', fontSize: 12 },
        },
        yAxis: {
          type: 'value',
          min: 0,
          max: (v) => Math.min(1, Math.ceil((v.max + 0.08) * 10) / 10),
          splitLine: { lineStyle: { color: 'rgba(148, 163, 184, 0.14)' } },
          axisLabel: { color: '#94a3b8' },
        },
        series: [
          {
            type: 'bar',
            barWidth: 42,
            data: items.map((item, idx) => ({
              value: item.value,
              itemStyle: {
                color: colors[idx % colors.length],
                borderRadius: [6, 6, 0, 0],
              },
            })),
            label: {
              show: true,
              position: 'top',
              color: '#e2e8f0',
              formatter: ({ value }) => Number(value).toFixed(4),
            },
          },
        ],
      }
      this.charts[key].setOption(option, true)
    },
    renderPieChart(key, el, items) {
      if (!el) return
      if (!this.charts[key]) {
        this.charts[key] = echarts.init(el)
      }
      this.charts[key].setOption(
        {
          tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
          legend: { bottom: 4, textStyle: { color: '#cbd5e1' } },
          series: [
            {
              type: 'pie',
              radius: ['42%', '70%'],
              center: ['50%', '45%'],
              label: { color: '#e2e8f0' },
              data: items,
              color: ['#34d399', '#f59e0b', '#f43f5e'],
            },
          ],
        },
        true
      )
    },
    handleResize() {
      Object.keys(this.charts).forEach((key) => {
        if (this.charts[key]) this.charts[key].resize()
      })
    },
    formatNumber(val) {
      const n = Number(val || 0)
      return n.toLocaleString('zh-CN')
    },
    formatFixed(val, digits) {
      const n = Number(val || 0)
      return Number.isNaN(n) ? '0' : n.toFixed(digits)
    },
    formatNow() {
      const d = new Date()
      const pad = (n) => String(n).padStart(2, '0')
      return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
    },
    translateWeather(v) {
      return { rainy: '雨天', foggy: '雾天', clear: '晴天' }[v] || v
    },
    translateRoadType(v) {
      return ROAD_LABELS[v] || v
    },
    translateLighting(v) {
      return LIGHTING_LABELS[v] || v
    },
    riskClass(val) {
      const n = Number(val || 0)
      if (n >= 0.7) return 'high'
      if (n >= 0.3) return 'mid'
      return 'low'
    },
  },
}
</script>

<style lang="less" scoped>
.traffic-overview {
  padding: 18px 28px 32px;
  color: #e2e8f0;
  min-height: calc(100vh - 76px);
  box-sizing: border-box;
}

.overview-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}

.badge-ws {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 12px;
  background: rgba(30, 41, 59, 0.85);
  border: 1px solid #334155;
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #94a3b8;
  }
  &.connected {
    border-color: rgba(52, 211, 153, 0.5);
    color: #6ee7b7;
    .dot {
      background: #34d399;
    }
  }
  &.connecting {
    border-color: rgba(245, 158, 11, 0.5);
    color: #fcd34d;
    .dot {
      background: #f59e0b;
    }
  }
}

.refresh-time {
  font-size: 13px;
  color: #94a3b8;
}

.sync-notice {
  font-size: 12px;
  color: #6ee7b7;
  background: rgba(16, 185, 129, 0.14);
  border: 1px solid rgba(52, 211, 153, 0.35);
  padding: 3px 10px;
  border-radius: 6px;
}

.error-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 16px;
  margin-bottom: 16px;
  border-radius: 8px;
  background: rgba(244, 63, 94, 0.14);
  border: 1px solid rgba(244, 63, 94, 0.45);
  color: #fda4af;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 18px;
}

.kpi-card {
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(56, 189, 248, 0.25);
  border-radius: 12px;
  padding: 18px 20px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
}

.kpi-label {
  font-size: 13px;
  color: #94a3b8;
  margin-bottom: 8px;
}

.kpi-value {
  font-size: 28px;
  font-weight: 700;
  color: #f8fafc;
  margin-bottom: 6px;
  .kpi-unit {
    font-size: 15px;
    font-weight: 500;
    color: #94a3b8;
    margin-left: 4px;
  }
  &.highlight-warn {
    color: #fbbf24;
  }
  &.highlight-accent {
    color: #38bdf8;
  }
  &.highlight-ok {
    color: #34d399;
  }
  &.highlight-muted {
    color: #cbd5e1;
  }
}

.kpi-sub {
  font-size: 12px;
  color: #64748b;
}

.charts-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}

.panel-card {
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 12px;
  padding: 16px 18px;
  min-height: 350px;
  display: flex;
  flex-direction: column;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
  h3 {
    margin: 0;
    font-size: 16px;
    color: #f1f5f9;
  }
  .panel-tag {
    font-size: 11px;
    color: #38bdf8;
    background: rgba(56, 189, 248, 0.12);
    padding: 2px 8px;
    border-radius: 4px;
  }
}

.chart-box {
  width: 100%;
  height: 295px;
}

.top-table-wrap {
  flex: 1;
}

.risk-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  &.high {
    background: rgba(244, 63, 94, 0.2);
    color: #fda4af;
  }
  &.mid {
    background: rgba(245, 158, 11, 0.2);
    color: #fcd34d;
  }
  &.low {
    background: rgba(52, 211, 153, 0.2);
    color: #6ee7b7;
  }
}

.sync-overview {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 4px;
}

.sync-summary-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  background: rgba(30, 41, 59, 0.7);
  .summary-item {
    display: flex;
    justify-content: space-between;
    font-size: 13px;
    .label {
      color: #94a3b8;
    }
    .val {
      color: #e2e8f0;
    }
  }
}

.log-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.log-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  background: rgba(30, 41, 59, 0.55);
  font-size: 12px;
  .log-badge {
    padding: 2px 6px;
    border-radius: 4px;
    &.ok {
      background: rgba(16, 185, 129, 0.2);
      color: #6ee7b7;
    }
    &.warn {
      background: rgba(245, 158, 11, 0.2);
      color: #fcd34d;
    }
  }
  .log-dataset {
    color: #38bdf8;
    font-weight: 500;
  }
  .log-counts {
    color: #e2e8f0;
  }
  .log-time {
    color: #94a3b8;
  }
}

.empty-sync {
  color: #64748b;
  font-size: 13px;
  text-align: center;
  padding: 28px 0;
}

/deep/ .dark-table {
  background: transparent;
  color: #e2e8f0;
  &::before {
    display: none;
  }
  th,
  tr {
    background: rgba(15, 23, 42, 0.65);
    color: #cbd5e1;
  }
  td,
  th.is-leaf {
    border-bottom: 1px solid rgba(51, 65, 85, 0.7);
  }
  .el-table__body tr:hover > td {
    background: rgba(30, 41, 59, 0.9);
  }
}

@media (max-width: 1200px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .charts-grid {
    grid-template-columns: 1fr;
  }
}
</style>
