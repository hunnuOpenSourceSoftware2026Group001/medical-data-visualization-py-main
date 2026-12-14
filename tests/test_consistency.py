"""数据一致性核对测试：双路径比对 + 库内完整性 + 统一数据管理接口。

对应成员2 任务③「定时采集与数据一致性检查」的自动化守护，
与 docs/traffic/04_接口规范与联调报告.md 2.3 的核对口径一致。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from traffic.consistency import run_checks, sql_checks
from utils.db_config import get_db_connection


@pytest.fixture(scope='module', autouse=True)
def _ensure_traffic_tables():
    """与 test_traffic 一致：按同一份 schema 建表，保证本文件可独立运行。"""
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


def test_sql_checks_all_error_items_pass(db_conn):
    """库内完整性：幂等键唯一、风险区间、分档合计、标签合法、队列闭环。"""
    items = sql_checks(conn=db_conn)
    errors = [i for i in items if not i['passed'] and i['level'] == 'error']
    assert errors == [], f'存在失败项: {[(i["name"], i["actual"]) for i in errors]}'
    names = {i['name'] for i in items}
    assert '风险三档合计 = 总条数' in names
    assert '道路风险表 record_key 唯一' in names


def test_double_path_stats_vs_status(db_conn):
    """两条独立路径核对同一事实：/traffic/stats 与 /traffic/sync/status。"""
    result = run_checks(use_api=True, conn=db_conn)
    path_items = {i['name']: i for i in result['items'] if '==' in i['name']}
    assert path_items, '缺少双路径核对项'
    for item in path_items.values():
        assert item['passed'], f'{item["name"]} 不一致：期望 {item["expected"]}，实际 {item["actual"]}'
    assert result['ok'] is True


def test_consistency_endpoint(client):
    """/data/manage/consistency 返回交通 + 医疗两段核对结果。"""
    resp = client.get('/data/manage/consistency')
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['code'] == 200
    data = body['data']
    assert set(data) >= {'ok', 'traffic', 'medical', 'checked_at'}
    assert data['traffic']['total'] >= 5
    assert data['medical']['total'] >= 1


def test_status_exposes_last_sync_at(client):
    """前端展示「数据同步时间」所需字段由后端直接提供。"""
    data = client.get('/traffic/sync/status').get_json()['data']
    for key in ('last_sync_at', 'last_batch_id', 'last_trigger'):
        assert key in data
