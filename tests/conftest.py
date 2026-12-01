"""pytest 全局 fixtures：强制使用隔离测试库 medicalinfo_test，绝不污染生产库。"""
import os
import sys

# 关键：必须在导入任何业务模块之前设置 DB_NAME
os.environ['DB_NAME'] = os.getenv('TEST_DB_NAME', 'medicalinfo_test')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
SPIDERS = os.path.join(ROOT, 'spiders')
if SPIDERS not in sys.path:
    sys.path.insert(0, SPIDERS)

import pytest
import pymysql
from utils.db_config import get_db_config


@pytest.fixture(scope='session')
def db_config():
    return get_db_config()


@pytest.fixture(scope='function')
def db_conn(db_config):
    """每个测试新建连接，结束后关闭。"""
    conn = pymysql.connect(**db_config)
    yield conn
    conn.close()


@pytest.fixture(scope='function')
def clean_cases(db_conn):
    """每个测试前清空 cases / sync_log，保证用例隔离。"""
    with db_conn.cursor() as cur:
        cur.execute('DELETE FROM cases')
        cur.execute('DELETE FROM sync_log')
    db_conn.commit()
    yield
    with db_conn.cursor() as cur:
        cur.execute('DELETE FROM cases')
        cur.execute('DELETE FROM sync_log')
    db_conn.commit()


@pytest.fixture(scope='session')
def client():
    """Flask test client（app 导入时已使用测试库）。"""
    import app as app_module
    app_module.app.config['TESTING'] = True
    with app_module.app.test_client() as c:
        yield c
