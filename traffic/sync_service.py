"""交通数据同步服务：全量导入 + 实时增量消费。

设计目的（课程要求 2/4）：
  - 对原始系统数据库进行"实时更新"：上游写入 traffic_incoming 队列，
    本服务按周期/手动触发消费，upsert 到事实表并记录日志；
  - 单例 + 可注入连接工厂，便于测试与调度器复用。
"""
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from utils.db_config import get_db_connection
from traffic.processor import PROCESSORS, new_batch_id

logger = logging.getLogger(__name__)

INSERT_TEMPLATES = {
    'road_risk': """
        INSERT INTO traffic_road_risk
          (record_key, road_type, num_lanes, curvature, speed_limit, lighting, weather,
           road_signs_present, public_road, time_of_day, holiday, school_season,
           num_reported_accidents, accident_risk, source, batch_id)
        VALUES (%(record_key)s, %(road_type)s, %(num_lanes)s, %(curvature)s, %(speed_limit)s,
                %(lighting)s, %(weather)s, %(road_signs_present)s, %(public_road)s,
                %(time_of_day)s, %(holiday)s, %(school_season)s, %(num_reported_accidents)s,
                %(accident_risk)s, %(source)s, %(batch_id)s)
        ON DUPLICATE KEY UPDATE
          accident_risk=VALUES(accident_risk), batch_id=VALUES(batch_id),
          updated_at=CURRENT_TIMESTAMP
    """,
    'accident_sample': """
        INSERT INTO traffic_accident_sample
          (record_key, weather, road_type, time_of_day, traffic_density, speed_limit,
           number_of_vehicles, driver_alcohol, accident_severity, road_condition,
           vehicle_type, driver_age, driver_experience, road_light_condition,
           accident, data_quality, source, batch_id)
        VALUES (%(record_key)s, %(weather)s, %(road_type)s, %(time_of_day)s,
                %(traffic_density)s, %(speed_limit)s, %(number_of_vehicles)s,
                %(driver_alcohol)s, %(accident_severity)s, %(road_condition)s,
                %(vehicle_type)s, %(driver_age)s, %(driver_experience)s,
                %(road_light_condition)s, %(accident)s, %(data_quality)s,
                %(source)s, %(batch_id)s)
        ON DUPLICATE KEY UPDATE
          accident=VALUES(accident), data_quality=VALUES(data_quality),
          batch_id=VALUES(batch_id), updated_at=CURRENT_TIMESTAMP
    """,
}


