import logging
import os
import time
import csv
import threading
import pymysql
import json
from datetime import datetime
from hashlib import md5
from utils.db_config import get_db_config

# 配置日志：控制台 + 落盘（logs/sync.log，按大小轮转）
_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'logs')
os.makedirs(_LOG_DIR, exist_ok=True)
try:
    from logging.handlers import RotatingFileHandler
    _file_handler = RotatingFileHandler(
        os.path.join(_LOG_DIR, 'sync.log'), maxBytes=5 * 1024 * 1024,
        backupCount=3, encoding='utf-8'
    )
    _file_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
except Exception:
    _file_handler = logging.StreamHandler()
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(), _file_handler],
    force=True
)
logger = logging.getLogger('data_sync_manager')

# 数据库配置（延迟读取，避免 import 期因缺 .env 导致整个调度系统无法导入）
DB_CONFIG = None


def _get_db_config():
    """惰性加载数据库配置"""
    global DB_CONFIG
    if DB_CONFIG is None:
        DB_CONFIG = get_db_config()
    return DB_CONFIG

# CSV文件路径
CSV_FILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'temp2.csv')

# 同步状态记录文件
SYNC_STATUS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sync_status.json')

## 数据同步配置
SYNC_CONFIG = {
    'batch_size': 20,  # 更小的批次大小，减少锁持有时间
    'check_interval': 60,  # 文件监控检查间隔（秒）
    'sync_timeout': 300,  # 同步超时时间（秒）
    'max_retries': 3  # 最大重试次数
}

