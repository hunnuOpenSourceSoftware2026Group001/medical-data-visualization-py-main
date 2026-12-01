<template>
  <div class="realtime-push-page">
    <!-- 顶部状态栏 -->
    <div class="status-bar">
      <div class="status-left">
        <h2>数据库实时更新推送演示</h2>
        <span class="badge-ws" :class="wsStatus">
          <span class="dot"></span>
          {{ wsStatusLabel }}
        </span>
        <span class="total-pill">
          当前库内道路风险总量：<strong>{{ roadRiskTotal.toLocaleString('zh-CN') }}</strong> 条
        </span>
      </div>
      <div class="status-right">
        <span class="scheduler-tag" :class="schedulerRunning ? 'on' : 'off'">
          定时调度器：{{ schedulerRunning ? '运行中 (5s)' : '已停止' }}
        </span>
        <el-button
          size="small"
          :type="schedulerRunning ? 'warning' : 'success'"
          :loading="schedulerBusy"
          @click="toggleScheduler"
        >
          {{ schedulerRunning ? '停止定时调度器' : '启动 5 秒定时调度器' }}
        </el-button>
        <el-button
          size="small"
          type="primary"
          plain
          :loading="consuming"
          @click="triggerConsume"
        >
          立即消费入库
        </el-button>
      </div>
    </div>

    <div class="main-grid">
      <!-- 左侧：13 字段实时推送表单 -->
      <div class="panel-card form-panel">
        <div class="panel-header">
          <h3>推送新道路风险记录（13 字段）</h3>
          <el-button size="mini" type="warning" plain @click="fillHighRiskPreset">
            一键填充高风险样例
          </el-button>
        </div>

        <el-form :model="form" label-position="top" size="small" class="push-form">
          <div class="form-grid">
            <el-form-item label="道路类型 (road_type)">
              <el-select v-model="form.road_type" style="width: 100%">
                <el-option label="高速公路 (highway)" value="highway" />
                <el-option label="城市道路 (urban)" value="urban" />
                <el-option label="乡村道路 (rural)" value="rural" />
              </el-select>
            </el-form-item>

            <el-form-item label="车道数 (num_lanes)">
              <el-input-number v-model="form.num_lanes" :min="1" :max="4" style="width: 100%" />
            </el-form-item>

            <el-form-item label="道路曲率 (curvature, 0~1)">
              <el-input-number
                v-model="form.curvature"
                :min="0"
                :max="1"
                :step="0.01"
                :precision="3"
                style="width: 100%"
              />
            </el-form-item>

            <el-form-item label="限速 (speed_limit)">
              <el-select v-model="form.speed_limit" style="width: 100%">
                <el-option :value="25" label="25" />
                <el-option :value="35" label="35" />
                <el-option :value="45" label="45" />
                <el-option :value="60" label="60" />
                <el-option :value="70" label="70" />
              </el-select>
            </el-form-item>

            <el-form-item label="光照条件 (lighting)">
              <el-select v-model="form.lighting" style="width: 100%">
                <el-option label="夜间 (night)" value="night" />
                <el-option label="昏暗 (dim)" value="dim" />
                <el-option label="白天 (daylight)" value="daylight" />
              </el-select>
            </el-form-item>

            <el-form-item label="天气条件 (weather)">
              <el-select v-model="form.weather" style="width: 100%">
                <el-option label="雨天 (rainy)" value="rainy" />
                <el-option label="雾天 (foggy)" value="foggy" />
                <el-option label="晴天 (clear)" value="clear" />
              </el-select>
            </el-form-item>

            <el-form-item label="时段 (time_of_day)">
              <el-select v-model="form.time_of_day" style="width: 100%">
                <el-option label="上午 (morning)" value="morning" />
                <el-option label="下午 (afternoon)" value="afternoon" />
                <el-option label="晚间 (evening)" value="evening" />
              </el-select>
            </el-form-item>

            <el-form-item label="历史事故数 (num_reported_accidents)">
              <el-input-number
                v-model="form.num_reported_accidents"
                :min="0"
                :max="10"
                style="width: 100%"
              />
            </el-form-item>

            <el-form-item label="事故风险值 (accident_risk, 0~1)">
              <el-input-number
                v-model="form.accident_risk"
                :min="0"
                :max="1"
                :step="0.01"
                :precision="4"
                style="width: 100%"
              />
            </el-form-item>

            <el-form-item label="交通标志 (road_signs_present)">
              <el-switch
                v-model="form.road_signs_present"
                :active-value="1"
                :inactive-value="0"
                active-text="有"
                inactive-text="无"
              />
            </el-form-item>

            <el-form-item label="公共道路 (public_road)">
              <el-switch
                v-model="form.public_road"
                :active-value="1"
                :inactive-value="0"
                active-text="是"
                inactive-text="否"
              />
            </el-form-item>

            <el-form-item label="节假日 (holiday)">
              <el-switch
                v-model="form.holiday"
                :active-value="1"
                :inactive-value="0"
                active-text="是"
                inactive-text="否"
              />
            </el-form-item>

            <el-form-item label="开学季 (school_season)">
              <el-switch
                v-model="form.school_season"
                :active-value="1"
                :inactive-value="0"
                active-text="是"
                inactive-text="否"
              />
            </el-form-item>
          </div>

          <div class="form-footer">
            <el-button
              type="primary"
              icon="el-icon-upload2"
              :loading="pushing"
              @click="submitPush(false)"
            >
              推送到实时队列 (/sync/push)
            </el-button>
            <el-button
              type="success"
              icon="el-icon-s-promotion"
              :loading="pushing || consuming"
              @click="submitPush(true)"
            >
              推送并立即消费入库
            </el-button>
          </div>
        </el-form>
      </div>

      <!-- 右侧：推送追踪 + WS 日志 + 高风险实时列表 -->
      <div class="right-column">
        <div class="panel-card">
          <div class="panel-header">
            <h3>本次推送追踪（queued → applied）</h3>
            <span class="panel-tip">验证推送后自动入库与状态切换</span>
          </div>
          <el-table
            :data="pushedRecords"
            size="mini"
            class="dark-table"
            max-height="170"
            empty-text="尚未推送记录，点击左侧按钮发起实时推送"
          >
            <el-table-column prop="pushedAt" label="时间" width="84" />
            <el-table-column prop="record_key" label="幂等键" width="118">
              <template slot-scope="{ row }">{{ shortKey(row.record_key) }}</template>
            </el-table-column>
            <el-table-column prop="road_type" label="道路" width="84" />
            <el-table-column prop="weather" label="天气" width="70" />
            <el-table-column prop="accident_risk" label="风险值" width="82">
              <template slot-scope="{ row }">{{ Number(row.accident_risk).toFixed(4) }}</template>
            </el-table-column>
            <el-table-column prop="status" label="状态" min-width="96">
              <template slot-scope="{ row }">
                <span class="track-pill" :class="row.status">
                  {{ row.status === 'applied' ? '已入库 (applied)' : '待消费 (queued)' }}
                </span>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div class="panel-card">
          <div class="panel-header">
            <h3>WebSocket 实时通道事件流</h3>
            <el-button size="mini" type="text" @click="eventLogs = []">清空日志</el-button>
          </div>
          <div class="event-log-box" v-if="eventLogs.length">
            <div class="event-row" v-for="(evt, idx) in eventLogs" :key="idx">
              <span class="evt-time">{{ evt.time }}</span>
              <span class="evt-type" :class="evt.type">{{ evt.type }}</span>
              <span class="evt-payload">{{ evt.summary }}</span>
            </div>
          </div>
          <div v-else class="empty-log">等待 WebSocket 通道事件（traffic_connected / traffic_incoming / traffic_synced）...</div>
        </div>

        <div class="panel-card">
          <div class="panel-header">
            <h3>高风险路段实时列表（Top 10）</h3>
            <el-button size="mini" icon="el-icon-refresh" :loading="listLoading" @click="refreshState(false)">
              刷新
            </el-button>
          </div>
          <el-table
            :data="riskList"
            size="mini"
            class="dark-table"
            max-height="230"
            v-loading="listLoading"
            empty-text="暂无数据"
          >
            <el-table-column prop="id" label="ID" width="76" />
            <el-table-column prop="road_type" label="道路" width="82" />
            <el-table-column prop="weather" label="天气" width="68" />
            <el-table-column prop="lighting" label="光照" width="74" />
            <el-table-column prop="curvature" label="曲率" width="70">
              <template slot-scope="{ row }">{{ Number(row.curvature).toFixed(3) }}</template>
            </el-table-column>
            <el-table-column prop="accident_risk" label="风险值" width="84">
              <template slot-scope="{ row }">
                <span class="risk-val">{{ Number(row.accident_risk).toFixed(4) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="updated_at" label="更新时间" min-width="145" />
          </el-table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { createTrafficSyncClient } from '../utils/trafficSync'

export default {
  name: 'RealtimePush',
  data() {
    return {
      wsStatus: 'disconnected',
      roadRiskTotal: 0,
      schedulerRunning: false,
      schedulerBusy: false,
      pushing: false,
      consuming: false,
      listLoading: false,
      form: {
        road_type: 'highway',
        num_lanes: 3,
        curvature: 0.96,
        speed_limit: 70,
        lighting: 'night',
        weather: 'rainy',
        road_signs_present: 0,
        public_road: 1,
        time_of_day: 'evening',
        holiday: 1,
        school_season: 1,
        num_reported_accidents: 5,
        accident_risk: 0.9999,
      },
      pushedRecords: [],
      eventLogs: [],
      riskList: [],
      syncClient: null,
    }
  },
  computed: {
    wsStatusLabel() {
      if (this.wsStatus === 'connected') return 'WS /ws/traffic 已连接'
      if (this.wsStatus === 'connecting') return 'WS 连接中...'
      return 'WS 未连接'
    },
  },
  mounted() {
    this.refreshState(false)
    this.syncClient = createTrafficSyncClient({
      http: this.$http,
      onStatusChange: (status) => {
        this.wsStatus = status
      },
      onEvent: (evt) => {
        this.eventLogs.unshift({
          time: evt.time,
          type: evt.type,
          summary: JSON.stringify(evt.payload || {}),
        })
        if (this.eventLogs.length > 30) {
          this.eventLogs = this.eventLogs.slice(0, 30)
        }
      },
      onDataUpdated: (reason) => {
        this.markQueuedAsApplied()
        this.refreshState(true)
        this.$message.success(
          reason === 'traffic_synced'
            ? '收到 WS traffic_synced 广播，列表与总数已自动更新'
            : '检测到定时入库完成，列表与总数已自动更新'
        )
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
    fillHighRiskPreset() {
      // 随机微调曲率后三位，保证演示多次推送时生成新的幂等键 record_key
      const jitter = Number((0.9 + Math.random() * 0.095).toFixed(3))
      this.form = {
        road_type: 'highway',
        num_lanes: 3,
        curvature: jitter,
        speed_limit: 70,
        lighting: 'night',
        weather: 'rainy',
        road_signs_present: 0,
        public_road: 1,
        time_of_day: 'evening',
        holiday: 1,
        school_season: 1,
        num_reported_accidents: 6,
        accident_risk: 0.9999,
      }
    },
    async refreshState() {
      this.listLoading = true
      try {
        const [statsRes, listRes] = await Promise.all([
          this.$http.get('/traffic/stats'),
          this.$http.get('/traffic/risk/list', { params: { page: 1, page_size: 10 } }),
        ])
        if (statsRes && statsRes.code === 200 && statsRes.data) {
          this.roadRiskTotal = Number(statsRes.data.roadRiskTotal || 0)
          const syncInfo = statsRes.data.sync || {}
          this.schedulerRunning = Boolean(
            syncInfo.scheduler_running !== undefined
              ? syncInfo.scheduler_running
              : syncInfo.running
          )
          if (this.syncClient) {
            this.syncClient.seedBaseline(statsRes.data)
            this.syncClient.setSchedulerActive(this.schedulerRunning)
          }
        }
        if (listRes && listRes.code === 200 && listRes.data) {
          this.riskList = listRes.data.list || []
        }
      } catch (err) {
        this.$message.error('拉取交通实时状态失败，请检查 5000 端口后端服务')
      } finally {
        this.listLoading = false
      }
    },
    async submitPush(consumeImmediately) {
      this.pushing = true
      try {
        const record = { ...this.form }
        const res = await this.$http.post('/traffic/sync/push', {
          dataset_code: 'road_risk',
          record,
        })
        if (res && res.code === 200 && res.data) {
          const item = {
            pushedAt: this.formatNow(),
            record_key: res.data.record_key || 'N/A',
            road_type: record.road_type,
            weather: record.weather,
            accident_risk: record.accident_risk,
            status: res.data.status === 'duplicate' ? 'applied' : 'queued',
          }
          this.pushedRecords.unshift(item)
          if (this.pushedRecords.length > 15) {
            this.pushedRecords = this.pushedRecords.slice(0, 15)
          }
          if (this.syncClient) {
            this.syncClient.notifyPushed()
          }
          this.$message.success(
            res.data.status === 'duplicate'
              ? '该记录幂等键已存在，已自动去重'
              : '推送成功，已进入实时增量队列'
          )
          if (consumeImmediately) {
            await this.triggerConsume()
          }
        } else {
          throw new Error((res && res.message) || '推送失败')
        }
      } catch (err) {
        this.$message.error(`推送失败：${(err && err.message) || '网络异常'}`)
      } finally {
        this.pushing = false
      }
    },
    async triggerConsume() {
      this.consuming = true
      try {
        const res = await this.$http.post('/traffic/sync/consume')
        if (res && res.code === 200) {
          this.markQueuedAsApplied()
          await this.refreshState(true)
        } else {
          throw new Error((res && res.message) || '触发消费失败')
        }
      } catch (err) {
        this.$message.error(`消费入库失败：${(err && err.message) || '网络异常'}`)
      } finally {
        this.consuming = false
      }
    },
    async toggleScheduler() {
      this.schedulerBusy = true
      try {
        const endpoint = this.schedulerRunning
          ? '/traffic/scheduler/stop'
          : '/traffic/scheduler/start'
        const payload = this.schedulerRunning ? {} : { interval_sec: 5 }
        const res = await this.$http.post(endpoint, payload)
        if (res && res.code === 200 && res.data) {
          this.schedulerRunning = Boolean(res.data.running)
          if (this.syncClient) {
            this.syncClient.setSchedulerActive(this.schedulerRunning)
          }
          this.$message.success(
            this.schedulerRunning ? '已启动 5 秒定时同步调度器' : '已停止定时同步调度器'
          )
        }
      } catch (err) {
        this.$message.error('切换调度器状态失败')
      } finally {
        this.schedulerBusy = false
      }
    },
    markQueuedAsApplied() {
      this.pushedRecords = this.pushedRecords.map((item) =>
        item.status === 'queued' ? { ...item, status: 'applied' } : item
      )
    },
    shortKey(k) {
      if (!k) return '-'
      return String(k).length > 10 ? `${String(k).slice(0, 10)}...` : k
    },
    formatNow() {
      const d = new Date()
      const pad = (n) => String(n).padStart(2, '0')
      return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
    },
  },
}
</script>

<style lang="less" scoped>
.realtime-push-page {
  padding: 18px 28px 32px;
  color: #e2e8f0;
  min-height: calc(100vh - 76px);
  box-sizing: border-box;
}

.status-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
  .status-left,
  .status-right {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  h2 {
    margin: 0;
    font-size: 20px;
    color: #f8fafc;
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

.total-pill {
  font-size: 13px;
  color: #cbd5e1;
  background: rgba(56, 189, 248, 0.14);
  border: 1px solid rgba(56, 189, 248, 0.35);
  padding: 4px 12px;
  border-radius: 8px;
  strong {
    color: #38bdf8;
  }
}

.scheduler-tag {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 6px;
  &.on {
    background: rgba(16, 185, 129, 0.18);
    color: #6ee7b7;
  }
  &.off {
    background: rgba(100, 116, 139, 0.25);
    color: #cbd5e1;
  }
}

.main-grid {
  display: grid;
  grid-template-columns: 460px minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}

.right-column {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.panel-card {
  background: rgba(15, 23, 42, 0.8);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 12px;
  padding: 16px 18px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  h3 {
    margin: 0;
    font-size: 15px;
    color: #f1f5f9;
  }
  .panel-tip {
    font-size: 12px;
    color: #94a3b8;
  }
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px 14px;
}

/deep/ .push-form .el-form-item__label {
  color: #cbd5e1;
  font-size: 12px;
  line-height: 20px;
  padding-bottom: 4px;
}

.form-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 10px;
}

.track-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  &.queued {
    background: rgba(245, 158, 11, 0.2);
    color: #fcd34d;
  }
  &.applied {
    background: rgba(16, 185, 129, 0.22);
    color: #6ee7b7;
  }
}

.event-log-box {
  max-height: 130px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.event-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  padding: 5px 8px;
  border-radius: 6px;
  background: rgba(30, 41, 59, 0.65);
  .evt-time {
    color: #94a3b8;
    flex-shrink: 0;
  }
  .evt-type {
    padding: 1px 6px;
    border-radius: 4px;
    flex-shrink: 0;
    font-weight: 600;
    &.traffic_connected {
      background: rgba(56, 189, 248, 0.2);
      color: #38bdf8;
    }
    &.traffic_incoming {
      background: rgba(245, 158, 11, 0.2);
      color: #fcd34d;
    }
    &.traffic_synced,
    &.poll_detected {
      background: rgba(16, 185, 129, 0.2);
      color: #6ee7b7;
    }
  }
  .evt-payload {
    color: #cbd5e1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.empty-log {
  font-size: 12px;
  color: #64748b;
  padding: 16px 0;
  text-align: center;
}

.risk-val {
  color: #fda4af;
  font-weight: 600;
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

@media (max-width: 1180px) {
  .main-grid {
    grid-template-columns: 1fr;
  }
}
</style>
