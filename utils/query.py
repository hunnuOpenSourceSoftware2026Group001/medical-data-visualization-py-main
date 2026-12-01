from pymysql import connect
from utils.db_config import get_db_config

_DB_CONFIG = get_db_config()


def querys(sql, params, type='no_select'):
    """执行 SQL 查询。

    每次调用新建连接并在 finally 中关闭，避免多线程共享全局 conn/cursor
    导致的 "Packet sequence number wrong" / InterfaceError 并发错误。
    SQL 语句与返回格式与原实现保持一致，调用方无需改动。
    """
    params = tuple(params)
    conn = None
    cursor = None
    try:
        conn = connect(**_DB_CONFIG)
        cursor = conn.cursor()
        cursor.execute(sql, params)
        if type != 'no_select':
            data_list = cursor.fetchall()
            conn.commit()
            return data_list
        else:
            conn.commit()
            return '执行成功'
    finally:
        try:
            if cursor:
                cursor.close()
        except Exception:
            pass
        try:
            if conn:
                conn.close()
        except Exception:
            pass