class DataSyncManager:
    """数据同步管理器"""
    
    def __init__(self):
        self.sync_status = self._load_sync_status()
        self.last_csv_modify_time = None
        self.last_csv_hash = None
        # 保护全局状态：定时任务/手动同步/一致性校验可能并发执行
        self._lock = threading.RLock()
    
    def _load_sync_status(self):
        """加载同步状态"""
        try:
            if os.path.exists(SYNC_STATUS_FILE):
                with open(SYNC_STATUS_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            logger.error(f"加载同步状态失败: {e}")
        
        # 返回默认状态
        return {
            'last_sync_time': None,
            'last_sync_status': 'none',
            'sync_count': 0,
            'failed_count': 0,
            'success_count': 0,
            'last_error': None,
            'csv_record_count': 0,
            'db_record_count': 0
        }
    
    def _save_sync_status(self):
        """保存同步状态"""
        try:
            with open(SYNC_STATUS_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.sync_status, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存同步状态失败: {e}")
    
    def _get_db_connection(self):
        """获取数据库连接（带超时设置，避免长时间挂起）"""
        try:
            cfg = dict(_get_db_config())
            cfg.setdefault('connect_timeout', 10)
            cfg.setdefault('read_timeout', 30)
            cfg.setdefault('write_timeout', 30)
            connection = pymysql.connect(**cfg)
            return connection
        except Exception as e:
            logger.error(f"数据库连接失败: {e}")
            raise
    
    def _calculate_csv_hash(self):
        """计算CSV文件的哈希值，用于检测文件变化"""
        try:
            if not os.path.exists(CSV_FILE_PATH):
                return None
            
            hasher = md5()
            with open(CSV_FILE_PATH, 'rb') as f:
                # 跳过表头行
                f.readline()
                # 计算其余内容的哈希
                while True:
                    data = f.read(65536)  # 64KB chunks
                    if not data:
                        break
                    hasher.update(data)
            return hasher.hexdigest()
        except Exception as e:
            logger.error(f"计算CSV哈希值失败: {e}")
            return None
    
    def _read_csv_data(self):
        """读取CSV文件数据"""
        try:
            if not os.path.exists(CSV_FILE_PATH):
                logger.warning(f"CSV文件不存在: {CSV_FILE_PATH}")
                return [], 0
            
            data = []
            with open(CSV_FILE_PATH, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # 确保所有必需的字段都存在
                    # 从spiderMain.py的表头可以看到需要的字段
                    required_fields = ['type', 'gender', 'age', 'time', 'content', 'docName', 'docHospital', 'department', 'detailUrl']
                    for field in required_fields:
                        if field not in row:
                            row[field] = ''
                    
                    # 添加可选字段
                    optional_fields = ['height', 'weight', 'illDuration', 'allergy']
                    for field in optional_fields:
                        if field not in row:
                            row[field] = ''
                    
                    data.append(row)
            
            record_count = len(data)
            logger.info(f"成功读取CSV文件，共{record_count}条记录")
            return data, record_count
        except Exception as e:
            logger.error(f"读取CSV文件失败: {e}")
            return [], 0
    
    def _get_db_record_count(self):
        """获取数据库中的记录数"""
        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT COUNT(*) FROM cases")
                    count = cursor.fetchone()[0]
                    return count
        except Exception as e:
            logger.error(f"获取数据库记录数失败: {e}")
            return -1
    
    # 可重试的异常类型：连接类、超时类、死锁/锁等待类
    _RETRYABLE_ERRORS = (
        pymysql.err.OperationalError,
        pymysql.err.InterfaceError,
        pymysql.err.InternalError,
        pymysql.err.DatabaseError,
    )
    _RETRYABLE_KEYWORDS = ('lock wait timeout', 'deadlock', 'lost connection',
                           'server has gone away', 'can\'t connect', 'timeout',
                           'connection reset', 'broken pipe')

    @classmethod
    def _is_retryable(cls, exc):
        """判断异常是否值得重试"""
        if isinstance(exc, cls._RETRYABLE_ERRORS):
            return True
        msg = str(exc).lower()
        return any(kw in msg for kw in cls._RETRYABLE_KEYWORDS)

    def _sync_data_to_db(self, csv_data):
        """将CSV数据同步到数据库（幂等写入 + 多类异常重试 + 指数退避）"""
        max_retries = SYNC_CONFIG['max_retries']
        total_inserted = 0
        total_updated = 0
        total_failed = 0
        batch_size = SYNC_CONFIG['batch_size']

        # 用"真实新增行数"校准 inserted：executemany 的 affected_rows 在混合批次中
        # 无法可靠区分插入(1)/更新(2)，故用同步前后的表行数差作为准确的新增数。
        try:
            db_count_before = self._get_db_record_count()
        except Exception:
            db_count_before = -1

        # CSV 内部按 detailUrl 去重，避免同一文件内重复行反复写入
        seen = set()
        deduped = []
        for row in csv_data:
            url = (row.get('detailUrl') or '').strip()
            key = url if url else ('__nourl__' + str(len(deduped)))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(row)
        if len(deduped) != len(csv_data):
            logger.info(f"CSV 内部去重: {len(csv_data)} -> {len(deduped)} 条")
        csv_data = deduped

        for i in range(0, len(csv_data), batch_size):
            batch = csv_data[i:i + batch_size]
            batch_no = i // batch_size + 1
            batch_retry = 0
            batch_success = False

            while not batch_success and batch_retry <= max_retries:
                try:
                    with self._get_db_connection() as conn:
                        with conn.cursor() as cursor:
                            insert_sql = """
                            INSERT INTO cases (`type`, gender, age, `time`, content, docName, docHospital, department, detailUrl,
                                             height, weight, illDuration, allergy)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON DUPLICATE KEY UPDATE
                                content = VALUES(content),
                                docName = VALUES(docName),
                                docHospital = VALUES(docHospital),
                                department = VALUES(department),
                                height = VALUES(height),
                                weight = VALUES(weight),
                                illDuration = VALUES(illDuration),
                                allergy = VALUES(allergy)
                            """
                            values = []
                            for row in batch:
                                values.append((
                                    (row.get('type') or '')[:255],
                                    (row.get('gender') or '')[:255],
                                    (row.get('age') or '')[:255],
                                    (row.get('time') or '')[:255],
                                    (row.get('content') or '')[:255],
                                    (row.get('docName') or '')[:255],
                                    (row.get('docHospital') or '')[:255],
                                    (row.get('department') or '')[:255],
                                    row.get('detailUrl') or '',
                                    (row.get('height') or '')[:255],
                                    (row.get('weight') or '')[:255],
                                    (row.get('illDuration') or '')[:255],
                                    (row.get('allergy') or '')[:255],
                                ))

                            affected_rows = cursor.executemany(insert_sql, values)
                            # MySQL: 插入=1, 更新=2
                            update_count = max(0, affected_rows - len(batch))
                            insert_count = len(batch) - update_count

                            total_inserted += insert_count
                            total_updated += update_count
                            conn.commit()
                            logger.info(f"批次 {batch_no} 同步完成，插入: {insert_count}, 更新: {update_count}")
                            batch_success = True
                except Exception as e:
                    logger.error(f"批次 {batch_no} 同步失败 (第{batch_retry+1}/{max_retries+1}次尝试): {e}")
                    if self._is_retryable(e) and batch_retry < max_retries:
                        batch_retry += 1
                        wait_time = min(2 ** batch_retry, 30)  # 指数退避，上限30秒
                        logger.warning(f"批次 {batch_no} 遇到可重试异常，{wait_time}秒后重试...")
                        time.sleep(wait_time)
                    else:
                        logger.error(f"批次 {batch_no} 同步失败且不可重试或已用尽重试，跳过该批次")
                        total_failed += len(batch)
                        break

            time.sleep(0.2)  # 轻微间隔，降低锁竞争

        # 以行数差校准真实新增数（更准确）
        try:
            db_count_after = self._get_db_record_count()
            if db_count_before >= 0 and db_count_after >= db_count_before:
                real_inserted = db_count_after - db_count_before
            else:
                real_inserted = total_inserted
        except Exception:
            real_inserted = total_inserted

        self._last_sync_stats = {
            'inserted': real_inserted,
            'updated': max(0, len(csv_data) - real_inserted - total_failed),
            'failed': total_failed,
        }
        total_inserted, total_updated = real_inserted, self._last_sync_stats['updated']
        if total_failed and not (total_inserted or total_updated):
            logger.error("所有批次同步失败")
            return False, total_inserted, total_updated
        if total_failed:
            logger.warning(f"部分批次失败，失败 {total_failed} 条；成功插入 {total_inserted}、更新 {total_updated}")
        else:
            logger.info(f"数据同步完成，总计插入: {total_inserted}, 更新: {total_updated}")
        return True, total_inserted, total_updated
    
    def _cleanup_duplicate_records(self):
        """清理 detailUrl 重复的脏数据，每组保留 id 最小的一条。

        注意：cases 表建立 uk_detailUrl 唯一索引后不会再产生新重复；
        本方法仅用于清理历史遗留的重复数据（幂等，可反复执行）。
        """
        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT COUNT(*) FROM cases c
                        JOIN (
                            SELECT detailUrl FROM cases
                            WHERE detailUrl IS NOT NULL AND detailUrl <> ''
                            GROUP BY detailUrl HAVING COUNT(*) > 1
                        ) d ON c.detailUrl = d.detailUrl
                        """
                    )
                    dup_rows = cursor.fetchone()[0]
                    if not dup_rows:
                        logger.info("无重复记录需要清理")
                        return 0

                    logger.warning(f"检测到 {dup_rows} 条重复记录，开始清理（每组保留 id 最小）")
                    cursor.execute(
                        """
                        DELETE c FROM cases c
                        JOIN (
                            SELECT detailUrl, MIN(id) AS keep_id
                            FROM cases
                            WHERE detailUrl IS NOT NULL AND detailUrl <> ''
                            GROUP BY detailUrl HAVING COUNT(*) > 1
                        ) d ON c.detailUrl = d.detailUrl AND c.id > d.keep_id
                        """
                    )
                    deleted = cursor.rowcount
                    conn.commit()
                    logger.info(f"已清理 {deleted} 条重复记录")
                    return deleted
        except Exception as e:
            logger.error(f"清理重复记录失败: {e}")
            return 0

    def _write_sync_log(self, status, csv_count, inserted, updated, failed, duration_ms, error_msg=None):
        """把每次同步结果写入 sync_log 表（数据库留痕，供大屏/运维查询）"""
        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO sync_log (status, csv_count, inserted, updated, failed, duration_ms, error_msg)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (status, csv_count, inserted, updated, failed, duration_ms,
                         (str(error_msg)[:2048] if error_msg else None))
                    )
                    conn.commit()
        except Exception as e:
            # 日志写入失败不应影响同步主流程
            logger.error(f"写入 sync_log 失败: {e}")
    
    def sync_csv_to_db(self):
        """将CSV数据同步到数据库的主方法（加锁防止并发重复同步）"""
        with self._lock:
            logger.info("开始执行CSV到数据库的同步")
            start_ts = time.time()
            self.sync_status['last_sync_time'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            csv_record_count = 0
            inserted = updated = failed = 0
            try:
                csv_data, csv_record_count = self._read_csv_data()
                if not csv_data:
                    logger.warning("没有要同步的数据")
                    self.sync_status.update({
                        'last_sync_status': 'failed', 'last_error': '没有要同步的数据',
                        'failed_count': self.sync_status['failed_count'] + 1,
                    })
                    self._save_sync_status()
                    self._write_sync_log('failed', 0, 0, 0, 0,
                                         int((time.time() - start_ts) * 1000), '没有要同步的数据')
                    return False

                success, inserted, updated = self._sync_data_to_db(csv_data)
                failed = getattr(self, '_last_sync_stats', {}).get('failed', 0)
                duration_ms = int((time.time() - start_ts) * 1000)

                if success:
                    deleted_duplicates = self._cleanup_duplicate_records()
                    self.sync_status.update({
                        'last_sync_status': 'success' if not failed else 'partial',
                        'sync_count': self.sync_status['sync_count'] + 1,
                        'success_count': self.sync_status['success_count'] + 1,
                        'last_error': None,
                        'csv_record_count': csv_record_count,
                        'db_record_count': self._get_db_record_count(),
                        'last_sync_duration_ms': duration_ms,
                        'last_sync_inserted': inserted,
                        'last_sync_updated': updated,
                    })
                    logger.info(f"同步成功: 插入{inserted}条，更新{updated}条，失败{failed}条，清理重复{deleted_duplicates}条")
                    self._write_sync_log(
                        'success' if not failed else 'partial',
                        csv_record_count, inserted, updated, failed, duration_ms
                    )
                else:
                    self.sync_status.update({
                        'last_sync_status': 'failed',
                        'failed_count': self.sync_status['failed_count'] + 1,
                    })
                    logger.error("同步失败")
                    self._write_sync_log('failed', csv_record_count, inserted, updated, failed,
                                         duration_ms, '所有批次同步失败')

                self._save_sync_status()
                return success
            except Exception as e:
                logger.error(f"同步过程中发生错误: {e}")
                self.sync_status.update({
                    'last_sync_status': 'failed', 'last_error': str(e),
                    'failed_count': self.sync_status['failed_count'] + 1,
                })
                self._save_sync_status()
                self._write_sync_log('failed', csv_record_count, inserted, updated, failed,
                                     int((time.time() - start_ts) * 1000), str(e))
                return False
    
    def check_csv_changes(self):
        """检查CSV文件是否有变化"""
        try:
            if not os.path.exists(CSV_FILE_PATH):
                logger.warning(f"CSV文件不存在: {CSV_FILE_PATH}")
                return False
            
            # 获取文件修改时间
            current_modify_time = os.path.getmtime(CSV_FILE_PATH)
            
            # 计算文件哈希
            current_hash = self._calculate_csv_hash()
            
            # 检查是否有变化
            has_changed = False
            
            if self.last_csv_modify_time != current_modify_time:
                has_changed = True
                logger.info(f"CSV文件修改时间变化: {self.last_csv_modify_time} -> {current_modify_time}")
            
            if self.last_csv_hash != current_hash:
                has_changed = True
                # 安全地打印哈希值，避免NoneType错误
                old_hash_str = f"{self.last_csv_hash[:8]}..." if self.last_csv_hash else "None"
                new_hash_str = f"{current_hash[:8]}..." if current_hash else "None"
                logger.info(f"CSV文件内容变化: {old_hash_str} -> {new_hash_str}")
            
            # 更新记录（加锁保护共享状态）
            with self._lock:
                self.last_csv_modify_time = current_modify_time
                self.last_csv_hash = current_hash

            return has_changed
        except Exception as e:
            logger.error(f"检查CSV文件变化失败: {e}")
            return False
    
    def monitor_and_sync(self):
        """监控CSV文件变化并自动同步"""
        logger.info("monitor_and_sync - 开始")
        
        try:
            logger.info(f"monitor_and_sync - 检查CSV文件: {CSV_FILE_PATH}")
            # 检查CSV文件是否存在
            if not os.path.exists(CSV_FILE_PATH):
                logger.warning(f"monitor_and_sync - CSV文件不存在: {CSV_FILE_PATH}")
                return False
            
            logger.info("monitor_and_sync - 检查CSV文件变化")
            if self.check_csv_changes():
                logger.info("monitor_and_sync - 检测到CSV文件变化，触发同步")
                return self.sync_csv_to_db()
            else:
                logger.info("monitor_and_sync - CSV文件未发生变化，无需同步")
                return True
        except Exception as e:
            logger.error(f"monitor_and_sync - 异常: {e}")
            import traceback
            logger.error(f"monitor_and_sync - 异常堆栈信息: {traceback.format_exc()}")
            # 更新同步状态
            self.sync_status['last_sync_status'] = 'failed'
            self.sync_status['last_error'] = str(e)
            self.sync_status['failed_count'] += 1
            self._save_sync_status()
            return False
    
    def force_sync(self):
        """强制执行同步，不管文件是否有变化"""
        logger.info("执行强制同步")
        return self.sync_csv_to_db()
    
    def get_sync_status(self):
        """获取同步状态信息"""
        # 更新数据库记录数
        db_count = self._get_db_record_count()
        if db_count >= 0:
            self.sync_status['db_record_count'] = db_count
        
        return self.sync_status
    
    def validate_data_consistency(self):
        """验证数据一致性：按 detailUrl 集合做差集比对（而非简单比行数）。

        CSV 是单次采集快照，cases 是历史累积，二者行数本就不应相等。
        正确口径：CSV 中的每条 detailUrl 都应在 cases 中存在且内容一致。
        """
        logger.info("开始验证数据一致性（按 detailUrl 集合比对）")
        try:
            csv_data, csv_count = self._read_csv_data()
            csv_urls = {}
            for row in csv_data:
                url = (row.get('detailUrl') or '').strip()
                if url:
                    csv_urls[url] = (row.get('content') or '')

            with self._get_db_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "SELECT detailUrl, content FROM cases WHERE detailUrl IS NOT NULL AND detailUrl <> ''"
                    )
                    db_urls = {r[0]: (r[1] or '') for r in cursor.fetchall()}

            csv_set, db_set = set(csv_urls), set(db_urls)
            missing = csv_set - db_set          # CSV 有但库里没有 → 同步遗漏
            extra = len(db_set - csv_set)       # 库里有但 CSV 没有 → 历史累积，仅提示
            content_mismatch = [
                u for u in (csv_set & db_set)
                if (csv_urls[u] or '').strip() != (db_urls[u] or '').strip()
            ]

            total_csv_urls = len(csv_set)
            matched = len(csv_set) - len(missing) - len(content_mismatch)
            ratio = (matched / total_csv_urls * 100) if total_csv_urls else 100.0

            result = {
                'csv_record_count': csv_count,
                'db_record_count': len(db_urls),
                'csv_distinct_urls': total_csv_urls,
                'missing_in_db': len(missing),
                'content_mismatch': len(content_mismatch),
                'extra_in_db': extra,
                'consistency_ratio': round(ratio, 2),
                # 一致 = CSV 中的 URL 全部在库中且内容一致
                'is_consistent': len(missing) == 0 and len(content_mismatch) == 0,
                'missing_samples': list(missing)[:5],
                'mismatch_samples': list(content_mismatch)[:5],
            }
            logger.info(f"数据一致性验证结果: {result}")
            return result
        except Exception as e:
            logger.error(f"数据一致性验证失败: {e}")
            return None

# 创建全局数据同步管理器实例
data_sync_manager = DataSyncManager()

# 定义可被定时任务调用的函数
def scheduled_sync_csv_to_db():
    """用于定时任务的数据同步函数"""
    logger.info("定时任务触发数据同步 - 开始")
    try:
        result = data_sync_manager.monitor_and_sync()
        logger.info(f"定时任务触发数据同步 - 完成，结果: {result}")
        return result
    except Exception as e:
        logger.error(f"定时任务触发数据同步 - 异常: {e}")
        import traceback
        logger.error(f"异常堆栈信息: {traceback.format_exc()}")
        return False

def scheduled_validate_consistency():
    """用于定时任务的数据一致性验证函数"""
    logger.info("定时任务触发数据一致性验证")
    return data_sync_manager.validate_data_consistency()

def scheduled_validate_traffic_consistency():
    """定时任务：交通内核一致性核对（双路径 + 库内完整性）。

    懒加载 traffic 包，避免爬虫模块对交通模块产生硬依赖（松耦合）。
    """
    logger.info("定时任务触发交通数据一致性核对")
    try:
        from traffic.consistency import run_checks
        result = run_checks(use_api=False)
        if result['ok']:
            logger.info("交通一致性核对通过: %s/%s", result['passed'], result['total'])
        else:
            failed = [i['name'] for i in result['items']
                      if not i['passed'] and i['level'] == 'error']
            logger.warning("交通一致性核对失败项: %s", failed)
        return result
    except Exception as e:
        logger.error(f"交通一致性核对异常: {e}")
        import traceback
        logger.error(f"异常堆栈信息: {traceback.format_exc()}")
        return {'ok': False, 'error': str(e)}

if __name__ == "__main__":
    # 测试数据同步功能
    logger.info("测试数据同步管理器")
    
    # 执行同步
    result = scheduled_sync_csv_to_db()
    logger.info(f"同步结果: {result}")
    
    # 验证一致性
    consistency = scheduled_validate_consistency()
    logger.info(f"一致性验证结果: {consistency}")
    
    # 打印同步状态
    status = data_sync_manager.get_sync_status()
    logger.info(f"同步状态: {status}")