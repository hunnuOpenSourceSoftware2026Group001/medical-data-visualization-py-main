"""交通内核数据一致性核对（成员2 / 任务③ 的落地实现）。

与 `docs/traffic/04_接口规范与联调报告.md` 2.3 的核对口径保持一致：
用**两条独立路径**核对同一事实，再补一层库内完整性检查。

  - 路径 A：`GET /traffic/stats`      → roadRiskTotal / sampleTotal / riskLevels
  - 路径 B：`GET /traffic/sync/status` → road_risk_total / accident_sample_total / pending

用法::

    python -m traffic.consistency             # HTTP 双路径 + 库内完整性（默认）
    python -m traffic.consistency --sql-only  # 只做库内检查，不启动 Flask
    python -m traffic.consistency --json      # 输出 JSON，便于被其他脚本消费

退出码：0 = 全部通过（warning 不影响），1 = 存在 error 级失败项。
"""
import argparse
import json
import sys
from datetime import datetime

from utils.db_config import get_db_connection

LOW_THRESHOLD = 0.3
HIGH_THRESHOLD = 0.7

# 医疗侧同步日志表可能不存在（未初始化爬虫链路时），统一用异常兜底
_MEDICAL_TABLE_HINT = 'sync_log'


def _item(name, expected, actual, passed, level='error', detail=''):
    return {
        'name': name,
        'expected': expected,
        'actual': actual,
        'passed': bool(passed),
        'level': level,
        'detail': detail,
    }


def _api_client():
    """最小 Flask 应用：只注册交通蓝图，避免导入 app.py 触发 AI 引擎与调度器。"""
    from flask import Flask
    from traffic.api import traffic_bp

    app = Flask(__name__)
    app.register_blueprint(traffic_bp)
    return app.test_client()


def sql_checks(conn=None):
    """库内完整性检查（纯 SQL，不依赖 HTTP 与应用上下文）。"""
    own_conn = conn is None
    conn = conn or get_db_connection()
    items = []
    try:
        with conn.cursor() as cur:
            # 1) 幂等键唯一：record_key 是 upsert 的唯一依据，重复即意味着幂等被破坏
            for table, label in (('traffic_road_risk', '道路风险'),
                                 ('traffic_accident_sample', '事故样本')):
                cur.execute(f'SELECT COUNT(*), COUNT(DISTINCT record_key) FROM `{table}`')
                total, distinct = cur.fetchone()
                items.append(_item(
                    f'{label}表 record_key 唯一',
                    expected=f'total == distinct ({total})',
                    actual=f'{total} / {distinct}',
                    passed=total == distinct,
                    detail='幂等键重复会导致 upsert 覆盖异常、统计口径漂移',
                ))

            # 2) 风险区间：accident_risk 必须落在 [0,1]
            cur.execute(
                'SELECT COUNT(*) FROM traffic_road_risk '
                'WHERE accident_risk < 0 OR accident_risk > 1')
            out_of_range = cur.fetchone()[0]
            items.append(_item(
                '风险值区间 [0,1]',
                expected='0 条越界',
                actual=f'{out_of_range} 条越界',
                passed=out_of_range == 0,
            ))

            # 3) 风险分档合计 = 总数（前端饼图/柱状图口径）
            cur.execute(f"""
                SELECT
                    SUM(CASE WHEN accident_risk < {LOW_THRESHOLD} THEN 1 ELSE 0 END),
                    SUM(CASE WHEN accident_risk >= {LOW_THRESHOLD}
                              AND accident_risk < {HIGH_THRESHOLD} THEN 1 ELSE 0 END),
                    SUM(CASE WHEN accident_risk >= {HIGH_THRESHOLD} THEN 1 ELSE 0 END),
                    COUNT(*)
                FROM traffic_road_risk
            """)
            low, mid, high, total = cur.fetchone()
            low, mid, high = int(low or 0), int(mid or 0), int(high or 0)
            items.append(_item(
                '风险三档合计 = 总条数',
                expected=total,
                actual=f'低{low} + 中{mid} + 高{high} = {low + mid + high}',
                passed=(low + mid + high) == total,
                detail='与 /traffic/stats.riskLevels 同口径',
            ))

            # 4) 事故样本标签合法：0/1 或 NULL（label_missing）
            cur.execute(
                'SELECT COUNT(*) FROM traffic_accident_sample '
                'WHERE accident IS NOT NULL AND accident NOT IN (0, 1)')
            bad_label = cur.fetchone()[0]
            items.append(_item(
                '事故样本标签 ∈ {0,1}',
                expected='0 条非法标签',
                actual=f'{bad_label} 条非法标签',
                passed=bad_label == 0,
            ))

            # 5) 实时队列表闭环：pending + applied + failed == 总条数
            cur.execute("""
                SELECT
                    SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN status = 'applied' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END),
                    COUNT(*)
                FROM traffic_incoming
            """)
            pending, applied, failed, q_total = cur.fetchone()
            pending, applied, failed = int(pending or 0), int(applied or 0), int(failed or 0)
            items.append(_item(
                '队列表状态闭环',
                expected=q_total,
                actual=f'pending{pending} + applied{applied} + failed{failed} = '
                       f'{pending + applied + failed}',
                passed=(pending + applied + failed) == q_total,
            ))

            # 6) 最近一次同步日志不应是 failed（warn：可能是历史失败后已修复）
            cur.execute(
                'SELECT batch_id, status, failed FROM traffic_sync_log '
                'ORDER BY id DESC LIMIT 1')
            last = cur.fetchone()
            if last:
                items.append(_item(
                    '最近一次同步日志状态',
                    expected='success',
                    actual=f'{last[0]} → {last[1]}（failed={last[2]}）',
                    passed=(last[1] != 'failed'),
                    level='warn',
                ))
            else:
                items.append(_item(
                    '最近一次同步日志状态',
                    expected='至少 1 条日志',
                    actual='无日志',
                    passed=False,
                    level='warn',
                    detail='尚未执行过全量导入或增量消费',
                ))
    finally:
        if own_conn:
            conn.close()
    return items


