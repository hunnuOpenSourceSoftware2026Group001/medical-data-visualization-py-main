"""统一数据管理 API 蓝图，挂载在 /data/manage 下。

与原有 /data/* 医疗接口并存、互不破坏；新增子界面与团队同学统一用这套接口。
"""
import io
import logging

from flask import Blueprint, request, jsonify, send_file

from data_manager.service import service
from traffic.sync_service import sync_service

logger = logging.getLogger(__name__)

data_bp = Blueprint('data_manager', __name__, url_prefix='/data/manage')


def _ok(data=None, **kw):
    return jsonify({'message': 'success', 'code': 200, 'data': data or {}, **kw})


def _fail(msg, code=400):
    return jsonify({'message': msg, 'code': code, 'data': {}}), code


@data_bp.route('/datasets', methods=['GET'])
def datasets():
    """统一数据集清单：覆盖爬虫 cases 与交通实时两张表。"""
    try:
        return _ok(service.list_datasets())
    except Exception as e:
        logger.exception('数据集清单失败')
        return _fail(str(e), 500)


@data_bp.route('/query', methods=['GET', 'POST'])
def query():
    """统一分页查询 + 筛选。GET 用 querystring，POST 用 JSON body。"""
    args = request.get_json(silent=True) or request.values
    code = args.get('dataset')
    if not code:
        return _fail('需要 dataset 参数')
    try:
        page = int(args.get('page', 1))
        size = int(args.get('page_size', 20))
        known = {'dataset', 'page', 'page_size'}
        filters = {k: v for k, v in args.items() if k not in known}
        return _ok(service.query(code, filters, page, size))
    except ValueError as e:
        return _fail(str(e), 400)
    except Exception as e:
        logger.exception('统一查询失败')
        return _fail(str(e), 500)


@data_bp.route('/export', methods=['GET'])
def export():
    """统一导出：dataset + format(csv/excel/json) + 任意筛选参数。"""
    code = request.args.get('dataset')
    if not code:
        return _fail('需要 dataset 参数')
    fmt = (request.args.get('format') or 'csv').lower()
    known = {'dataset', 'format'}
    filters = {k: v for k, v in request.args.items() if k not in known}
    try:
        buf, filename, mimetype = service.export(code, filters, fmt)
        return send_file(buf, as_attachment=True, download_name=filename, mimetype=mimetype)
    except Exception as e:
        logger.exception('统一导出失败')
        return _fail(str(e), 500)


@data_bp.route('/import', methods=['POST'])
def import_file():
    """统一导入交通数据集：multipart file + dataset，复用清洗与幂等规则。"""
    code = request.form.get('dataset')
    file = request.files.get('file')
    if not code or not file or not file.filename:
        return _fail('需要 dataset 参数与上传文件')
    ext = file.filename.rsplit('.', 1)[-1].lower()
    try:
        if ext == 'csv':
            df = __import__('pandas').read_csv(file)
        elif ext in ('xls', 'xlsx'):
            df = __import__('pandas').read_excel(file, engine='openpyxl')
        else:
            return _fail('仅支持 CSV / Excel 文件')
        result = service.import_file(code, df, source=file.filename)
        return _ok(result)
    except Exception as e:
        logger.exception('统一导入失败')
        return _fail(str(e), 500)


@data_bp.route('/status', methods=['GET'])
def status():
    """聚合同步状态：爬虫同步日志 + 交通实时同步日志 + 两个调度器状态。"""
    try:
        return _ok(service.aggregate_status())
    except Exception as e:
        logger.exception('聚合状态失败')
        return _fail(str(e), 500)


@data_bp.route('/stats', methods=['GET'])
def stats():
    """统一统计 KPI：为新增数据管理子界面提供汇总。"""
    try:
        st = sync_service.status()
        risk_rows = st['road_risk_total']
        return _ok({
            'roadRiskTotal': risk_rows,
            'accidentSampleTotal': st['accident_sample_total'],
            'pending': st['pending'],
            'schedulerRunning': st['scheduler_running'],
            'lastSyncAt': st.get('last_sync_at'),
        })
    except Exception as e:
        logger.exception('统一统计失败')
        return _fail(str(e), 500)


@data_bp.route('/consistency', methods=['GET'])
def consistency():
    """一致性核对面板：交通库内完整性 + 医疗 cases 轻量校验。"""
    try:
        return _ok(service.consistency())
    except Exception as e:
        logger.exception('一致性核对失败')
        return _fail(str(e), 500)


@data_bp.route('/sync/trigger', methods=['POST'])
def trigger_sync():
    """统一手动触发：crawler(爬虫同步) / traffic_full(全量) / traffic_consume(增量消费)。"""
    body = request.get_json(silent=True) or {}
    target = body.get('target')
    if not target:
        return _fail('需要 target 参数')
    try:
        result = service.trigger_sync(target, body)
        # 交通链路同步后广播，前端新页面可实时刷新
        if target.startswith('traffic'):
            try:
                from traffic.api import traffic_socketio
                traffic_socketio.emit('traffic_synced', result, namespace='/ws/traffic')
            except Exception:
                pass
        return _ok(result)
    except Exception as e:
        logger.exception('同步触发失败')
        return _fail(str(e), 500)


@data_bp.route('/snapshot', methods=['POST'])
def snapshot():
    """为指定数据集建快照，用于回滚。"""
    body = request.get_json(silent=True) or {}
    code = body.get('dataset')
    if not code:
        return _fail('需要 dataset 参数')
    try:
        return _ok(service.snapshot(code))
    except Exception as e:
        logger.exception('快照失败')
        return _fail(str(e), 500)


@data_bp.route('/rollback', methods=['POST'])
def rollback():
    """回滚到指定快照（回滚前自动为当前状态留快照，保证可逆）。"""
    body = request.get_json(silent=True) or {}
    code = body.get('dataset')
    snap = body.get('snapshot_table')
    if not code or not snap:
        return _fail('需要 dataset 与 snapshot_table 参数')
    try:
        return _ok(service.rollback(code, snap))
    except Exception as e:
        logger.exception('回滚失败')
        return _fail(str(e), 500)
