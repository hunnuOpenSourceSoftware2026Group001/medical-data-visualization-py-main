<template>
  <div class="traffic-pred-page">
    <div class="page-header">
      <div>
        <h2>道路事故风险在线预测</h2>
        <p class="subtitle">
          基于 traffic_road_risk 12 维道路与环境特征，对接成员 4 神经网络预测接口（POST /api/traffic/predict）
        </p>
      </div>
      <span class="api-badge">接口：/api/traffic/predict</span>
    </div>

    <div class="pred-grid">
      <!-- 左侧：12 特征输入表单 -->
      <div class="panel-card">
        <div class="panel-header">
          <h3>道路与环境特征输入</h3>
          <el-button size="mini" plain @click="resetForm">恢复默认</el-button>
        </div>

        <el-form :model="form" label-position="top" size="small" class="pred-form">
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
                :step="0.05"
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

            <el-form-item label="历史报告事故数 (num_reported_accidents)">
              <el-input-number
                v-model="form.num_reported_accidents"
                :min="0"
                :max="10"
                style="width: 100%"
              />
            </el-form-item>

            <el-form-item label="交通标志 (road_signs_present)">
              <el-switch v-model="form.road_signs_present" :active-value="1" :inactive-value="0" />
            </el-form-item>

            <el-form-item label="公共道路 (public_road)">
              <el-switch v-model="form.public_road" :active-value="1" :inactive-value="0" />
            </el-form-item>

            <el-form-item label="节假日 (holiday)">
              <el-switch v-model="form.holiday" :active-value="1" :inactive-value="0" />
            </el-form-item>

            <el-form-item label="开学季 (school_season)">
              <el-switch v-model="form.school_season" :active-value="1" :inactive-value="0" />
            </el-form-item>
          </div>

          <div class="submit-row">
            <el-button
              type="primary"
              icon="el-icon-cpu"
              :loading="submitting"
              @click="submitPredict"
            >
              提交神经网络风险预测
            </el-button>
          </div>
        </el-form>
      </div>

      <!-- 右侧：预测结果与联调状态 -->
      <div class="panel-card result-panel">
        <div class="panel-header">
          <h3>预测结果与相似风险记录</h3>
        </div>

        <div v-if="pendingNotice" class="pending-banner">
          <div class="banner-title">模型接口待联调接入</div>
          <p>{{ pendingNotice }}</p>
        </div>

        <div v-if="predictionResult" class="result-content">
          <div class="score-box">
            <div class="score-label">预测事故风险值</div>
            <div class="score-value">
              {{ formatScore(predictionResult.accident_risk || predictionResult.risk) }}
            </div>
            <div class="score-meta" v-if="predictionResult.risk_level || predictionResult.confidence">
              <span v-if="predictionResult.risk_level">
                风险等级：{{ predictionResult.risk_level }}
              </span>
              <span v-if="predictionResult.confidence !== undefined">
                置信度：{{ (Number(predictionResult.confidence) * 100).toFixed(1) }}%
              </span>
            </div>
          </div>

          <div
            v-if="Array.isArray(predictionResult.similar_records) && predictionResult.similar_records.length"
            class="similar-section"
          >
            <h4>相似历史风险记录</h4>
            <el-table :data="predictionResult.similar_records" size="mini" class="dark-table">
              <el-table-column prop="road_type" label="道路" />
              <el-table-column prop="weather" label="天气" />
              <el-table-column prop="lighting" label="光照" />
              <el-table-column prop="accident_risk" label="风险值" />
            </el-table>
          </div>
        </div>

        <div v-else-if="!pendingNotice" class="empty-result">
          填写左侧 12 项道路与环境特征后，点击“提交神经网络风险预测”即可调用成员 4 的在线预测模型。
        </div>
      </div>
    </div>
  </div>
</template>

