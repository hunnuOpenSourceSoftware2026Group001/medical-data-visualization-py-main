import { io } from 'socket.io-client'

const DEFAULT_WS_URL =
  process.env.VUE_APP_TRAFFIC_WS_URL || 'http://localhost:5000/ws/traffic'

function formatNow() {
  const d = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

/**
 * 封装交通实时同步客户端：
 * 1) 订阅成员2的 /ws/traffic Socket.IO 通道（traffic_connected / traffic_incoming / traffic_synced）；
 * 2) 因为后台 5 秒定时调度器入库时不会主动 emit traffic_synced，在推送后或调度器运行期间自动启用 3 秒短轮询兜底，
 *    检测到 roadRiskTotal 或最新同步批次变化时去重触发 onDataUpdated。
 */
export function createTrafficSyncClient(options = {}) {
  const {
    http,
    wsUrl = DEFAULT_WS_URL,
    onStatusChange,
    onEvent,
    onDataUpdated,
  } = options

  let socket = null
  let status = 'disconnected'
  let pollTimer = null
  let pollUntil = 0
  let schedulerActive = false
  let lastTotal = null
  let lastBatchKey = null
  let lastRefreshAt = 0

  const setStatus = (next) => {
    if (status !== next) {
      status = next
      if (onStatusChange) onStatusChange(next)
    }
  }

  const emitEvent = (type, payload) => {
    if (onEvent) {
      onEvent({ type, payload, time: formatNow() })
    }
  }

  const triggerUpdate = (reason, stats) => {
    const now = Date.now()
    if (now - lastRefreshAt < 1500) {
      return
    }
    lastRefreshAt = now
    if (onDataUpdated) {
      onDataUpdated(reason, stats)
    }
  }

  const extractSignature = (stats) => {
    if (!stats || typeof stats !== 'object') return { total: null, batch: null }
    const total =
      typeof stats.roadRiskTotal === 'number' ? stats.roadRiskTotal : null
    const logs = (stats.sync && stats.sync.recent_logs) || []
    const latest = logs.length > 0 ? logs[0] : null
    const inserted =
      latest && latest.inserted !== undefined
        ? latest.inserted
        : (latest && latest.rows_inserted) || 0
    const updated =
      latest && latest.updated !== undefined
        ? latest.updated
        : (latest && latest.rows_updated) || 0
    const syncTime = latest ? latest.sync_time || latest.finished_at || '' : ''
    const batch = latest
      ? `${latest.batch_id || ''}:${inserted}:${updated}:${syncTime}`
      : null
    return { total, batch }
  }

  const pollOnce = async () => {
    if (!http) return
    try {
      const res = await http.get('/traffic/stats')
      const stats = res && res.data ? res.data : null
      if (!stats) return
      const sig = extractSignature(stats)
      if (lastTotal === null && lastBatchKey === null) {
        lastTotal = sig.total
        lastBatchKey = sig.batch
        return
      }
      const totalChanged = sig.total !== null && sig.total !== lastTotal
      const batchChanged = sig.batch !== null && sig.batch !== lastBatchKey
      if (totalChanged || batchChanged) {
        lastTotal = sig.total
        lastBatchKey = sig.batch
        emitEvent('poll_detected', {
          roadRiskTotal: sig.total,
          reason: totalChanged ? 'total_changed' : 'batch_changed',
        })
        triggerUpdate('poll_detected', stats)
      }
    } catch (err) {
      // 轮询兜底静默忽略偶发网络抖动
    }
  }

  const ensurePolling = () => {
    if (pollTimer) return
    pollTimer = setInterval(() => {
      if (!schedulerActive && Date.now() > pollUntil) {
        clearInterval(pollTimer)
        pollTimer = null
        return
      }
      pollOnce()
    }, 3000)
  }

  const seedBaseline = (stats) => {
    const sig = extractSignature(stats)
    if (sig.total !== null) lastTotal = sig.total
    if (sig.batch !== null) lastBatchKey = sig.batch
  }

  const connect = () => {
    if (socket) return
    setStatus('connecting')

    // 连接时主动种一次基线并同步调度器状态，避免 TableData 等未主动调 /traffic/stats 的页面漏掉前 3 秒定时入库
    if (http && lastTotal === null && lastBatchKey === null) {
      http
        .get('/traffic/stats')
        .then((res) => {
          const stats = res && res.data ? res.data : null
          if (!stats) return
          seedBaseline(stats)
          const syncInfo = stats.sync || {}
          const isRunning = Boolean(
            syncInfo.scheduler_running !== undefined
              ? syncInfo.scheduler_running
              : syncInfo.running
          )
          setSchedulerActive(isRunning)
        })
        .catch(() => {})
    }

    socket = io(wsUrl, {
      transports: ['websocket', 'polling'],
      reconnection: true,
      reconnectionAttempts: Infinity,
      reconnectionDelay: 1500,
      reconnectionDelayMax: 5000,
    })

    socket.on('connect', () => {
      setStatus('connected')
    })

    socket.on('disconnect', () => {
      setStatus('disconnected')
    })

    socket.on('connect_error', () => {
      setStatus('disconnected')
    })

    socket.on('traffic_connected', (payload) => {
      setStatus('connected')
      emitEvent('traffic_connected', payload || { status: 'ok' })
    })

    socket.on('traffic_incoming', (payload) => {
      emitEvent('traffic_incoming', payload || {})
      pollUntil = Math.max(pollUntil, Date.now() + 18000)
      ensurePolling()
    })

    socket.on('traffic_synced', (payload) => {
      emitEvent('traffic_synced', payload || {})
      triggerUpdate('traffic_synced', null)
      // 同步后更新轮询基线，避免下一次轮询重复刷新
      if (http) {
        http
          .get('/traffic/stats')
          .then((res) => {
            if (res && res.data) seedBaseline(res.data)
          })
          .catch(() => {})
      }
    })
  }

  const disconnect = () => {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
    schedulerActive = false
    if (socket) {
      socket.removeAllListeners()
      socket.disconnect()
      socket = null
    }
    setStatus('disconnected')
  }

  const notifyPushed = () => {
    pollUntil = Math.max(pollUntil, Date.now() + 18000)
    ensurePolling()
  }

  const setSchedulerActive = (active) => {
    schedulerActive = Boolean(active)
    if (schedulerActive) {
      ensurePolling()
    }
  }

  return {
    connect,
    disconnect,
    notifyPushed,
    setSchedulerActive,
    seedBaseline,
    getStatus: () => status,
  }
}
