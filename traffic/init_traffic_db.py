"""一键重建交通数据库：建表 + 从 CSV 全量导入。

用途：新成员 clone 仓库后，无需 SQL 备份即可独立得到一致的交通库。

用法：
    python traffic/init_traffic_db.py            # 建表 + 导入两个数据集
    python traffic/init_traffic_db.py --tables   # 只建表，不导入
    python traffic/init_traffic_db.py --verify   # 只校验当前库数据

前提：MySQL 已运行（端口 3307 或 .env 中配置），账号有建库建表权限。
"""
import argparse
import os
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from utils.db_config import get_db_connection
from traffic.sync_service import sync_service


def ensure_tables():
    conn = get_db_connection()
    try:
        sql = open(os.path.join(_PROJECT_ROOT, 'traffic', 'schema.sql'), encoding='utf-8').read()
        sql = '\n'.join(l for l in sql.splitlines() if not l.strip().startswith('--'))
        with conn.cursor() as cur:
            for stmt in [s.strip() for s in sql.split(';') if s.strip()]:
                cur.execute(stmt)
        conn.commit()
        print('✅ 交通表已就绪（4 张）')
    finally:
        conn.close()


def verify():
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            for t in ['traffic_road_risk', 'traffic_accident_sample',
                      'traffic_sync_log', 'traffic_incoming']:
                cur.execute(f'SELECT COUNT(*) FROM {t}')
                print(f'  {t}: {cur.fetchone()[0]} 行')
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tables', action='store_true', help='只建表，不导入数据')
    ap.add_argument('--verify', action='store_true', help='只校验当前库')
    args = ap.parse_args()

    if args.verify:
        verify()
        return
    ensure_tables()
    if args.tables:
        return
    for code in ['road_risk', 'accident_sample']:
        r = sync_service.full_import(code, trigger='startup')
        print(f"✅ {code}: 源 {r['source_count']} → 新增 {r['inserted']} / 更新 {r['updated']} "
              f"/ 总计 {r['total']} ({r['duration_ms']}ms)")
    print('\n=== 导入后校验 ===')
    verify()


if __name__ == '__main__':
    main()
