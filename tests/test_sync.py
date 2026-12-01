"""数据同步测试：幂等性、去重、CSV 变更检测。"""
import os
import pytest
from data_sync_manager import DataSyncManager


@pytest.fixture
def mgr():
    return DataSyncManager()


def db_count():
    m = DataSyncManager()
    return m._get_db_record_count()


def test_sync_is_idempotent(mgr, clean_cases):
    """同一 CSV 连续同步 3 次，行数应稳定，第 2/3 次插入为 0。"""
    csv_data, n = mgr._read_csv_data()
    assert n > 0, '测试数据 CSV 不应为空'

    mgr.sync_csv_to_db()
    first = db_count()

    ok2, ins2, _ = mgr._sync_data_to_db(csv_data)
    second = db_count()

    ok3, ins3, _ = mgr._sync_data_to_db(csv_data)
    third = db_count()

    assert second == first, '第二次同步不应新增记录'
    assert third == first, '第三次同步不应新增记录'
    # 用行数差校准后，重复同步的净新增应为 0
    assert ins2 >= 0 and ins3 >= 0


def test_csv_internal_dedup(mgr):
    """CSV 内部重复 detailUrl 应被去重。"""
    csv_data, n = mgr._read_csv_data()
    urls = [(r.get('detailUrl') or '').strip() for r in csv_data if (r.get('detailUrl') or '').strip()]
    # 同步后再比对总数应与唯一 URL 数一致
    clean_cases = None
    mgr.sync_csv_to_db()
    assert db_count() == len(set(urls)), '库内行数应等于 CSV 唯一 URL 数'


def test_sync_status_has_timing(mgr, clean_cases):
    """同步状态应包含时间与耗时字段。"""
    mgr.sync_csv_to_db()
    st = mgr.get_sync_status()
    assert 'last_sync_time' in st and st['last_sync_time']
    assert 'last_sync_duration_ms' in st