<script>
const DEFAULT_FORM = {
  road_type: 'highway',
  num_lanes: 3,
  curvature: 0.72,
  speed_limit: 60,
  lighting: 'night',
  weather: 'rainy',
  road_signs_present: 1,
  public_road: 1,
  time_of_day: 'evening',
  holiday: 0,
  school_season: 1,
  num_reported_accidents: 2,
}

export default {
  name: 'TrafficRiskPred',
  data() {
    return {
      form: { ...DEFAULT_FORM },
      submitting: false,
      pendingNotice: '',
      predictionResult: null,
    }
  },
  methods: {
    resetForm() {
      this.form = { ...DEFAULT_FORM }
      this.pendingNotice = ''
      this.predictionResult = null
    },
    async submitPredict() {
      this.submitting = true
      this.pendingNotice = ''
      this.predictionResult = null
      try {
        const res = await this.$http.post('/traffic/predict', { ...this.form })
        if (res && res.code === 200 && res.data) {
          this.predictionResult = res.data
        } else {
          this.pendingNotice =
            (res && res.message) ||
            '预测接口 /traffic/predict 暂未返回有效结果，待成员 4 模型联调接入。'
        }
      } catch (err) {
        const status = err && err.response && err.response.status
        if (status === 404) {
          this.pendingNotice =
            '神经网络预测接口 /traffic/predict 尚未在后端注册（HTTP 404），待成员 4 完成模型接口后即可自动联调生效。'
        } else {
          this.pendingNotice =
            '预测接口 /traffic/predict 暂不可用，请确认成员 4 已上线模型服务及 Flask 5000 端口运行正常。'
        }
      } finally {
        this.submitting = false
      }
    },
    formatScore(val) {
      const n = Number(val)
      return Number.isNaN(n) ? '-' : n.toFixed(4)
    },
  },
}
</script>

<style lang="less" scoped>
.traffic-pred-page {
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
  h2 {
    margin: 0 0 4px;
    font-size: 20px;
    color: #f8fafc;
  }
  .subtitle {
    margin: 0;
    font-size: 13px;
    color: #94a3b8;
  }
  .api-badge {
    font-size: 12px;
    color: #38bdf8;
    background: rgba(56, 189, 248, 0.14);
    border: 1px solid rgba(56, 189, 248, 0.35);
    padding: 4px 12px;
    border-radius: 999px;
  }
}

.pred-grid {
  display: grid;
  grid-template-columns: 1.15fr 1fr;
  gap: 18px;
  align-items: start;
}

.panel-card {
  background: rgba(15, 23, 42, 0.8);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 12px;
  padding: 18px 20px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  h3 {
    margin: 0;
    font-size: 16px;
    color: #f1f5f9;
  }
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px 16px;
}

/deep/ .pred-form .el-form-item__label {
  color: #cbd5e1;
  font-size: 12px;
  line-height: 20px;
  padding-bottom: 4px;
}

.submit-row {
  margin-top: 10px;
}

.pending-banner {
  padding: 14px 16px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.14);
  border: 1px solid rgba(245, 158, 11, 0.4);
  color: #fde68a;
  .banner-title {
    font-weight: 700;
    margin-bottom: 6px;
  }
  p {
    margin: 0;
    font-size: 13px;
    line-height: 1.6;
  }
}

.score-box {
  padding: 20px;
  border-radius: 10px;
  background: rgba(30, 41, 59, 0.75);
  text-align: center;
  margin-bottom: 16px;
  .score-label {
    font-size: 13px;
    color: #94a3b8;
  }
  .score-value {
    font-size: 36px;
    font-weight: 700;
    color: #38bdf8;
    margin: 8px 0;
  }
  .score-meta {
    display: flex;
    justify-content: center;
    gap: 16px;
    font-size: 13px;
    color: #cbd5e1;
  }
}

.empty-result {
  padding: 40px 16px;
  text-align: center;
  color: #94a3b8;
  font-size: 13px;
  line-height: 1.7;
}

@media (max-width: 1080px) {
  .pred-grid {
    grid-template-columns: 1fr;
  }
}
</style>
