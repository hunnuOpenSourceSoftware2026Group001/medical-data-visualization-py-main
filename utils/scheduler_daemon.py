"""守护进程工具：让爬虫调度器真正脱离终端常驻，并可用 PID 文件查询/停止。

背景：`start_scheduler.py --action start --daemon` 原先两个分支都走
`wait_for_termination()`，终端一关进程即死，等于没常驻。本模块提供：
  - 脱离终端的后台拉起（Windows: DETACHED_PROCESS + CREATE_NO_WINDOW）
  - PID 文件落盘（默认 logs/scheduler.pid）
  - 存活检测（Windows 用 OpenProcess + GetExitCodeProcess，避免 os.kill 的副作用）
  - 按 PID 终止

被 `spiders/start_scheduler.py` 与 `data_manager`（状态面板）复用。
"""
import os
import subprocess
import sys
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PID_FILE = os.path.join(ROOT_DIR, 'logs', 'scheduler.pid')
DEFAULT_OUT_FILE = os.path.join(ROOT_DIR, 'logs', 'scheduler.out')

_IS_WINDOWS = os.name == 'nt'
_STILL_ACTIVE = 259


def read_pid(pid_file=DEFAULT_PID_FILE):
    """读取 PID；文件不存在或内容非法返回 None。"""
    try:
        with open(pid_file, 'r', encoding='ascii') as f:
            raw = f.read().strip()
        return int(raw) if raw else None
    except (OSError, ValueError):
        return None


def write_pid(pid, pid_file=DEFAULT_PID_FILE):
    os.makedirs(os.path.dirname(pid_file), exist_ok=True)
    with open(pid_file, 'w', encoding='ascii') as f:
        f.write(str(pid))


def remove_pid(pid_file=DEFAULT_PID_FILE):
    try:
        os.remove(pid_file)
    except OSError:
        pass


def is_alive(pid):
    """判断 PID 是否仍存活（跨平台，不使用 os.kill(pid, 0)，Windows 上会误杀）。"""
    if not pid or pid <= 0:
        return False
    if _IS_WINDOWS:
        import ctypes
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == _STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def running_pid(pid_file=DEFAULT_PID_FILE):
    """返回仍在运行的调度器 PID；未运行返回 None（顺带清理失效的 PID 文件）。"""
    pid = read_pid(pid_file)
    if pid and is_alive(pid):
        return pid
    if pid:
        remove_pid(pid_file)
    return None


def status(pid_file=DEFAULT_PID_FILE, out_file=DEFAULT_OUT_FILE):
    pid = running_pid(pid_file)
    return {
        'running': pid is not None,
        'pid': pid,
        'pid_file': pid_file,
        'log_file': out_file if os.path.exists(out_file) else None,
    }


def launch_detached(argv, out_file=DEFAULT_OUT_FILE, pid_file=DEFAULT_PID_FILE,
                    cwd=ROOT_DIR, wait_seconds=3.0):
    """把 `argv` 作为脱离终端的后台进程拉起，写入 PID 文件并等待其真正就绪。

    返回 {'started': bool, 'pid': int|None, 'reason': str}。
    """
    existing = running_pid(pid_file)
    if existing:
        return {'started': False, 'pid': existing, 'reason': '调度器已在运行'}

    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    stdout = open(out_file, 'ab')
    kwargs = dict(cwd=cwd, stdin=subprocess.DEVNULL, stdout=stdout,
                  stderr=subprocess.STDOUT, close_fds=True)
    if _IS_WINDOWS:
        # DETACHED_PROCESS：不继承控制台；CREATE_NEW_PROCESS_GROUP：不被 Ctrl+C 连带
        kwargs['creationflags'] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        kwargs['start_new_session'] = True

    try:
        proc = subprocess.Popen(argv, **kwargs)
    finally:
        stdout.close()

    write_pid(proc.pid, pid_file)

    # 等待子进程真正建立（避免"刚启动就退出"被误判为常驻）
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        if proc.poll() is not None:
            remove_pid(pid_file)
            return {'started': False, 'pid': None,
                    'reason': f'子进程启动后立即退出（exit={proc.returncode}），详见 {out_file}'}
        time.sleep(0.2)

    return {'started': True, 'pid': proc.pid, 'reason': 'ok'}


def terminate(pid, timeout=10.0):
    """按 PID 终止后台调度器，等待其退出并清理 PID 文件。"""
    if not is_alive(pid):
        remove_pid()
        return {'stopped': True, 'pid': pid, 'reason': '进程已不存在'}
    if _IS_WINDOWS:
        import ctypes
        PROCESS_TERMINATE = 0x0001
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if not handle:
            return {'stopped': False, 'pid': pid, 'reason': '无权限终止该进程'}
        try:
            kernel32.TerminateProcess(handle, 0)
        finally:
            kernel32.CloseHandle(handle)
    else:
        import signal
        os.kill(pid, signal.SIGTERM)

    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_alive(pid):
            remove_pid()
            return {'stopped': True, 'pid': pid, 'reason': 'ok'}
        time.sleep(0.2)
    return {'stopped': False, 'pid': pid, 'reason': '超时仍未退出'}


def python_executable():
    """当前解释器路径（优先项目 venv，保证子进程依赖一致）。"""
    venv_py = os.path.join(ROOT_DIR, 'venv', 'Scripts', 'python.exe')
    if _IS_WINDOWS and os.path.exists(venv_py):
        return venv_py
    return sys.executable
