<template>
  <div class="traffic-table-page">
    <div class="page-header">
      <div class="header-left">
        <h2>道路风险数据管理</h2>
        <span class="badge-ws" :class="wsStatus">
          <span class="dot"></span>
          {{ wsStatusLabel }}
        </span>
        <span class="meta-text" v-if="lastUpdated">最近刷新：{{ lastUpdated }}</span>
      </div>
      <div class="header-right">
        <el-button
          size="small"
          type="primary"
          icon="el-icon-refresh"
          :loading="loading"
          @click="fetchList(false)"
        >
          刷新数据
        </el-button>
      </div>
    </div>

    <!-- 筛选区 -->
    <div class="filter-bar">
      <div class="filter-item">
        <label>天气条件</label>
        <el-select v-model="filters.weather" size="small" clearable placeholder="全部天气">
          <el-option label="晴天 (clear)" value="clear" />
          <el-option label="雾天 (foggy)" value="foggy" />
          <el-option label="雨天 (rainy)" value="rainy" />
        </el-select>
      </div>

      <div class="filter-item">
        <label>道路类型</label>
        <el-select v-model="filters.road_type" size="small" clearable placeholder="全部道路">
          <el-option label="城市道路 (urban)" value="urban" />
          <el-option label="高速公路 (highway)" value="highway" />
          <el-option label="乡村道路 (rural)" value="rural" />
        </el-select>
      </div>

      <div class="filter-item">
        <label>最低风险阈值 (0 ~ 1)</label>
        <el-input-number
          v-model="filters.min_risk"
          size="small"
          :min="0"
          :max="1"
          :step="0.05"
          :precision="2"
          controls-position="right"
          placeholder="不限"
        />
      </div>

      <div class="filter-actions">
        <el-button size="small" type="primary" icon="el-icon-search" @click="handleSearch">
          查询
        </el-button>
        <el-button size="small" @click="handleReset">重置</el-button>
      </div>
    </div>

    <div v-if="errorMessage" class="error-banner">
      <span>{{ errorMessage }}</span>
      <el-button size="mini" type="danger" plain @click="fetchList(false)">重试</el-button>
    </div>

    <!-- 数据表格 -->
    <div class="table-card" v-loading="loading">
      <el-table
        :data="rows"
        class="dark-table"
        style="width: 100%"
        empty-text="当前筛选条件下暂无道路风险记录"
      >
        <el-table-column prop="id" label="ID" width="84" />
        <el-table-column prop="road_type" label="道路类型" width="110">
          <template slot-scope="{ row }">{{ translateRoadType(row.road_type) }}</template>
        </el-table-column>
        <el-table-column prop="num_lanes" label="车道数" width="80" align="center" />
        <el-table-column prop="curvature" label="道路曲率" width="96" align="center">
          <template slot-scope="{ row }">{{ formatFixed(row.curvature, 3) }}</template>
        </el-table-column>
        <el-table-column prop="speed_limit" label="限速" width="80" align="center" />
        <el-table-column prop="lighting" label="光照" width="90" align="center">
          <template slot-scope="{ row }">{{ translateLighting(row.lighting) }}</template>
        </el-table-column>
        <el-table-column prop="weather" label="天气" width="90" align="center">
          <template slot-scope="{ row }">{{ translateWeather(row.weather) }}</template>
        </el-table-column>
        <el-table-column prop="time_of_day" label="时段" width="96" align="center">
          <template slot-scope="{ row }">{{ translateTimeOfDay(row.time_of_day) }}</template>
        </el-table-column>
        <el-table-column prop="num_reported_accidents" label="历史事故数" width="102" align="center" />
        <el-table-column prop="accident_risk" label="事故风险值" width="136" align="center">
          <template slot-scope="{ row }">
            <span class="risk-pill" :class="riskClass(row.accident_risk)">
              {{ formatFixed(row.accident_risk, 4) }} · {{ riskLevelLabel(row.accident_risk) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" min-width="160" />
      </el-table>

      <div class="pagination-bar">
        <span class="total-info">共 {{ total.toLocaleString('zh-CN') }} 条道路风险记录</span>
        <el-pagination
          background
          layout="sizes, prev, pager, next, jumper"
          :current-page="page"
          :page-sizes="[10, 20, 50]"
          :page-size="pageSize"
          :total="total"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </div>
  </div>
</template>

<script>
import { createTrafficSyncClient } from '../utils/trafficSync'

export default {
  name: 'TrafficTableData',
  data() {
    return {
      loading: false,
      errorMessage: '',
      lastUpdated: '',
      wsStatus: 'disconnected',
      filters: {
        weather: '',
        road_type: '',
        min_risk: undefined,
      },
      page: 1,
      pageSize: 20,
      total: 0,
      rows: [],
      syncClient: null,
    }
  },
  computed: {
    wsStatusLabel() {
      if (this.wsStatus === 'connected') return 'WS 实时监听中'
      if (this.wsStatus === 'connecting') return 'WS 连接中...'
      return 'WS 未连接'
    },
  },
  mounted() {
    this.fetchList(false)
    this.syncClient = createTrafficSyncClient({
      http: this.$http,
      onStatusChange: (status) => {
        this.wsStatus = status
      },
      onDataUpdated: () => {
        this.fetchList(true)
      },
    })
    this.syncClient.connect()
  },
  beforeDestroy() {
    if (this.syncClient) {
      this.syncClient.disconnect()
      this.syncClient = null
    }
  },
  methods: {
    buildQueryParams() {
      const params = {
        page: this.page,
        page_size: this.pageSize,
      }
      if (this.filters.weather) {
        params.weather = this.filters.weather
      }
      if (this.filters.road_type) {
        params.road_type = this.filters.road_type
      }
      if (
        this.filters.min_risk !== undefined &&
        this.filters.min_risk !== null &&
        this.filters.min_risk !== ''
      ) {
        params.min_risk = Number(this.filters.min_risk)
      }
      return params
    },
    async fetchList(isAuto) {
      this.loading = true
      this.errorMessage = ''
      try {
        const res = await this.$http.get('/traffic/risk/list', {
          params: this.buildQueryParams(),
        })
        if (res && res.code === 200 && res.data) {
          this.rows = res.data.list || []
          this.total = Number(res.data.total || 0)
          this.lastUpdated = this.formatNow()
          if (isAuto) {
            this.$message.success('检测到数据库实时更新，列表已自动刷新')
          }
        } else {
          throw new Error((res && res.message) || '查询道路风险数据失败')
        }
      } catch (err) {
        this.errorMessage = `加载道路风险数据失败：${(err && err.message) || '请确认 Flask 后端已启动'}`
      } finally {
        this.loading = false
      }
    },
    handleSearch() {
      this.page = 1
      this.fetchList(false)
    },
    handleReset() {
      this.filters = {
        weather: '',
        road_type: '',
        min_risk: undefined,
      }
      this.page = 1
      this.fetchList(false)
    },
    handleSizeChange(size) {
      this.pageSize = size
      this.page = 1
      this.fetchList(false)
    },
    handlePageChange(nextPage) {
      this.page = nextPage
      this.fetchList(false)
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
      return { clear: '晴天', foggy: '雾天', rainy: '雨天' }[v] || v
    },
    translateRoadType(v) {
      return { urban: '城市道路', highway: '高速公路', rural: '乡村道路' }[v] || v
    },
    translateLighting(v) {
      return { night: '夜间', dim: '昏暗', daylight: '白天' }[v] || v
    },
    translateTimeOfDay(v) {
      return { morning: '上午', afternoon: '下午', evening: '晚间' }[v] || v
    },
    riskClass(val) {
      const n = Number(val || 0)
      if (n >= 0.7) return 'high'
      if (n >= 0.3) return 'mid'
      return 'low'
    },
    riskLevelLabel(val) {
      const n = Number(val || 0)
      if (n >= 0.7) return '高'
      if (n >= 0.3) return '中'
      return '低'
    },
  },
}
</script>

<style lang="less" scoped>
.traffic-table-page {
  padding: 18px 28px 32px;
  color: #e2e8f0;
  min-height: calc(100vh - 76px);
  box-sizing: border-box;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
  .header-left {
    display: flex;
    align-items: center;
    gap: 14px;
    flex-wrap: wrap;
    h2 {
      margin: 0;
      font-size: 20px;
      color: #f8fafc;
    }
  }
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

.meta-text {
  font-size: 13px;
  color: #94a3b8;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 16px;
  padding: 16px 18px;
  margin-bottom: 16px;
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 12px;
}

.filter-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  label {
    font-size: 12px;
    color: #94a3b8;
  }
}

.filter-actions {
  display: flex;
  gap: 8px;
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

.table-card {
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 12px;
  padding: 16px;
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

.pagination-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 16px;
  .total-info {
    font-size: 13px;
    color: #94a3b8;
  }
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
</style>
