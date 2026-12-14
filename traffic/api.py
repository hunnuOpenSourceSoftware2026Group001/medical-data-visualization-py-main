"""交通数据 API 蓝图 + WebSocket 实时推送。

课程要求对应：
  (2) 数据库实时更新：/sync/push 入队 + /sync/consume 消费 + WS 事件广播
  (3) 新增子界面：/stats、/risk/list、/sample/list 为地图/预测页面供数
  (4) 松耦合：独立 Blueprint，通过 socketio 事件解耦推送
"""
import json
import logging

from flask import Blueprint, request, jsonify
from flask_socketio import SocketIO

from traffic.sync_service import sync_service

logger = logging.getLogger(__name__)

traffic_bp = Blueprint('traffic', __name__, url_prefix='/traffic')
traffic_socketio = SocketIO(cors_allowed_origins='*', async_mode='threading')


def _ok(data=None, **kw):
    return jsonify({'message': 'success', 'code': 200, 'data': data or {}, **kw})


def _fail(msg, code=400):
    return jsonify({'message': msg, 'code': code, 'data': {}}), code


@traffic_bp.route('/stats', methods=['GET'])
def stats():
    """交通数据总览：为新增子界面提供 KPI。"""
    conn = __import__('utils.db_config', fromlist=['get_db_connection']).get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT COUNT(*), ROUND(AVG(accident_risk),4), MIN(accident_risk), MAX(accident_risk) FROM traffic_road_risk')
            r = cur.fetchone()
            cur.execute('SELECT COUNT(*), SUM(accident), ROUND(AVG(accident),4) FROM traffic_accident_sample')
            s = cur.fetchone()
            cur.execute("SELECT weather, ROUND(AVG(accident_risk),4) c FROM traffic_road_risk GROUP BY weather ORDER BY c DESC")
            by_weather = [{'name': x[0], 'value': float(x[1])} for x in cur.fetchall()]
            cur.execute("SELECT road_type, ROUND(AVG(accident_risk),4) c FROM traffic_road_risk GROUP BY road_type ORDER BY c DESC")
            by_road = [{'name': x[0], 'value': float(x[1])} for x in cur.fetchall()]
            # 按光照分组的平均风险（供道路风险分析页对比图，字段格式同 byWeather）
            cur.execute("SELECT lighting, ROUND(AVG(accident_risk),4) c FROM traffic_road_risk GROUP BY lighting ORDER BY c DESC")
            by_lighting = [{'name': x[0], 'value': float(x[1])} for x in cur.fetchall()]
            # 风险三档数量：低<0.3 / 中 0.3~0.7 / 高>=0.7（分档阈值与前端约定一致）
            cur.execute("""
                SELECT CASE WHEN accident_risk < 0.3 THEN '低'
                            WHEN accident_risk < 0.7 THEN '中'
                            ELSE '高' END AS lvl,
                       COUNT(*) AS cnt
                FROM traffic_road_risk
                GROUP BY lvl
                ORDER BY FIELD(lvl, '低', '中', '高')
            """)
            risk_levels = [{'name': x[0], 'value': int(x[1])} for x in cur.fetchall()]
        return _ok({
            'roadRiskTotal': r[0], 'avgRisk': float(r[1]) if r[1] is not None else 0,
            'minRisk': float(r[2]) if r[2] is not None else 0, 'maxRisk': float(r[3]) if r[3] is not None else 0,
            'sampleTotal': s[0], 'accidentCount': int(s[1] or 0), 'accidentRate': float(s[2]) if s[2] is not None else 0,
            'byWeather': by_weather, 'byRoadType': by_road,
            'byLighting': by_lighting, 'riskLevels': risk_levels,
            'sync': sync_service.status(),
        })
    finally:
        conn.close()


