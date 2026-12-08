"""统一数据管理服务层（DAO / 策略 / 单例）。

职责：
  - 数据集清单与统计（覆盖爬虫 + 交通实时两条链路）
  - 统一分页查询 / 筛选（参数白名单，防注入）
  - 统一导出 / 导入（导入复用 traffic.sync_service 的清洗与幂等规则）
  - 聚合同步状态（medical sync_log + traffic_sync_log + 两个调度器）
  - 统一手动触发（爬虫同步 / 交通全量 / 实时队列消费）
  - 快照与回滚（交通表同样可回滚）
"""
import io
import logging
import threading
import time
from datetime import datetime

import pandas as pd

from data_manager.registry import all_specs, get_spec
from utils.db_config import get_db_connection

logger = logging.getLogger(__name__)


def _fmt_dt(v):
    if isinstance(v, (datetime,)):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    return str(v) if v is not None else None


class DataManagerService:
    _instance = None
    _lock = threading.RLock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    @staticmethod
    def _conn():
        return get_db_connection()

    # ---------- 数据集清单 ----------
    def list_datasets(self):
        result = []
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                for spec in all_specs():
                    cur.execute(f'SELECT COUNT(*) FROM `{spec.table}`')
                    total = cur.fetchone()[0]
                    last = None
                    if 'updated_at' in spec.columns:
                        cur.execute(f'SELECT MAX(updated_at) FROM `{spec.table}`')
                        last = _fmt_dt(cur.fetchone()[0])
                    result.append({
                        'code': spec.code, 'label': spec.label,
                        'table': spec.table, 'source': spec.source,
                        'total': total, 'lastUpdate': last,
                        'columns': list(spec.columns),
                    })
        finally:
            conn.close()
        return result

    # ---------- 统一查询（参数白名单） ----------
    def query(self, code, filters=None, page=1, size=20, sort_desc=True):
        spec = get_spec(code)
        if not spec:
            raise ValueError(f'未知数据集: {code}')
        page = max(1, int(page))
        size = min(500, max(1, int(size)))
        where, params = [], []
        for key, val in (filters or {}).items():
            if val in (None, '') or key not in spec.filters:
                continue
            col, mode = spec.filters[key]
            if mode == 'eq':
                where.append(f'`{col}`=%s'); params.append(val)
            elif mode == 'like':
                where.append(f'`{col}` LIKE %s'); params.append(f'%{val}%')
            elif mode == 'gte':
                where.append(f'`{col}`>=%s'); params.append(val)
            elif mode == 'lte':
                where.append(f'`{col}`<=%s'); params.append(val)
        wsql = (' WHERE ' + ' AND '.join(where)) if where else ''
        order = 'DESC' if sort_desc else 'ASC'
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f'SELECT COUNT(*) FROM `{spec.table}`{wsql}', params)
                total = cur.fetchone()[0]
                cur.execute(
                    f"SELECT {','.join(f'`{c}`' for c in spec.columns)} FROM `{spec.table}`{wsql} "
                    f"ORDER BY `{spec.sort_column}` {order} LIMIT %s OFFSET %s",
                    params + [size, (page - 1) * size]
                )
                cols = [d[0] for d in cur.description]
                rows = []
                for row in cur.fetchall():
                    d = dict(zip(cols, row))
                    for k, v in list(d.items()):
                        if isinstance(v, datetime):
                            d[k] = _fmt_dt(v)
                        elif hasattr(v, 'item'):
                            d[k] = v.item()
                    rows.append(d)
        finally:
            conn.close()
        return {'total': total, 'page': page, 'page_size': size, 'list': rows}

    # ---------- 统一导出 ----------
    def export(self, code, filters=None, fmt='csv'):
        spec = get_spec(code)
        if not spec:
            raise ValueError(f'未知数据集: {code}')
        data = self.query(code, filters, page=1, size=500, sort_desc=False)
        # 导出走全量：分批拉取避免 500 上限
        if data['total'] > 500:
            all_rows = []
            for p in range(1, (data['total'] // 500) + 2):
                all_rows.extend(self.query(code, filters, page=p, size=500,
                                           sort_desc=False)['list'])
            data['list'] = all_rows
        df = pd.DataFrame(data['list'], columns=list(spec.columns))

        if fmt == 'json':
            return io.BytesIO(df.to_json(orient='records', force_ascii=False).encode('utf-8')), \
                f'{code}_export.json', 'application/json; charset=utf-8'
        if fmt == 'excel':
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine='openpyxl') as w:
                df.to_excel(w, index=False, sheet_name=code)
            buf.seek(0)
            return buf, f'{code}_export.xlsx', \
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        buf = io.BytesIO(df.to_csv(index=False).encode('utf-8-sig'))
        return buf, f'{code}_export.csv', 'text/csv'

    # ---------- 统一导入 ----------
    def import_file(self, code, df, source='data_manager'):
        spec = get_spec(code)
        if not spec:
            raise ValueError(f'未知数据集: {code}')
        if not spec.traffic_code:
            # 医疗 cases 导入保留在 app.py 原有 /data/import（模板结构不同），此处不重复实现
            raise ValueError('医疗病例请使用原有 /data/import 接口导入')
        from traffic.sync_service import sync_service
        return sync_service.import_frame(spec.traffic_code, df, trigger='import', source=source)

    # ---------- 聚合状态（爬虫 + 交通实时） ----------
    def aggregate_status(self):
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, sync_time, status, csv_count, inserted, updated, failed, "
                    "duration_ms, error_msg FROM sync_log ORDER BY id DESC LIMIT 10")
                cols = [d[0] for d in cur.description]
                crawl_logs = []
                for row in cur.fetchall():
                    d = dict(zip(cols, row))
                    d['sync_time'] = _fmt_dt(d['sync_time'])
                    crawl_logs.append(d)
                cur.execute(
                    "SELECT batch_id, dataset_code, trigger_type, status, source_count, "
                    "inserted, updated, failed, duration_ms, sync_time "
                    "FROM traffic_sync_log ORDER BY id DESC LIMIT 10")
                cols = [d[0] for d in cur.description]
                traffic_logs = []
                for row in cur.fetchall():
                    d = dict(zip(cols, row))
                    d['sync_time'] = _fmt_dt(d['sync_time'])
                    traffic_logs.append(d)
                counts = {}
                for t in ('cases', 'traffic_road_risk', 'traffic_accident_sample'):
                    cur.execute(f'SELECT COUNT(*) FROM `{t}`')
                    counts[t] = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM traffic_incoming WHERE status='pending'")
                pending = cur.fetchone()[0]
        finally:
            conn.close()

        from traffic.sync_service import sync_service
        try:
            traffic = sync_service.status()
        except Exception as e:
            traffic = {'error': str(e)}

        # 爬虫调度器常驻状态（真实运行时必须是常驻后台进程）
        try:
            from utils.scheduler_daemon import status as daemon_status
            crawler_scheduler = daemon_status()
        except Exception as e:
            crawler_scheduler = {'running': None, 'error': str(e)}

        return {
            'counts': counts,
            'crawler': {'logs': crawl_logs, 'scheduler': crawler_scheduler},
            'traffic_realtime': {**traffic, 'logs': traffic_logs, 'pending': pending},
            'updated_at': _fmt_dt(datetime.now()),
        }

    # ---------- 统一一致性核对 ----------
    def consistency(self):
        """一致性核对：交通库内完整性（复用 traffic.consistency）+ 医疗 cases 轻量校验。

        纯 SQL，不读 CSV，可安全暴露给页面与定时任务高频调用；
        全量 CSV↔库比对仍由 `spiders.data_sync_manager.validate_data_consistency()` 承担。
        """
        from traffic.consistency import run_checks as run_traffic_checks

        traffic = run_traffic_checks(use_api=False)

        items = []
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute('SELECT COUNT(*) FROM cases')
                total = cur.fetchone()[0]
                cur.execute(
                    "SELECT COUNT(*) - COUNT(DISTINCT detailUrl) FROM cases "
                    "WHERE detailUrl IS NOT NULL AND detailUrl <> ''")
                dup = cur.fetchone()[0]
                items.append({
                    'name': 'cases.detailUrl 唯一',
                    'expected': '0 条重复',
                    'actual': f'{dup} 条重复（共 {total} 行）',
                    'passed': dup == 0, 'level': 'error', 'detail': '唯一索引 uk_detailUrl 守护',
                })
                cur.execute(
                    "SELECT COUNT(*) FROM cases WHERE content IS NULL OR content = ''")
                empty = cur.fetchone()[0]
                items.append({
                    'name': 'cases.content 非空',
                    'expected': '0 条空内容',
                    'actual': f'{empty} 条空内容',
                    'passed': empty == 0, 'level': 'warn',
                })
                cur.execute(
                    'SELECT id, status, inserted, updated, failed, sync_time '
                    'FROM sync_log ORDER BY id DESC LIMIT 1')
                last = cur.fetchone()
        finally:
            conn.close()

        if last:
            items.append({
                'name': '最近一次爬虫同步状态',
                'expected': 'success',
                'actual': f'#{last[0]} → {last[1]}（+{last[2]}/~{last[3]}/!{last[4]}）',
                'passed': last[1] != 'failed', 'level': 'warn',
            })
        else:
            items.append({
                'name': '最近一次爬虫同步状态',
                'expected': '至少 1 条日志',
                'actual': '无日志', 'passed': False, 'level': 'warn',
                'detail': '尚未跑过爬虫同步',
            })

        medical_errors = [i for i in items if not i['passed'] and i['level'] == 'error']
        return {
            'ok': traffic['ok'] and not medical_errors,
            'traffic': traffic,
            'medical': {
                'total': len(items),
                'passed': sum(1 for i in items if i['passed']),
                'failed': len(medical_errors),
                'items': items,
            },
            'checked_at': _fmt_dt(datetime.now()),
        }

    # ---------- 统一触发 ----------
    def trigger_sync(self, target, payload=None):
        payload = payload or {}
        if target == 'crawler':
            # 复用 app.py 注入的同步器；此处用延迟导入避免循环依赖
            import app as app_module
            mgr = getattr(app_module, 'data_sync_manager', None)
            if not mgr:
                raise RuntimeError('爬虫同步模块不可用')
            ok = mgr.force_sync()
            return {'target': target, 'status': 'success' if ok else 'partial',
                    'detail': mgr.get_sync_status()}
        if target in ('traffic_full', 'traffic_consume'):
            from traffic.sync_service import sync_service
            if target == 'traffic_full':
                code = payload.get('dataset_code', 'road_risk')
                result = sync_service.full_import(code, trigger='manual')
            else:
                result = sync_service.consume_incoming(trigger='manual')
            return {'target': target, 'status': 'success', 'detail': result}
        raise ValueError(f'未知触发目标: {target}')

    # ---------- 快照与回滚 ----------
    def snapshot(self, code):
        spec = get_spec(code)
        if not spec:
            raise ValueError(f'未知数据集: {code}')
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        snap_table = f'{spec.table}_snap_{ts}'
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f'CREATE TABLE `{snap_table}` LIKE `{spec.table}`')
                cur.execute(f'INSERT INTO `{snap_table}` SELECT * FROM `{spec.table}`')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return {'dataset': code, 'snapshot_table': snap_table}

    def rollback(self, code, snapshot_table):
        spec = get_spec(code)
        if not spec:
            raise ValueError(f'未知数据集: {code}')
        # 只允许回滚到本数据集的快照表，防止误操作其他表
        if not snapshot_table.startswith(spec.table + '_snap_'):
            raise ValueError('快照表与数据集不匹配')
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute('SELECT COUNT(*) FROM information_schema.tables '
                            'WHERE table_schema=DATABASE() AND table_name=%s', (snapshot_table,))
                if not cur.fetchone()[0]:
                    raise ValueError('快照表不存在')
                cur.execute(f'SELECT COUNT(*) FROM `{spec.table}`')
                before = cur.fetchone()[0]
                # 回滚前自动为当前状态留一个快照，保证可逆
                self._snapshot_in_tx(cur, spec.table)
                cur.execute(f'DELETE FROM `{spec.table}`')
                cur.execute(f'INSERT INTO `{spec.table}` SELECT * FROM `{snapshot_table}`')
                cur.execute(f'SELECT COUNT(*) FROM `{spec.table}`')
                after = cur.fetchone()[0]
            conn.commit()
            return {'dataset': code, 'from_snapshot': snapshot_table,
                    'before': before, 'after': after}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _snapshot_in_tx(cur, table):
        ts = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        snap = f'{table}_pre_rollback_{ts}'
        cur.execute(f'CREATE TABLE `{snap}` LIKE `{table}`')
        cur.execute(f'INSERT INTO `{snap}` SELECT * FROM `{table}`')
        return snap


service = DataManagerService()
