"""守护进程工具测试：PID 文件读写、存活检测、失效清理。

不真正拉起后台任务，只验证工具函数本身（避免测试机残留常驻进程）。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from utils.scheduler_daemon import (is_alive, read_pid, remove_pid, running_pid,
                                    status, write_pid)


def test_read_pid_missing_file(tmp_path):
    assert read_pid(str(tmp_path / 'nope.pid')) is None


def test_pid_roundtrip_and_stale_cleanup(tmp_path):
    pid_file = str(tmp_path / 'scheduler.pid')
    write_pid(999999, pid_file)          # 不存在的 PID
    assert read_pid(pid_file) == 999999
    assert is_alive(999999) is False
    # 失效 PID 应被 running_pid 清理，避免误导"常驻中"
    assert running_pid(pid_file) is None
    assert not os.path.exists(pid_file)


def test_current_process_is_alive(tmp_path):
    pid_file = str(tmp_path / 'scheduler.pid')
    write_pid(os.getpid(), pid_file)
    assert is_alive(os.getpid()) is True
    assert running_pid(pid_file) == os.getpid()
    st = status(pid_file=pid_file, out_file=str(tmp_path / 'out.log'))
    assert st['running'] is True and st['pid'] == os.getpid()
    remove_pid(pid_file)
    assert not os.path.exists(pid_file)