@traffic_bp.route('/risk/list', methods=['GET'])
def risk_list():
    """道路风险分页查询（新增子界面表格/地图用）。"""
    page = max(1, int(request.args.get('page', 1)))
    size = min(200, max(1, int(request.args.get('page_size', 20))))
    weather = request.args.get('weather')
    road_type = request.args.get('road_type')
    min_risk = request.args.get('min_risk')
    where, params = [], []
    if weather:
        where.append('weather=%s'); params.append(weather)
    if road_type:
        where.append('road_type=%s'); params.append(road_type)
    if min_risk:
        where.append('accident_risk>=%s'); params.append(float(min_risk))
    wsql = (' WHERE ' + ' AND '.join(where)) if where else ''
    conn = __import__('utils.db_config', fromlist=['get_db_connection']).get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f'SELECT COUNT(*) FROM traffic_road_risk{wsql}', params)
            total = cur.fetchone()[0]
            cur.execute(f"""
                SELECT id, road_type, num_lanes, curvature, speed_limit, lighting, weather,
                       time_of_day, num_reported_accidents, accident_risk, updated_at
                FROM traffic_road_risk{wsql} ORDER BY accident_risk DESC, id LIMIT %s OFFSET %s
            """, params + [size, (page - 1) * size])
            cols = [d[0] for d in cur.description]
            rows = []
            for row in cur.fetchall():
                d = dict(zip(cols, row))
                if d.get('updated_at'):
                    d['updated_at'] = d['updated_at'].strftime('%Y-%m-%d %H:%M:%S')
                d['accident_risk'] = float(d['accident_risk'])
                d['curvature'] = float(d['curvature'])
                rows.append(d)
        return _ok({'total': total, 'page': page, 'page_size': size, 'list': rows})
    finally:
        conn.close()


@traffic_bp.route('/sample/list', methods=['GET'])
def sample_list():
    conn = __import__('utils.db_config', fromlist=['get_db_connection']).get_db_connection()
    try:
        page = max(1, int(request.args.get('page', 1)))
        size = min(200, max(1, int(request.args.get('page_size', 20))))
        with conn.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM traffic_accident_sample')
            total = cur.fetchone()[0]
            cur.execute("""
                SELECT id, weather, road_type, time_of_day, traffic_density, speed_limit,
                       number_of_vehicles, driver_alcohol, accident_severity, road_condition,
                       vehicle_type, driver_age, driver_experience, accident, data_quality
                FROM traffic_accident_sample ORDER BY id LIMIT %s OFFSET %s
            """, (size, (page - 1) * size))
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return _ok({'total': total, 'page': page, 'page_size': size, 'list': rows})
    finally:
        conn.close()


@traffic_bp.route('/sync/status', methods=['GET'])
def sync_status():
    return _ok(sync_service.status())


@traffic_bp.route('/sync/full', methods=['POST'])
def sync_full():
    """手动触发全量重导入（幂等）。"""
    data = request.get_json(force=True) or {}
    code = data.get('dataset_code', 'road_risk')
    try:
        result = sync_service.full_import(code, trigger='manual')
        traffic_socketio.emit('traffic_synced', result, namespace='/ws/traffic')
        return _ok(result)
    except Exception as e:
        return _fail(str(e), 500)


@traffic_bp.route('/sync/push', methods=['POST'])
def sync_push():
    """上游实时推送一条新记录入队 -> 调度器消费 -> WS 广播。"""
    data = request.get_json(force=True) or {}
    code = data.get('dataset_code')
    record = data.get('record')
    if not code or not isinstance(record, dict):
        return _fail('需要 dataset_code 和 record')
    try:
        result = sync_service.push_incoming(code, record)
        if result['status'] == 'queued':
            traffic_socketio.emit('traffic_incoming', {
                'dataset_code': code, 'record_key': result['record_key']
            }, namespace='/ws/traffic')
        return _ok(result)
    except Exception as e:
        return _fail(str(e), 500)


@traffic_bp.route('/sync/consume', methods=['POST'])
def sync_consume():
    """手动触发一次增量消费（验证实时链路，无需等调度器）。"""
    try:
        result = sync_service.consume_incoming(trigger='manual')
        traffic_socketio.emit('traffic_synced', result, namespace='/ws/traffic')
        return _ok(result)
    except Exception as e:
        return _fail(str(e), 500)


@traffic_bp.route('/scheduler/start', methods=['POST'])
def scheduler_start():
    data = request.get_json(force=True) or {}
    interval = int(data.get('interval_sec', 5))
    started = sync_service.start_scheduler(interval)
    return _ok({'started': started, 'running': sync_service._running, 'interval_sec': interval})


@traffic_bp.route('/scheduler/stop', methods=['POST'])
def scheduler_stop():
    return _ok({'stopped': sync_service.stop_scheduler(), 'running': sync_service._running})


@traffic_socketio.on('connect', namespace='/ws/traffic')
def ws_connect():
    logger.info('交通实时通道客户端连接')
    traffic_socketio.emit('traffic_connected', {'status': 'ok'}, namespace='/ws/traffic')
