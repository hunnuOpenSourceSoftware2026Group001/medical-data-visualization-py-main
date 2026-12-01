"""统一数据管理层测试：注册表 / 查询 / 聚合状态 / 导入 / 快照回滚。

使用 conftest 的隔离测试库，不触碰生产库。
"""
import io
import pytest
import pandas as pd

from data_manager.registry import get_spec, all_specs
from data_manager.service import service


@pytest.fixture(scope='module', autouse=True)
def setup_tables():
    """为测试库建交通表（复用 schema.sql）。"""
    import os, sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    from utils.db_config import get_db_connection
    schema = open(os.path.join(root, 'traffic', 'schema.sql'), encoding='utf-8').read()
    schema = '\n'.join(l for l in schema.splitlines() if not l.strip().startswith('--'))
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            for stmt in [s.strip() for s in schema.split(';') if s.strip()]:
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()


def test_registry_covers_both_sources():
    specs = all_specs()
    codes = {s.code for s in specs}
    assert {'cases', 'road_risk', 'accident_sample'} <= codes
    assert get_spec('cases').source == 'crawler'
    assert get_spec('road_risk').source == 'traffic_realtime'
    assert get_spec('road_risk').traffic_code == 'road_risk'


def test_query_filter_and_pagination():
    result = service.query('road_risk', {'weather': 'clear'}, page=1, size=5)
    assert result['page'] == 1 and result['page_size'] == 5
    assert len(result['list']) <= 5
    for row in result['list']:
        assert row['weather'] == 'clear'


def test_query_rejects_unknown_dataset():
    with pytest.raises(ValueError):
        service.query('not_exist', {}, 1, 10)


def test_import_frame_uses_same_cleaning_rules():
    """上传导入与全量导入共用清洗规则：重复行去重、risk 裁剪到 [0,1]。"""
    df = pd.DataFrame([
        {'road_type': 'urban', 'num_lanes': 2, 'curvature': 0.5, 'speed_limit': 40,
         'lighting': 'daylight', 'weather': 'clear', 'road_signs_present': True,
         'public_road': True, 'time_of_day': 'morning', 'holiday': False,
         'school_season': False, 'num_reported_accidents': 1, 'accident_risk': 0.6},
        {'road_type': 'urban', 'num_lanes': 2, 'curvature': 0.5, 'speed_limit': 40,
         'lighting': 'daylight', 'weather': 'clear', 'road_signs_present': True,
         'public_road': True, 'time_of_day': 'morning', 'holiday': False,
         'school_season': False, 'num_reported_accidents': 1, 'accident_risk': 0.6},
    ])
    r = service.import_file('road_risk', df, source='pytest')
    assert r['status'] == 'success'
    assert r['source_count'] == 2
    assert r['valid_count'] == 1  # 完全重复行被去重
    assert r['dropped'] == 1


def test_snapshot_and_rollback_reversible():
    """快照→回滚可逆：回滚前自动留快照。"""
    r = service.import_file('accident_sample', pd.DataFrame([
        {'Weather': 'CLEAR', 'Road_Type': 'highway', 'Time_of_Day': 'day',
         'Traffic_Density': 1, 'Speed_Limit': 60, 'Number_of_Vehicles': 2,
         'Driver_Alcohol': 0, 'Accident_Severity': 'minor', 'Road_Condition': 'dry',
         'Vehicle_Type': 'car', 'Driver_Age': 35, 'Driver_Experience': 10,
         'Road_Light_Condition': 'daylight', 'Accident': 0},
    ]), source='pytest')
    assert r['status'] == 'success'

    snap = service.snapshot('accident_sample')
    assert snap['snapshot_table'].startswith('traffic_accident_sample_snap_')
    from utils.db_config import get_db_connection
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM traffic_accident_sample')
            before = cur.fetchone()[0]
            cur.execute('DELETE FROM traffic_accident_sample')
            conn.commit()
        rb = service.rollback('accident_sample', snap['snapshot_table'])
        assert rb['before'] == 0 and rb['after'] == before
    finally:
        conn.close()
        # 清理测试快照表
        conn2 = get_db_connection()
        with conn2.cursor() as cur:
            cur.execute("SHOW TABLES LIKE 'traffic_accident_sample_%rollback_%'")
            for (t,) in cur.fetchall():
                cur.execute(f'DROP TABLE `{t}`')
            cur.execute(f"DROP TABLE IF EXISTS `{snap['snapshot_table']}`")
        conn2.commit(); conn2.close()


def test_aggregate_status_has_both_sources():
    st = service.aggregate_status()
    assert 'cases' in st['counts']
    assert 'traffic_road_risk' in st['counts']
    assert 'logs' in st['crawler']
    assert 'logs' in st['traffic_realtime']
    assert 'scheduler_running' in st['traffic_realtime']
