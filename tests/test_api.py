"""后端数据接口测试（隔离库）。"""


def test_summary(client):
    r = client.get('/data/summary')
    assert r.status_code == 200
    data = r.get_json()['data']
    for key in ('totalRecords', 'todayUpdates', 'activeSources', 'lastSyncTime'):
        assert key in data, f'summary 缺少字段 {key}'


def test_table_pagination(client, clean_cases):
    r = client.get('/tableData?page=1&page_size=5')
    assert r.status_code == 200
    data = r.get_json()['data']
    assert 'total' in data
    assert len(data['resultData']) <= 5
    assert len(data['ids']) == len(data['resultData'])


def test_table_no_pagination_backward_compat(client, clean_cases):
    """不传分页参数时应返回全部（兼容旧前端）。"""
    r = client.get('/tableData')
    assert r.status_code == 200
    assert 'resultData' in r.get_json()['data']


def test_sync_status(client):
    r = client.get('/data/sync/status')
    assert r.status_code == 200
    data = r.get_json()['data']
    assert 'status' in data and 'recent_logs' in data
    assert isinstance(data['recent_logs'], list)


def test_export_filter(client):
    """导出筛选：带 disease 参数只返回对应类型。"""
    r = client.get('/data/export?format=json')
    assert r.status_code == 200
    import json
    rows = json.loads(r.get_data(as_text=True))
    if rows:
        target = rows[0]['type']
        r2 = client.get('/data/export?format=json&disease=' + target)
        rows2 = json.loads(r2.get_data(as_text=True))
        assert all(x['type'] == target for x in rows2), '筛选结果类型不一致'


def test_rollback_creates_pre_rollback_snapshot(client, db_conn):
    """P3-4：回滚前应自动生成 pre_rollback 快照，保证可逆。"""
    import app as app_module
    # 构造一个基线版本（当前 cases 的快照）
    with db_conn.cursor() as cur:
        cur.execute('DELETE FROM data_versions')
        cur.execute('DELETE FROM cases_snapshot')
    db_conn.commit()
    with db_conn.cursor() as cur:
        vid = app_module._create_version_with_snapshot(
            db_conn, action='manual', description='测试基线版本'
        )
    db_conn.commit()

    # 执行回滚
    r = client.post('/data/versions/%d/rollback' % vid)
    assert r.status_code == 200, r.get_data(as_text=True)

    # 校验回滚前快照存在（action=pre_rollback）
    with db_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM data_versions WHERE action='pre_rollback'")
        pre_cnt = cur.fetchone()[0]
    assert pre_cnt >= 1, '回滚前应生成 pre_rollback 快照'
