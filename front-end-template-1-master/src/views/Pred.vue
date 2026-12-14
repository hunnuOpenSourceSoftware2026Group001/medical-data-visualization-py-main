<template>
  <div class="traffic-pred-page">
    <div class="page-header">
      <div>
        <h2>道路事故风险在线预测</h2>
        <p class="subtitle">
          按后端 schema 动态生成回归 / 分类预测表单，支持相似风险记录查询与模型质量提示（仅供参考，以实际交通管理为准）
        </p>
      </div>
      <div class="header-badges">
        <span class="api-badge">GET /api/traffic/predict/schema</span>
        <span class="api-badge">POST /api/traffic/predict</span>
      </div>
    </div>

    <!-- Schema 加载失败 / 未合并提示 -->
    <div v-if="schemaError" class="schema-error-banner">
      <div>
        <div class="banner-title">预测接口暂未就绪</div>
        <p>{{ schemaError }}</p>
      </div>
      <el-button size="small" type="warning" plain :loading="schemaLoading" @click="loadSchema">
        重新检测接口
      </el-button>
    </div>

    <div class="pred-grid" v-loading="schemaLoading">
      <!-- 左侧：任务切换、模型切换与动态特征表单 -->
      <div class="panel-card">
        <div class="panel-header">
          <h3>输入特征</h3>
          <div class="header-actions">
            <span class="ready-pill" :class="currentReady ? 'ok' : 'off'">
              {{ currentStatusText }}
            </span>
            <el-button size="mini" plain :disabled="!currentSchema" @click="fillExample">
              填入示例
            </el-button>
          </div>
        </div>

        <div class="task-controls">
          <div class="control-group">
            <label>预测任务</label>
            <el-radio-group v-model="task" size="small" @change="handleTaskChange">
              <el-radio-button label="regression">道路风险回归</el-radio-button>
              <el-radio-button label="classification">事故二分类（实验）</el-radio-button>
            </el-radio-group>
          </div>

          <div class="control-group" v-if="availableModels.length">
            <label>预测模型</label>
            <el-select v-model="model" size="small" style="width: 210px">
              <el-option
                v-for="m in availableModels"
                :key="m"
                :value="m"
                :label="formatModelLabel(m)"
              />
            </el-select>
          </div>
        </div>

        <div v-if="schemaQualityWarning" class="warning-box">
          <strong>模型质量提示：</strong>{{ schemaQualityWarning }}
        </div>

        <el-form
          v-if="currentSchema"
          :model="formValues"
          label-position="top"
          size="small"
          class="pred-form"
        >
          <div class="form-grid">
            <el-form-item
              v-for="field in activeFields"
              :key="`${task}-${field.name}`"
              :label="field.label"
            >
              <el-select
                v-if="field.isCategorical"
                v-model="formValues[field.name]"
                style="width: 100%"
              >
                <el-option
                  v-for="opt in field.options"
                  :key="opt.value"
                  :value="opt.value"
                  :label="opt.label"
                />
              </el-select>

              <div v-else class="numeric-field">
                <el-input-number
                  v-model="formValues[field.name]"
                  :min="field.min"
                  :max="field.max"
                  :step="field.step"
                  :precision="field.precision"
                  controls-position="right"
                  style="width: 100%"
                />
                <span class="field-hint">支持范围：{{ field.min }} ~ {{ field.max }}</span>
              </div>
            </el-form-item>
          </div>

          <div class="form-options">
            <el-checkbox v-model="includeSimilar">
              查询 5 条相似历史风险记录（include_similar）
            </el-checkbox>
          </div>

          <div class="submit-row">
            <el-button
              type="primary"
              icon="el-icon-cpu"
              :loading="submitting"
              :disabled="!currentReady"
              @click="submitPredict"
            >
              {{ submitting ? '正在预测并查询相似记录…' : '开始预测' }}
            </el-button>
          </div>
          <p class="form-footnote">
            示例值仅用于接口演示，不代表安全驾驶建议；限速沿用原数据集标度。
          </p>
        </el-form>

        <div v-else-if="!schemaLoading" class="empty-schema">
          暂未获取到字段 schema，待成员 4 预测蓝图合入后端后点击右上角“重新检测接口”。
        </div>
      </div>

      <!-- 右侧：预测结果、质量提示与相似历史记录 -->
      <div class="panel-card result-panel">
        <div class="panel-header">
          <h3>预测结果与相似风险记录</h3>
          <span v-if="predictionResult && predictionResult.model_name" class="model-tag">
            {{ predictionResult.model_name }}
          </span>
        </div>

        <div v-if="submitError" class="error-box">
          <div class="banner-title">预测请求未成功</div>
          <p>{{ submitError }}</p>
        </div>

        <div v-if="resultWarningText" class="warning-box">
          <strong>结果风险与限制提示：</strong>{{ resultWarningText }}
        </div>

        <div v-if="predictionResult" class="result-content">
          <!-- 回归结果 -->
          <div v-if="task === 'regression'" class="score-box">
            <div class="score-label">预测道路事故风险值（0 ~ 1）</div>
            <div class="score-value" :class="riskClass(predictionResult.risk)">
              {{ formatFixed(predictionResult.risk, 4) }}
            </div>
            <div class="score-meta">
              <span class="risk-pill" :class="riskClass(predictionResult.risk)">
                {{ riskLevelText(predictionResult.risk) }}
              </span>
              <span>当前回归模型不伪造置信区间（confidence = null）</span>
            </div>
          </div>

          <!-- 分类结果 -->
          <div v-else class="score-box">
            <div class="score-label">实验分类结果</div>
            <div
              class="score-value"
              :class="predictionResult.accident ? 'high' : 'low'"
            >
              {{ predictionResult.accident ? '事故倾向 (1)' : '无事故倾向 (0)' }}
            </div>
            <div class="score-meta">
              <span v-if="predictionResult.accident_probability !== undefined && predictionResult.accident_probability !== null">
                事故模型概率：<strong>{{ (Number(predictionResult.accident_probability) * 100).toFixed(1) }}%</strong>
              </span>
              <span v-if="predictionResult.threshold !== undefined && predictionResult.threshold !== null">
                判断阈值：<strong>{{ formatFixed(predictionResult.threshold, 2) }}</strong>
              </span>
              <span v-if="predictionResult.confidence !== undefined && predictionResult.confidence !== null">
                置信度：<strong>{{ (Number(predictionResult.confidence) * 100).toFixed(1) }}%</strong>
              </span>
            </div>
            <p v-if="predictionResult.confidence_note" class="confidence-note">
              {{ predictionResult.confidence_note }}
            </p>
          </div>

          <!-- 相似记录 -->
          <div v-if="predictionResult.similar_warning" class="similar-warn">
            {{ predictionResult.similar_warning }}
          </div>

          <div
            v-if="Array.isArray(predictionResult.similar_records)"
            class="similar-section"
          >
            <h4>相似历史记录（最多 5 条）</h4>
            <el-table
              :data="predictionResult.similar_records"
              size="mini"
              class="dark-table"
              empty-text="暂无可用相似记录"
            >
              <el-table-column prop="id" label="记录编号" width="100" />
              <el-table-column
                :label="task === 'regression' ? '实际风险值' : '真实事故标签'"
                min-width="120"
              >
                <template slot-scope="{ row }">
                  <span v-if="row.accident_risk !== undefined && row.accident_risk !== null">
                    {{ formatFixed(row.accident_risk, 4) }}
                  </span>
                  <span v-else-if="row.accident !== undefined && row.accident !== null">
                    {{ Number(row.accident) === 1 ? '发生事故 (1)' : '未发生事故 (0)' }}
                  </span>
                  <span v-else>-</span>
                </template>
              </el-table-column>
              <el-table-column label="特征距离" width="110">
                <template slot-scope="{ row }">
                  {{ formatFixed(row.distance, 3) }}
                </template>
              </el-table-column>
            </el-table>
          </div>
        </div>

        <div v-else-if="!submitError" class="empty-result">
          选择预测任务并确认左侧特征后，点击“开始预测”即可调用成员 4 的神经网络 / 机器学习模型并查看相似历史记录。
        </div>
      </div>
    </div>
  </div>
