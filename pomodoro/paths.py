# -*- coding: utf-8 -*-
"""目录解析(方案第5节):程序目录 / 用户数据目录 / 可写性探测。

M4 起默认使用当前用户的 PomodoroTimer 目录;程序目录存在旧配置或
显式便携标记(pomodoro_portable.flag)时沿用程序目录(便携模式)。
"""
import os
import sys
import tempfile

APP_NAME = "PomodoroTimer"
PORTABLE_FLAG = "pomodoro_portable.flag"


def app_dir() -> str:
    """程序目录:打包后为 exe 所在目录,源码运行时为包的上层目录"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def user_data_dir() -> str:
    """当前用户数据目录:%LOCALAPPDATA%\\PomodoroTimer(不可用时退 ~)"""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME)


def dir_writable(directory: str) -> bool:
    """实际写临时文件探测可写性(os.access 在 Windows ACL 下不可靠)"""
    try:
        os.makedirs(directory, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix=".write_test_", dir=directory):
            pass
        return True
    except OSError:
        return False


def is_portable() -> bool:
    """便携模式:程序目录有显式标记文件,或已有旧版配置文件"""
    d = app_dir()
    return (os.path.exists(os.path.join(d, PORTABLE_FLAG))
            or os.path.exists(os.path.join(d, "pomodoro_config.json")))


def data_dir() -> str:
    """设置与缓存的落盘目录:便携模式用程序目录,否则用户目录;
    目标不可写时回退另一处,两处都不可写返回空串(会话内默认设置)。"""
    preferred = app_dir() if is_portable() else user_data_dir()
    fallback = user_data_dir() if preferred == app_dir() else app_dir()
    if dir_writable(preferred):
        return preferred
    if dir_writable(fallback):
        return fallback
    return ""
