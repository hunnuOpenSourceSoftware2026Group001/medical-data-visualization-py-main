"""交通内核模块测试：数据清洗、幂等导入、实时增量链路。"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from traffic.processor import RoadRiskProcessor, AccidentSampleProcessor
from traffic.sync_service import sync_service
from utils.db_config import get_db_connection


@pytest.fixture(scope='module', autouse=True)
def _ensure_traffic_tables():
    """测试库首次运行时按同一份 schema 建交通表，保证自包含。"""
    conn = get_db_connection()
    try:
        sql = open(os.path.join(ROOT, 'traffic', 'schema.sql'), encoding='utf-8').read()
        sql = '\n'.join(l for l in sql.splitlines() if not l.strip().startswith('--'))
        with conn.cursor() as cur:
            for stmt in [s.strip() for s in sql.split(';') if s.strip()]:
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()


def test_processor_road_risk():
    p = RoadRiskProcessor()
    rows = p.process()
    assert p.stats['source_count'] == 100000
    assert p.stats['valid_count'] == 99972  # 去掉 28 条完全重复
    assert len({r['record_key'] for r in rows}) == len(rows)
    assert all(0 <= r['accident_risk'] <= 1 for r in rows[:100])


def test_processor_accident_sample():
    p = AccidentSampleProcessor()
    rows = p.process()
    assert p.stats['source_count'] == 840
    # 保留标签有效记录，特征缺失标记为 partial
    assert p.stats['valid_count'] == len(rows)
    assert all(r['accident'] in (0, 1) for r in rows)
    assert any(r['data_quality'] == 'partial' for r in rows)


def test_db_tables_created():
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES LIKE 'traffic_%'")
            tables = {r[0] for r in cur.fetchall()}
        assert {'traffic_road_risk', 'traffic_accident_sample',
                'traffic_sync_log', 'traffic_incoming'} <= tables
    finally:
        conn.close()


def test_full_import_idempotent():
    # 首次导入（测试库可能为空）
    sync_service.full_import('road_risk', trigger='manual')
    before = sync_service.status()['road_risk_total']
    # 第二次导入必须幂等
    r = sync_service.full_import('road_risk', trigger='manual')
    assert r['status'] == 'success'
    assert r['inserted'] == 0  # 幂等：第二次不新增
    assert r['total'] == before


def test_realtime_push_and_consume():
    record = {'road_type': 'urban', 'num_lanes': 2, 'curvature': 0.77,
              'speed_limit': 45, 'lighting': 'night', 'weather': 'clear',
              'road_signs_present': True, 'public_road': True,
              'time_of_day': 'morning', 'holiday': False, 'school_season': True,
              'num_reported_accidents': 2, 'accident_risk': 0.88}
    pushed = sync_service.push_incoming('road_risk', record)
    assert pushed['status'] == 'queued'
    result = sync_service.consume_incoming(trigger='manual')
    assert result['applied'] >= 1
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT accident_risk FROM traffic_road_risk WHERE record_key=%s',
                        (pushed['record_key'],))
            row = cur.fetchone()
        assert row is not None and float(row[0]) == pytest.approx(0.88)
    finally:
        conn.close()


def test_original_medical_data_untouched():
    """关键回归：交通改造不得改动原医疗 cases 表结构。"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute('SHOW COLUMNS FROM cases')
            cols = {r[0] for r in cur.fetchall()}
        assert {'id', 'type', 'gender', 'age', 'content', 'detailUrl'} <= cols
        assert all(not c.startswith('traffic_') for c in cols)
    finally:
        conn.close()


def test_stats_lighting_and_risk_levels(client, db_conn):
    """成员3 需求：/traffic/stats 返回 byLighting 与 riskLevels，结果须与库内聚合一致。"""
    resp = client.get('/traffic/stats')
    assert resp.status_code == 200
    data = resp.get_json()['data']

    # 字段存在且与 byWeather 同构
    for key in ('byWeather', 'byRoadType', 'byLighting'):
        assert key in data and isinstance(data[key], list)
        if data[key]:
            assert set(data[key][0].keys()) == {'name', 'value'}

    with db_conn.cursor() as cur:
        cur.execute('SELECT COUNT(*) FROM traffic_road_risk')
        total = cur.fetchone()[0]
        cur.execute('SELECT lighting, ROUND(AVG(accident_risk),4) c FROM traffic_road_risk '
                    'GROUP BY lighting ORDER BY c DESC')
        expect_lighting = [{'name': r[0], 'value': float(r[1])} for r in cur.fetchall()]
        cur.execute("SELECT CASE WHEN accident_risk<0.3 THEN '低' "
                    "WHEN accident_risk<0.7 THEN '中' ELSE '高' END lvl, COUNT(*) "
                    "FROM traffic_road_risk GROUP BY lvl")
        expect_levels = {r[0]: int(r[1]) for r in cur.fetchall()}

    assert data['roadRiskTotal'] == total
    assert data['byLighting'] == expect_lighting

    got = {x['name']: x['value'] for x in data['riskLevels']}
    assert got == expect_levels
    assert sum(got.values()) == total          # 三档合计恒等于总数
    if got:
        assert [x['name'] for x in data['riskLevels']] == ['低', '中', '高']  # 固定顺序