</template>

<script>
const FIELD_LABELS = {
  num_lanes: '车道数',
  curvature: '道路曲率',
  speed_limit: '限速',
  road_signs_present: '有道路标志 (0/1)',
  public_road: '公共道路 (0/1)',
  holiday: '节假日 (0/1)',
  school_season: '开学季 (0/1)',
  num_reported_accidents: '已报告事故数',
  road_type: '道路类型',
  lighting: '光照条件',
  weather: '天气条件',
  time_of_day: '时段',
  traffic_density: '交通密度 (0~2)',
  number_of_vehicles: '车辆数',
  driver_alcohol: '驾驶员饮酒 (0/1)',
  driver_age: '驾驶员年龄',
  driver_experience: '驾驶经验',
  road_condition: '道路状况',
  vehicle_type: '车辆类型',
  road_light_condition: '道路照明',
}

const VALUE_LABELS = {
  highway: '高速公路 (highway)',
  rural: '乡村道路 (rural)',
  urban: '城市道路 (urban)',
  daylight: '日光 (daylight)',
  dim: '昏暗 (dim)',
  night: '夜间 (night)',
  clear: '晴天 (clear)',
  foggy: '雾天 (foggy)',
  rainy: '雨天 (rainy)',
  snowy: '雪天 (snowy)',
  stormy: '暴风雨 (stormy)',
  afternoon: '下午 (afternoon)',
  evening: '傍晚 (evening)',
  morning: '上午 (morning)',
  'city road': '城市道路 (city road)',
  'mountain road': '山区道路 (mountain road)',
  'rural road': '乡村道路 (rural road)',
  dry: '干燥 (dry)',
  icy: '结冰 (icy)',
  'under construction': '施工中 (under construction)',
  wet: '湿滑 (wet)',
  bus: '客车 (bus)',
  car: '汽车 (car)',
  motorcycle: '摩托车 (motorcycle)',
  truck: '货车 (truck)',
  'artificial light': '人工照明 (artificial light)',
  'no light': '无照明 (no light)',
}

