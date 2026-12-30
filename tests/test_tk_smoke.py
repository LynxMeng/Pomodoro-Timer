# -*- coding: utf-8 -*-
"""M3/M4 新架构 Tk 冒烟测试:真实窗口短暂显示,验证组装与关键交互。

替代旧 monolith 基线套件;覆盖原基线的全部用户可感知行为。
"""
import json
import os
import shutil
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import tkinter as tk  # noqa: E402
import pomodoro_timer as entry  # noqa: E402
from pomodoro.controller import TICK_MS, REMINDER_RESTORE_MS  # noqa: E402
from pomodoro.domain import Phase, NS_PER_SEC  # noqa: E402
from pomodoro.settings import V2_FILENAME, defaults  # noqa: E402


@pytest.fixture()
def app(tmp_path, monkeypatch):
    """隔离数据目录到 tmp_path,拦截弹窗,组装真实分层对象。"""
    monkeypatch.setattr(entry.paths, "data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(entry.paths, "app_dir", lambda: str(tmp_path / "app"))
    (tmp_path / "app").mkdir()
    root = tk.Tk()
    ctrl, view = entry.build_app(root)
    dialogs = []
    ctrl.show_completion_dialog = lambda: dialogs.append(1)
    yield ctrl, view, dialogs, tmp_path
    try:
        ctrl.close()
        root.destroy()
    except tk.TclError:
        pass


def pump(root, ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        root.update()
        time.sleep(0.01)


class TestAssembly:
    def test_public_callbacks_without_devices(self, tmp_path, monkeypatch):
        from unittest.mock import Mock

        monkeypatch.setattr(entry.paths, "data_dir", lambda: str(tmp_path))
        monkeypatch.setattr(entry.paths, "app_dir", lambda: str(tmp_path))
        monkeypatch.setattr(entry, "AudioService", Mock)
        monkeypatch.setattr(entry, "TkView", lambda *args: Mock())
        ctrl, view = entry.build_app(Mock())
        try:
            view.render.assert_called_once()
            ctrl.set_default_minutes(42)
            view.render_current()
            assert view.render.call_args.args[0].seconds == 42 * 60

            monkeypatch.setattr(ctrl.audio.tone_cache, "path_for", lambda sid: sid + ".wav")
            ctrl.config["audio"]["selection"] = "bell"
            resolve = Mock(wraps=ctrl.audio.resolve)
            monkeypatch.setattr(ctrl.audio, "resolve", resolve)
            ctrl.preview()
            resolve.assert_called_once_with("complete")
            ctrl.audio.service.play.assert_called_once_with("preview", "bell.wav")
            assert ctrl.resolve_ding_sound() == "ding.wav"
            resolve.assert_called_with("interval")
        finally:
            ctrl.close()

    def test_initial_display_follows_config(self, app):
        ctrl, view, _, _ = app
        assert view.timer_label.cget("text") == "25:00"
        assert view.time_entry.get() == "25"

    def test_configured_minutes_respected(self, tmp_path, monkeypatch):
        monkeypatch.setattr(entry.paths, "data_dir", lambda: str(tmp_path))
        monkeypatch.setattr(entry.paths, "app_dir", lambda: str(tmp_path / "app"))
        (tmp_path / "app").mkdir()
        cfg = defaults()
        cfg["timer"]["focus_minutes"] = 42
        (tmp_path / V2_FILENAME).write_text(json.dumps(cfg), encoding="utf-8")
        root = tk.Tk()
        ctrl, view = entry.build_app(root)
        try:
            assert view.timer_label.cget("text") == "42:00"
        finally:
            ctrl.close()
            root.destroy()


class TestNormalFlow:
    def test_start_pause_resume_reset(self, app):
        ctrl, view, _, _ = app
        view.time_entry.delete(0, tk.END)
        view.time_entry.insert(0, "1")
        view._start_pause()
        assert ctrl.state.phase is Phase.RUNNING
        pump(view.root, 1200)
        assert ctrl.state.display_seconds() < 60
        view._start_pause()
        assert ctrl.state.phase is Phase.PAUSED
        frozen = ctrl.state.remaining_ns
        pump(view.root, 500)
        assert ctrl.state.remaining_ns == frozen
        view._start_pause()
        assert ctrl.state.phase is Phase.RUNNING
        ctrl.reset()
        assert ctrl.state.phase is Phase.IDLE
        assert view.status_label.cget("text") == "准备就绪"

    def test_completion_counts_and_persists(self, app):
        ctrl, view, dialogs, tmp_path = app
        view.time_entry.delete(0, tk.END)
        view.time_entry.insert(0, "1")
        view._start_pause()
        ctrl.state = ctrl.state.__class__(
            **{**ctrl.state.__dict__, "deadline_ns": time.monotonic_ns() + 200_000_000})
        pump(view.root, 900)
        assert len(dialogs) == 1
        assert ctrl.config["daily"]["count"] == 1
        saved = json.loads((tmp_path / V2_FILENAME).read_text(encoding="utf-8"))
        assert saved["daily"]["count"] == 1
        assert view.count_label.cget("text") == "今日专注: 1"

    def test_reset_prevents_ghost_completion(self, app):
        ctrl, view, dialogs, _ = app
        view.time_entry.delete(0, tk.END)
        view.time_entry.insert(0, "1")
        view._start_pause()
        ctrl.state = ctrl.state.__class__(
            **{**ctrl.state.__dict__, "deadline_ns": time.monotonic_ns() + 100_000_000})
        ctrl.reset()
        pump(view.root, 600)
        assert dialogs == []
        assert ctrl.config["daily"]["count"] == 0

    def test_quick_buttons_disabled_while_running(self, app):
        ctrl, view, _, _ = app
        view.time_entry.delete(0, tk.END)
        view.time_entry.insert(0, "1")
        view._start_pause()
        assert all(str(b.cget("state")) == "disabled" for b in view.quick_buttons)
        view._quick(45)
        assert view.time_entry.get() == "1"
        ctrl.reset()
        assert all(str(b.cget("state")) == "normal" for b in view.quick_buttons)

    def test_space_guarded_in_entry(self, app):
        ctrl, view, _, _ = app
        view.time_entry.delete(0, tk.END)
        view.time_entry.insert(0, "1")
        view._start_pause()
        ev = tk.Event()
        ev.widget = view.time_entry
        view._on_space(ev)
        assert ctrl.state.phase is Phase.RUNNING
        ev.widget = view.root
        view._on_space(ev)
        assert ctrl.state.phase is Phase.PAUSED

    def test_quick_then_reset_keeps_display_and_entry_agree(self, app):
        # 回归:快捷 45 分后重置,大显示不得跳回配置默认 25:00
        ctrl, view, _, _ = app
        view._quick(45)
        ctrl.reset()
        assert view.timer_label.cget("text") == "45:00"
        assert view.time_entry.get() == "45"


class TestSoundPath:
    def test_same_name_in_cwd_not_played(self, app, tmp_path, monkeypatch):
        ctrl, view, _, _ = app
        music = tmp_path / "music"
        music.mkdir()
        real = music / "notify.wav"
        # 生成一个真实 WAV 作为"用户选择的文件"
        from pomodoro.tones import ToneCache
        ToneCache(str(music)).path_for("bell")
        shutil.move(str(music / "bell.wav"), str(real))
        cwd = tmp_path / "cwd"
        cwd.mkdir()
        ToneCache(str(cwd)).path_for("ding")
        shutil.move(str(cwd / "ding.wav"), str(cwd / "notify.wav"))
        monkeypatch.chdir(cwd)

        ctrl.config["audio"]["selection"] = "custom"
        ctrl.config["audio"]["custom_path"] = str(real)
        resolved = ctrl.resolve_end_sound()
        assert os.path.abspath(resolved) == os.path.abspath(str(real))

    def test_missing_custom_keeps_path(self, app, tmp_path):
        ctrl, view, _, _ = app
        gone = str(tmp_path / "gone.wav")
        ctrl.config["audio"]["selection"] = "custom"
        ctrl.config["audio"]["custom_path"] = gone
        resolved = ctrl.resolve_end_sound()
        assert resolved and os.path.exists(resolved)
        assert ctrl.config["audio"]["custom_path"] == gone


class TestIntervalReminder:
    def test_reminder_status_and_restore(self, app, monkeypatch):
        ctrl, view, _, _ = app
        # 逐次触发调度回调，避免慢机器上的一次 update() 同时处理提醒和恢复。
        now_ns = 0
        pending = {}

        def schedule(ms, callback):
            pending[ms] = callback

        monkeypatch.setattr(ctrl.clock, "now_ns", lambda: now_ns)
        monkeypatch.setattr(ctrl.scheduler, "schedule", schedule)
        monkeypatch.setattr(ctrl.audio, "play", lambda kind, path: None)

        view.interval_entry.delete(0, tk.END)
        view.interval_entry.insert(0, "1")
        view.time_entry.delete(0, tk.END)
        view.time_entry.insert(0, "5")
        view._start_pause()
        assert view.status_label.cget("text") == "计时中..."

        now_ns = 60 * NS_PER_SEC
        pending.pop(TICK_MS)()
        assert "已专注 1 分钟" in view.status_label.cget("text")

        now_ns += REMINDER_RESTORE_MS * 1_000_000
        pending.pop(REMINDER_RESTORE_MS)()
        assert view.status_label.cget("text") == "计时中..."