def api_checks():
    """HTTP 双路径核对：/traffic/stats 与 /traffic/sync/status 必须指向同一事实。"""
    client = _api_client()
    stats_resp = client.get('/traffic/stats')
    status_resp = client.get('/traffic/sync/status')
    stats = (stats_resp.get_json() or {}).get('data') or {}
    status = (status_resp.get_json() or {}).get('data') or {}

    return [
        _item(
            'stats.roadRiskTotal == sync.road_risk_total',
            expected=status.get('road_risk_total'),
            actual=stats.get('roadRiskTotal'),
            passed=stats.get('roadRiskTotal') == status.get('road_risk_total'),
            detail='两条独立 SQL 路径核对道路风险总条数',
        ),
        _item(
            'stats.sampleTotal == sync.accident_sample_total',
            expected=status.get('accident_sample_total'),
            actual=stats.get('sampleTotal'),
            passed=stats.get('sampleTotal') == status.get('accident_sample_total'),
            detail='两条独立 SQL 路径核对事故样本总条数',
        ),
        _item(
            'stats.riskLevels 合计 == stats.roadRiskTotal',
            expected=stats.get('roadRiskTotal'),
            actual=sum(int(x.get('value', 0)) for x in (stats.get('riskLevels') or [])),
            passed=sum(int(x.get('value', 0))
                       for x in (stats.get('riskLevels') or [])) == stats.get('roadRiskTotal'),
            detail='前端饼图分档与总数一致',
        ),
    ]


def run_checks(use_api=True, conn=None):
    """执行全部核对，返回结构化结果。"""
    items = api_checks() if use_api else []
    items += sql_checks(conn=conn)

    errors = [i for i in items if not i['passed'] and i['level'] == 'error']
    warnings = [i for i in items if not i['passed'] and i['level'] == 'warn']
    return {
        'ok': not errors,
        'total': len(items),
        'passed': sum(1 for i in items if i['passed']),
        'failed': len(errors),
        'warnings': len(warnings),
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'items': items,
    }


def format_report(result):
    lines = [
        f"交通数据一致性核对（{result['checked_at']}）",
        f"通过 {result['passed']}/{result['total']}，失败 {result['failed']}，"
        f"警告 {result['warnings']}",
        '',
    ]
    for i in result['items']:
        flag = 'PASS' if i['passed'] else ('WARN' if i['level'] == 'warn' else 'FAIL')
        lines.append(f"[{flag}] {i['name']}")
        lines.append(f"       期望: {i['expected']}   实际: {i['actual']}")
        if i['detail'] and not i['passed']:
            lines.append(f"       说明: {i['detail']}")
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='交通内核数据一致性核对')
    parser.add_argument('--sql-only', action='store_true', help='只做库内检查，不走 HTTP')
    parser.add_argument('--json', action='store_true', help='以 JSON 输出')
    args = parser.parse_args(argv)

    result = run_checks(use_api=not args.sql_only)
    print(json.dumps(result, ensure_ascii=False, indent=2)
          if args.json else format_report(result))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