export default {
  name: 'TrafficRiskPred',
  data() {
    return {
      schemaLoading: false,
      schemaError: '',
      schemas: null,
      task: 'regression',
      model: 'selected',
      formValues: {},
      includeSimilar: true,
      submitting: false,
      submitError: '',
      predictionResult: null,
    }
  },
  computed: {
    currentSchema() {
      if (!this.schemas) return null
      return this.schemas[this.task] || null
    },
    currentReady() {
      if (!this.currentSchema) return false
      if (this.currentSchema.model_status) {
        return Boolean(this.currentSchema.model_status[this.model])
      }
      return Boolean(this.currentSchema.ready)
    },
    currentStatusText() {
      if (!this.currentSchema) return '未加载 Schema'
      return this.currentReady ? '模型已加载' : '模型未训练/未就绪'
    },
    availableModels() {
      if (!this.currentSchema || !Array.isArray(this.currentSchema.available_models)) {
        return ['selected']
      }
      return this.currentSchema.available_models.length
        ? this.currentSchema.available_models
        : ['selected']
    },
    schemaQualityWarning() {
      const q = this.currentSchema && this.currentSchema.quality
      if (!q) return ''
      if (q.warning) return q.warning
      if (q.accepted === false) return '当前分类模型评估未达标，仅用于流程演示。'
      return ''
    },
    resultWarningText() {
      const q = this.predictionResult && this.predictionResult.quality
      if (!q) return ''
      if (q.warning) return q.warning
      if (q.accepted === false) return '该模型评估未达标，输出结果仅作教学流程演示，请勿直接用于安全决策。'
      return ''
    },
    activeFields() {
      const s = this.currentSchema
      if (!s) return []
      const numeric = Array.isArray(s.numeric) ? s.numeric : []
      const categorical = Array.isArray(s.categorical) ? s.categorical : []
      const integerSet = new Set(Array.isArray(s.integer) ? s.integer : [])
      const bounds = s.bounds || {}
      const categories = s.categories || {}

      return [...numeric, ...categorical].map((name) => {
        const isCat = Array.isArray(categories[name])
        if (isCat) {
          return {
            name,
            label: FIELD_LABELS[name] || name,
            isCategorical: true,
            options: categories[name].map((v) => ({
              value: v,
              label: VALUE_LABELS[v] || v,
            })),
          }
        }
        const range = Array.isArray(bounds[name]) ? bounds[name] : [0, 100]
        const isInt = integerSet.has(name)
        return {
          name,
          label: FIELD_LABELS[name] || name,
          isCategorical: false,
          min: Number(range[0]),
          max: Number(range[1]),
          step: isInt ? 1 : 0.01,
          precision: isInt ? 0 : 2,
        }
      })
    },
  },
  mounted() {
    this.loadSchema()
  },
  methods: {
    formatModelLabel(variant) {
      if (variant === 'mlp') return 'MLP 神经网络（实验）'
      return this.task === 'regression' ? 'MLP 神经网络（selected）' : '交叉验证优选模型（selected）'
    },
    async loadSchema() {
      this.schemaLoading = true
      this.schemaError = ''
      try {
        const res = await this.$http.get('/traffic/predict/schema', { timeout: 15000 })
        if (res && res.code === 200 && res.data) {
          this.schemas = res.data
          if (!this.schemas[this.task]) {
            const firstKey = Object.keys(this.schemas)[0]
            if (firstKey) this.task = firstKey
          }
          this.syncTaskDefaults()
        } else {
          throw new Error((res && res.message) || '获取预测字段 schema 失败')
        }
      } catch (err) {
        const status = err && err.response && err.response.status
        if (status === 404) {
          this.schemaError =
            '后端暂未注册 /traffic/predict/schema（HTTP 404）。待成员 4 的 feature/member4-traffic-prediction 分支合并到 main 并重启 5000 端口后端后，点击右侧“重新检测接口”即可自动加载双任务表单。'
        } else {
          this.schemaError =
            `无法加载预测接口字段说明：${(err && err.message) || '请确认 Flask 5000 端口服务运行正常'}`
        }
      } finally {
        this.schemaLoading = false
      }
    },
    handleTaskChange() {
      this.syncTaskDefaults()
    },
    syncTaskDefaults() {
      this.submitError = ''
      this.predictionResult = null
      if (!this.availableModels.includes(this.model)) {
        this.model = this.availableModels[0] || 'selected'
      }
      this.fillExample()
    },
    fillExample() {
      const s = this.currentSchema
      if (!s) return
      const example = s.example || {}
      const next = {}
      const numeric = Array.isArray(s.numeric) ? s.numeric : []
      const categorical = Array.isArray(s.categorical) ? s.categorical : []
      numeric.forEach((k) => {
        next[k] = example[k] !== undefined ? Number(example[k]) : 0
      })
      categorical.forEach((k) => {
        if (example[k] !== undefined) {
          next[k] = String(example[k])
        } else if (s.categories && Array.isArray(s.categories[k]) && s.categories[k].length) {
          next[k] = String(s.categories[k][0])
        } else {
          next[k] = ''
        }
      })
      this.formValues = next
      this.submitError = ''
      this.predictionResult = null
    },
    async submitPredict() {
      const s = this.currentSchema
      if (!s) return
      this.submitting = true
      this.submitError = ''
      this.predictionResult = null

      const features = {}
      const numeric = Array.isArray(s.numeric) ? s.numeric : []
      const categorical = Array.isArray(s.categorical) ? s.categorical : []
      for (let i = 0; i < numeric.length; i += 1) {
        const key = numeric[i]
        const raw = this.formValues[key]
        const val = Number(raw)
        if (raw === undefined || raw === null || raw === '' || Number.isNaN(val)) {
          this.submitError = `请填写有效的数值特征：${FIELD_LABELS[key] || key}`
          this.submitting = false
          return
        }
        features[key] = val
      }
      for (let i = 0; i < categorical.length; i += 1) {
        const key = categorical[i]
        const val = this.formValues[key]
        if (!val) {
          this.submitError = `请选择类别特征：${FIELD_LABELS[key] || key}`
          this.submitting = false
          return
        }
        features[key] = String(val)
      }

      try {
        const res = await this.$http.post(
          '/traffic/predict',
          {
            task: this.task,
            model: this.model,
            features,
            include_similar: this.includeSimilar,
          },
          { timeout: 15000 }
        )
        if (res && res.code === 200 && res.data) {
          this.predictionResult = res.data
        } else {
          this.submitError = (res && res.message) || '预测请求失败，请检查输入参数。'
        }
      } catch (err) {
        const resp = err && err.response
        const serverMsg = resp && resp.data && resp.data.message
        if (err && err.code === 'ECONNABORTED') {
          this.submitError = '预测请求超过 15 秒超时，请稍后重试。'
        } else if (resp && resp.status === 404) {
          this.submitError = '预测接口 /traffic/predict 尚未在后端注册（HTTP 404），待成员 4 分支合入后生效。'
        } else if (resp && resp.status === 503) {
          this.submitError = serverMsg || '模型尚未训练或未加载（HTTP 503），请先训练模型并重启后端。'
        } else if (resp && resp.status === 400) {
          this.submitError = serverMsg || '输入特征不符合 schema 约束（HTTP 400），请检查取值范围。'
        } else {
          this.submitError = serverMsg || '预测服务暂不可用，请确认 5000 端口后端运行正常。'
        }
      } finally {
        this.submitting = false
      }
    },
    formatFixed(val, digits) {
      if (val === undefined || val === null || val === '') return '-'
      const n = Number(val)
      return Number.isNaN(n) ? '-' : n.toFixed(digits)
    },
    riskClass(val) {
      const n = Number(val)
      if (Number.isNaN(n)) return 'mid'
      if (n >= 0.7) return 'high'
      if (n >= 0.3) return 'mid'
      return 'low'
    },
    riskLevelText(val) {
      const n = Number(val)
      if (Number.isNaN(n)) return '未知'
      if (n >= 0.7) return '高风险 (≥0.7)'
      if (n >= 0.3) return '中风险 (0.3~0.7)'
      return '低风险 (<0.3)'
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
  .header-badges {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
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

.schema-error-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 14px 18px;
  margin-bottom: 16px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.14);
  border: 1px solid rgba(245, 158, 11, 0.45);
  color: #fde68a;
  .banner-title {
    font-weight: 700;
    margin-bottom: 4px;
  }
  p {
    margin: 0;
    font-size: 13px;
    line-height: 1.6;
  }
}

.pred-grid {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 18px;
  align-items: start;
}

.panel-card {
  background: rgba(15, 23, 42, 0.82);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 12px;
  padding: 18px 20px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
  h3 {
    margin: 0;
    font-size: 16px;
    color: #f1f5f9;
  }
  .header-actions {
    display: flex;
    align-items: center;
    gap: 10px;
  }
}

.ready-pill {
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 999px;
  &.ok {
    background: rgba(16, 185, 129, 0.2);
    color: #6ee7b7;
  }
  &.off {
    background: rgba(245, 158, 11, 0.2);
    color: #fcd34d;
  }
}

.model-tag {
  font-size: 12px;
  color: #7dd3fc;
  background: rgba(56, 189, 248, 0.14);
  padding: 2px 10px;
  border-radius: 6px;
}

.task-controls {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 12px;
  margin-bottom: 14px;
  padding-bottom: 12px;
  border-bottom: 1px solid rgba(51, 65, 85, 0.7);
  .control-group {
    display: flex;
    flex-direction: column;
    gap: 6px;
    label {
      font-size: 12px;
      color: #94a3b8;
    }
  }
}

.warning-box {
  padding: 10px 14px;
  margin-bottom: 14px;
  border-radius: 8px;
  border-left: 4px solid #f59e0b;
  background: rgba(245, 158, 11, 0.14);
  color: #fde68a;
  font-size: 13px;
  line-height: 1.6;
}

.error-box {
  padding: 12px 14px;
  margin-bottom: 14px;
  border-radius: 8px;
  background: rgba(244, 63, 94, 0.16);
  border: 1px solid rgba(244, 63, 94, 0.45);
  color: #fda4af;
  .banner-title {
    font-weight: 700;
    margin-bottom: 4px;
  }
  p {
    margin: 0;
    font-size: 13px;
  }
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 16px;
}

.numeric-field {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.field-hint {
  font-size: 11px;
  color: #64748b;
}

/deep/ .pred-form .el-form-item__label {
  color: #cbd5e1;
  font-size: 12px;
  line-height: 20px;
  padding-bottom: 4px;
}

.form-options {
  margin: 10px 0 14px;
  /deep/ .el-checkbox__label {
    color: #cbd5e1;
    font-size: 13px;
  }
}

.submit-row {
  margin-bottom: 8px;
}

.form-footnote {
  margin: 0;
  font-size: 12px;
  color: #64748b;
}

.score-box {
  padding: 20px;
  border-radius: 10px;
  background: rgba(30, 41, 59, 0.78);
  text-align: center;
  margin-bottom: 16px;
  .score-label {
    font-size: 13px;
    color: #94a3b8;
  }
  .score-value {
    font-size: 36px;
    font-weight: 700;
    margin: 8px 0;
    color: #38bdf8;
    &.high {
      color: #fda4af;
    }
    &.mid {
      color: #fcd34d;
    }
    &.low {
      color: #6ee7b7;
    }
  }
  .score-meta {
    display: flex;
    justify-content: center;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 13px;
    color: #cbd5e1;
  }
  .confidence-note {
    margin: 10px 0 0;
    font-size: 12px;
    color: #94a3b8;
    line-height: 1.5;
  }
}

.risk-pill {
  display: inline-block;
  padding: 2px 10px;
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

.similar-warn {
  padding: 8px 12px;
  margin-bottom: 12px;
  border-radius: 6px;
  background: rgba(245, 158, 11, 0.14);
  color: #fde68a;
  font-size: 12px;
}

.similar-section {
  h4 {
    margin: 0 0 10px;
    font-size: 14px;
    color: #e2e8f0;
  }
}

.empty-result,
.empty-schema {
  padding: 40px 16px;
  text-align: center;
  color: #94a3b8;
  font-size: 13px;
  line-height: 1.7;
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

@media (max-width: 1080px) {
  .pred-grid {
    grid-template-columns: 1fr;
  }
}
</style>
