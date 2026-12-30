"""
番茄钟应用 (Pomodoro Timer)
=========================
兼容入口:设置 DPI、创建窗口、组装分层对象、启动主循环。

架构(方案第3节):
- pomodoro/domain.py     纯计时状态机(可无窗口/声卡测试)
- pomodoro/controller.py 命令串行化、完成结算、每日计数
- pomodoro/tk_view.py    Tk 视图(控件/输入/快捷键/渲染/弹窗)
- pomodoro/settings.py   v2 设置 + v1 兼容迁移 + 原子保存
- pomodoro/audio.py      单线程音频服务(优先级队列/降级/安全关闭)
- pomodoro/tones.py      WAV 合成与缓存(按需生成/损坏重建)

运行方式不变:python pomodoro_timer.py 或打包后的 PomodoroTimer.exe
"""

import os
import sys
import time
from datetime import date
from typing import Optional

import tkinter as tk

from pomodoro import paths
from pomodoro.settings import SettingsStore
from pomodoro.tones import ToneCache, DISPLAY_NAMES
from pomodoro.audio import AudioService
from pomodoro.controller import Controller
from pomodoro.tk_scheduler import TkScheduler
from pomodoro.tk_view import TkView


class SystemClock:
    def now_ns(self) -> int:
        return time.monotonic_ns()

    def today_iso(self) -> str:
        return date.today().isoformat()


class AudioPort:
    """把 AudioService 适配成 ports.Audio,并解析铃声路径"""

    def __init__(self, service: AudioService, tone_cache: ToneCache, config: dict):
        self.service = service
        self.tone_cache = tone_cache
        self.config = config

    @property
    def backend(self):
        return self.service.backend

    def resolve(self, kind: str) -> Optional[str]:
        """间隔提醒固定用 ding,完成和试听使用当前配置的铃声。"""
        if kind == "interval":
            return self.tone_cache.path_for("ding")
        sel = self.config["audio"]["selection"]
        if sel == "custom":
            path = self.config["audio"]["custom_path"]
            if path and os.path.exists(path):
                return path
            return self.tone_cache.path_for("alarm")
        return self.tone_cache.path_for(sel)

    _resolve = resolve  # 兼容旧入口

    def play(self, kind, path=None):
        self.service.play(kind, path if path is not None else self.resolve(kind))

    def shutdown(self):
        self.service.shutdown()


_AudioPort = AudioPort  # 兼容旧入口


def _setup_dpi():
    """DPI 感知必须在创建 Tk 窗口之前设置"""
    if sys.platform != "win32":
        return
    try:
        from ctypes import windll, c_void_p, c_bool
        ok = False
        try:
            set_ctx = windll.user32.SetProcessDpiAwarenessContext
            set_ctx.argtypes = [c_void_p]
            set_ctx.restype = c_bool
            ok = bool(set_ctx(c_void_p(-4)))
        except (AttributeError, OSError):
            ok = False
        if not ok:
            windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _acquire_single_instance():
    """系统级互斥:第二实例提示后退出(方案第5节第4条)"""
    if sys.platform != "win32":
        return True, None
    try:
        from ctypes import windll
        mutex = windll.kernel32.CreateMutexW(None, False, "PomodoroTimer_SingleInstance")
        already = windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
        return not already, mutex
    except Exception:
        return True, None


def build_app(root):
    """组装对象并返回 (controller, view);供入口与冒烟测试共用"""
    data_dir = paths.data_dir()
    legacy = os.path.join(paths.app_dir(), "pomodoro_config.json")
    store = SettingsStore(data_dir, legacy_path=legacy)
    config = store.load()

    sounds_dir = os.path.join(data_dir, "sounds") if data_dir else ""
    tone_cache = ToneCache(sounds_dir)
    audio_service = AudioService()
    audio_port = AudioPort(audio_service, tone_cache, config)

    scheduler = TkScheduler(root)
    holder = {}

    def render(vm):
        view = holder.get("view")
        if view is not None:
            view.render(vm)

    def dialog():
        holder["view"].show_completion_dialog()

    ctrl = Controller(
        clock=SystemClock(),
        scheduler=scheduler,
        settings=store,
        audio=audio_port,
        render=render,
        show_completion_dialog=dialog,
        resolve_end_sound=lambda: audio_port.resolve("complete"),
        resolve_ding_sound=lambda: audio_port.resolve("interval"),
    )
    # 单一权威配置对象:控制器加载后的 config 供音频端口与视图共享,
    # 避免多次 load() 产生副本导致选择/路径修改互相不可见
    audio_port.config = ctrl.config
    view = TkView(root, ctrl, ctrl.config, tone_cache.list_sounds())
    holder["view"] = view
    view.render_current = ctrl.refresh
    ctrl.refresh()
    return ctrl, view


def main():
    _setup_dpi()

    first, mutex = _acquire_single_instance()
    if not first:
        try:
            import tkinter.messagebox as mb
            r = tk.Tk()
            r.withdraw()
            mb.showinfo("番茄钟", "番茄钟已在运行中。")
            r.destroy()
        except Exception:
            pass
        return

    root = tk.Tk()
    try:
        dpi = root.winfo_fpixels("1i")
        if dpi > 0:
            root.tk.call("tk", "scaling", dpi / 72.0)
    except Exception:
        pass

    ctrl, view = build_app(root)
    portable_at_start = paths.is_portable()

    def on_closing():
        ctrl.close()
        # 回退兼容导出只对启动时已是便携模式的用户执行:
        # 否则导出创建的 pomodoro_config.json 会成为下次启动的便携标记,
        # 让全新安装静默从用户目录搬到程序目录。
        try:
            if portable_at_start:
                ctrl.settings.export_legacy(ctrl.config)
        except Exception:
            pass
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()


if __name__ == "__main__":
    main()