class TrafficSyncService:
    """交通数据同步服务（单例）。"""

    _instance = None
    _lock = threading.RLock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._init()
        return cls._instance

    def _init(self):
        self._write_lock = threading.RLock()
        self._running = False
        self._timer = None

    def _conn(self):
        return get_db_connection()

    # ---------- 日志 ----------
    def write_log(self, cursor, batch_id, dataset_code, trigger, status,
                  source_count, inserted, updated, failed, duration_ms, error=None):
        cursor.execute("""
            INSERT INTO traffic_sync_log
              (batch_id, dataset_code, trigger_type, status, source_count,
               inserted, updated, failed, duration_ms, error_msg)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (batch_id, dataset_code, trigger, status, source_count, inserted,
              updated, failed, duration_ms, str(error)[:2000] if error else None))

    # ---------- 全量导入 ----------
    def full_import(self, dataset_code: str, trigger='manual'):
        processor_cls = PROCESSORS.get(dataset_code)
        if not processor_cls:
            raise ValueError(f'未知数据集: {dataset_code}')
        t0 = time.time()
        batch_id = new_batch_id('full')
        processor = processor_cls()
        rows = processor.process(batch_id)
        stats = processor.stats
        sql = INSERT_TEMPLATES[dataset_code]
        conn = self._conn()
        try:
            with self._write_lock, conn.cursor() as cur:
                before = self._table_count(cur, processor.table)
                # MySQL affected rows: 1=insert, 2=update (ON DUPLICATE KEY UPDATE)
                cur.executemany(sql, [self._normalize(r) for r in rows])
                after = self._table_count(cur, processor.table)
                inserted = max(0, after - before)
                updated = len(rows) - inserted
                self.write_log(cur, batch_id, dataset_code, trigger, 'success',
                               stats['source_count'], inserted, updated, stats['dropped'],
                               int((time.time() - t0) * 1000))
            conn.commit()
            result = {
                'batch_id': batch_id, 'dataset_code': dataset_code, 'status': 'success',
                'source_count': stats['source_count'], 'valid_count': stats['valid_count'],
                'dropped': stats['dropped'], 'inserted': inserted, 'updated': updated,
                'total': after, 'duration_ms': int((time.time() - t0) * 1000),
            }
            logger.info('全量导入完成: %s', result)
            return result
        except Exception as e:
            conn.rollback()
            with conn.cursor() as cur:
                self.write_log(cur, batch_id, dataset_code, trigger, 'failed',
                               stats.get('source_count', 0), 0, 0, 0,
                               int((time.time() - t0) * 1000), e)
            conn.commit()
            raise
        finally:
            conn.close()

    def import_frame(self, dataset_code: str, df, trigger='import', source=None):
        """从 DataFrame 幂等导入（数据管理模块上传文件走此入口）。

        与 full_import 共用 INSERT_TEMPLATES / 日志 / 写锁，仅数据来源不同；
        这样上传导入与实时更新走完全一致的清洗与幂等规则。
        """
        import pandas as pd
        processor_cls = PROCESSORS.get(dataset_code)
        if not processor_cls:
            raise ValueError(f'未知数据集: {dataset_code}')
        if not isinstance(df, pd.DataFrame) or df.empty:
            raise ValueError('上传文件无有效数据')

        t0 = time.time()
        batch_id = new_batch_id('import')
        processor = processor_cls()
        rows = processor.process_frame(df, batch_id)
        stats = processor.stats
        if source:
            for r in rows:
                r['source'] = source

        sql = INSERT_TEMPLATES[dataset_code]
        conn = self._conn()
        try:
            with self._write_lock, conn.cursor() as cur:
                before = self._table_count(cur, processor.table)
                cur.executemany(sql, [self._normalize(r) for r in rows])
                after = self._table_count(cur, processor.table)
                inserted = max(0, after - before)
                updated = len(rows) - inserted
                self.write_log(cur, batch_id, dataset_code, trigger, 'success',
                               stats['source_count'], inserted, updated, stats['dropped'],
                               int((time.time() - t0) * 1000))
            conn.commit()
            return {
                'batch_id': batch_id, 'dataset_code': dataset_code, 'status': 'success',
                'source_count': stats['source_count'], 'valid_count': stats['valid_count'],
                'dropped': stats['dropped'], 'inserted': inserted, 'updated': updated,
                'total': after, 'duration_ms': int((time.time() - t0) * 1000),
            }
        except Exception as e:
            conn.rollback()
            with conn.cursor() as cur:
                self.write_log(cur, batch_id, dataset_code, trigger, 'failed',
                               stats.get('source_count', 0), 0, 0, 0,
                               int((time.time() - t0) * 1000), e)
            conn.commit()
            raise
        finally:
            conn.close()

    @staticmethod
    def _normalize(row):
        """MySQL 不接受 pd.NA/numpy 标量，统一转 Python 原生类型。"""
        out = {}
        for k, v in row.items():
            if v is None:
                out[k] = None
            elif hasattr(v, 'item'):
                out[k] = v.item()
            else:
                out[k] = v
        return out

    @staticmethod
    def _table_count(cursor, table):
        cursor.execute(f'SELECT COUNT(*) FROM {table}')
        return cursor.fetchone()[0]

    # ---------- 实时增量：入队 ----------
    def push_incoming(self, dataset_code: str, record: dict) -> dict:
        """上游调用：把一条新记录推入队列表，等待同步器消费。"""
        if dataset_code not in INSERT_TEMPLATES:
            raise ValueError(f'未知数据集: {dataset_code}')
        processor_cls = PROCESSORS[dataset_code]
        # 用 processor 的字段规则规范化并生成幂等键
        df = processor_cls().clean(__import__('pandas').DataFrame([record]))
        rows = processor_cls().transform(df) if len(df) else []
        if not rows:
            return {'status': 'rejected', 'reason': 'invalid_record'}
        row = rows[0]
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO traffic_incoming (dataset_code, payload, record_key)
                    VALUES (%s, %s, %s)
                    ON DUPLICATE KEY UPDATE payload=VALUES(payload), status='pending',
                                            received_at=CURRENT_TIMESTAMP, error_msg=NULL
                """, (dataset_code,
                      json.dumps(self._normalize(row), ensure_ascii=False, default=str),
                      row['record_key']))
            conn.commit()
            return {'status': 'queued', 'record_key': row['record_key'],
                    'dataset_code': dataset_code}
        finally:
            conn.close()

    # ---------- 实时增量：消费 ----------
    def consume_incoming(self, limit=500, trigger='scheduler'):
        """消费队列表中的 pending 记录，upsert 到事实表。"""
        t0 = time.time()
        batch_id = new_batch_id('incr')
        conn = self._conn()
        stats = {'batch_id': batch_id, 'trigger': trigger, 'consumed': 0,
                 'applied': 0, 'failed': 0}
        try:
            with self._write_lock, conn.cursor() as cur:
                cur.execute("""
                    SELECT id, dataset_code, payload, record_key
                    FROM traffic_incoming WHERE status='pending'
                    ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED
                """, (limit,))
                pending = cur.fetchall()
                by_dataset = {}
                for rid, ds, payload, key in pending:
                    by_dataset.setdefault(ds, []).append((rid, json.loads(payload)))
                for ds, items in by_dataset.items():
                    sql = INSERT_TEMPLATES[ds]
                    for rid, row in items:
                        try:
                            cur.execute(sql, self._normalize(row))
                            cur.execute("""
                                UPDATE traffic_incoming SET status='applied', applied_at=NOW()
                                WHERE id=%s
                            """, (rid,))
                            stats['applied'] += 1
                        except Exception as e:
                            cur.execute("""
                                UPDATE traffic_incoming SET status='failed', error_msg=%s
                                WHERE id=%s
                            """, (str(e)[:1000], rid))
                            stats['failed'] += 1
                stats['consumed'] = len(pending)
                # 只有真正消费到记录才写日志，避免定时空跑污染 sync_log
                if pending:
                    self.write_log(cur, batch_id, 'mixed', trigger, 'success',
                                   len(pending), stats['applied'], 0, stats['failed'],
                                   int((time.time() - t0) * 1000))
            conn.commit()
            stats['duration_ms'] = int((time.time() - t0) * 1000)
            return stats
        except Exception as e:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---------- 状态查询 ----------
    def status(self):
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute('SELECT COUNT(*) FROM traffic_road_risk')
                risk = cur.fetchone()[0]
                cur.execute('SELECT COUNT(*) FROM traffic_accident_sample')
                sample = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM traffic_incoming WHERE status='pending'")
                pending = cur.fetchone()[0]
                cur.execute("""
                    SELECT batch_id, dataset_code, trigger_type, status, source_count,
                           inserted, updated, failed, duration_ms, sync_time
                    FROM traffic_sync_log ORDER BY id DESC LIMIT 10
                """)
                cols = [d[0] for d in cur.description]
                logs = [dict(zip(cols, r)) for r in cur.fetchall()]
                for log in logs:
                    if log.get('sync_time'):
                        log['sync_time'] = log['sync_time'].strftime('%Y-%m-%d %H:%M:%S')
            latest = logs[0] if logs else None
            return {
                'road_risk_total': risk, 'accident_sample_total': sample,
                'pending': pending, 'recent_logs': logs,
                'scheduler_running': self._running,
                # 供前端"数据同步时间"直接展示，无需自行解析 recent_logs
                'last_sync_at': latest['sync_time'] if latest else None,
                'last_batch_id': latest['batch_id'] if latest else None,
                'last_trigger': latest['trigger_type'] if latest else None,
            }
        finally:
            conn.close()

    # ---------- 定时调度 ----------
    def start_scheduler(self, interval_sec=5):
        if self._running:
            return False
        self._running = True

        def loop():
            while self._running:
                try:
                    stats = self.consume_incoming()
                    if stats['consumed']:
                        logger.info('实时同步: %s', stats)
                except Exception as e:
                    logger.exception('实时同步异常: %s', e)
                time.sleep(interval_sec)

        t = threading.Thread(target=loop, name='traffic-sync', daemon=True)
        t.start()
        self._timer = t
        return True

    def stop_scheduler(self):
        self._running = False
        return True


# 模块级单例
sync_service = TrafficSyncService()
