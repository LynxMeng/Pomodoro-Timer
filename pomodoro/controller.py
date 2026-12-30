# -*- coding: utf-8 -*-
"""应用控制器(方案第3/4.3节)。

- 只在主线程接收命令;命令串行化处理
- 拥有每日计数、设置提交、完成结算编排
- 通过回调代号 + 会话 ID 使旧调度回调失效
- 不导入 Tk/pygame;视图通过 render 回调接收视图模型
"""
from dataclasses import dataclass
from typing import Callable, Optional

from .domain import (
    Command, CommandType, Phase, TimerState, transition, set_interval_enabled,
    Started, DisplayChanged, IntervalReminder, Paused, Resumed, Completed, Reset,
)
from .ports import Clock, Scheduler, SettingsStore, Audio
from .settings import defaults as _config_defaults

TICK_MS = 200
REMINDER_RESTORE_MS = 1500
ROLLOVER_CHECK_MS = 60_000


@dataclass(frozen=True)
class ViewModel:
    phase: Phase
    seconds: int
    progress: float
    status: str            # 'ready' | 'running' | 'paused' | 'completed' | 'reminder'
    reminder_minutes: int = 0
    daily_count: int = 0
    save_failed: bool = False


class Controller:
    def __init__(self, clock: Clock, scheduler: Scheduler,
                 settings: SettingsStore, audio: Audio,
                 render: Callable[[ViewModel], None],
                 show_completion_dialog: Callable[[], None],
                 resolve_end_sound: Callable[[], Optional[str]],
                 resolve_ding_sound: Callable[[], Optional[str]]):
        self.clock = clock
        self.scheduler = scheduler
        self.settings = settings
        self.audio = audio
        self.render = render
        self.show_completion_dialog = show_completion_dialog
        self.resolve_end_sound = resolve_end_sound
        self.resolve_ding_sound = resolve_ding_sound

        self.config = settings.load()
        # 补齐缺失的结构段,保证后续写入不会 KeyError(存储层正常时已完整)
        _base = _config_defaults()
        for key, value in _base.items():
            if key not in self.config:
                self.config[key] = value
            elif isinstance(value, dict):
                for sub, subval in value.items():
                    self.config[key].setdefault(sub, subval)
        self.state = TimerState()
        self.default_minutes = int(self.config["timer"]["focus_minutes"])
        self._closed = False
        self._generation = 0          # 回调代号:每次重新调度递增
        self._settled_sessions = set()  # 已结算会话(防重入重复计数)
        self._tick_handle = None
        self._reminder_handle = None
        self._rollover_handle = None
        self._save_failed = False
        self._reminder_minutes = 0
        self._status_override = None  # 'reminder' 展示期间

        self._roll_daily_count()
        self._schedule_rollover()
        self._emit()

    # ---- 命令入口(按钮/快捷键都走这里) ----

    def refresh(self) -> None:
        """用当前状态重绘视图,不推进计时或重新调度。"""
        if not self._closed:
            self._emit()

    def start(self, focus_minutes: int, interval_minutes: int) -> bool:
        if self._closed:
            return False
        cmd = Command(CommandType.START, focus_minutes, interval_minutes,
                      bool(self.config["timer"]["interval_enabled"]))
        new_state, events = transition(self.state, cmd, self.clock.now_ns())
        if new_state is self.state:
            return False  # 输入非法或状态不允许
        self.state = new_state
        self._roll_daily_count()
        self.default_minutes = focus_minutes
        self.config["timer"]["focus_minutes"] = focus_minutes
        self.config["timer"]["interval_minutes"] = interval_minutes
        self._request_save()
        self._handle_events(events)
        self._reschedule_tick()
        self._emit()
        return True

    def pause_or_resume(self):
        if self._closed:
            return
        if self.state.phase is Phase.RUNNING:
            self._apply(Command(CommandType.PAUSE))
            self._cancel_tick()
            self._cancel_reminder_restore()
        elif self.state.phase is Phase.PAUSED:
            self._apply(Command(CommandType.RESUME))
            self._reschedule_tick()
        self._emit()

    def reset(self):
        if self._closed:
            return
        self._apply(Command(CommandType.RESET))
        self._cancel_tick()
        self._cancel_reminder_restore()
        self._emit()

    def set_default_minutes(self, minutes: int):
        """快捷按钮选择的空闲时长;仅同步待开始时长,不立即持久化(Start 时保存)"""
        if 1 <= int(minutes) <= 999:
            self.default_minutes = int(minutes)

    def set_interval_enabled(self, enabled: bool):
        if self._closed:
            return
        self.state = set_interval_enabled(self.state, enabled)
        self.config["timer"]["interval_enabled"] = enabled
        self._request_save()

    def preview(self):
        if self._closed:
            return
        self.audio.play("preview", self.resolve_end_sound())

    def close(self):
        """关闭:停止调度,提交待保存设置,关闭音频。不补记未完成会话。"""
        if self._closed:
            return
        self._closed = True
        self._generation += 1
        for handle in (self._tick_handle, self._reminder_handle, self._rollover_handle):
            if handle is not None:
                self.scheduler.cancel(handle)
        self._tick_handle = self._reminder_handle = self._rollover_handle = None
        self._request_save()
        self.audio.shutdown()

    # ---- 内部 ----

    def _apply(self, cmd: Command):
        new_state, events = transition(self.state, cmd, self.clock.now_ns())
        self.state = new_state
        self._handle_events(events)

    def _handle_events(self, events):
        for event in events:
            if isinstance(event, Completed):
                self._settle_completion(event.session_id)
            elif isinstance(event, IntervalReminder):
                self.audio.play("interval", self.resolve_ding_sound())
                self._reminder_minutes = event.elapsed_minutes
                # 只取消旧的恢复回调;不能清掉刚设置的 reminder 展示状态
                if self._reminder_handle is not None:
                    self.scheduler.cancel(self._reminder_handle)
                    self._reminder_handle = None
                self._status_override = "reminder"
                gen = self._generation
                sid = self.state.session_id
                self._reminder_handle = self.scheduler.schedule(
                    REMINDER_RESTORE_MS,
                    lambda: self._restore_status(gen, sid),
                )

    def _settle_completion(self, session_id: int):
        # 状态机已提交 COMPLETED 并标记 settled;这里只做编排,
        # 绝不把"加一"推迟到弹窗返回之后
        if session_id in self._settled_sessions:
            return
        self._settled_sessions.add(session_id)
        self._cancel_tick()
        self._cancel_reminder_restore()
        self._roll_daily_count()
        daily = self.config["daily"]
        daily["count"] = daily.get("count", 0) + 1
        self._request_save()
        self.audio.play("complete", self.resolve_end_sound())
        self._emit()
        self.show_completion_dialog()

    def _reschedule_tick(self):
        self._cancel_tick()
        self._generation += 1
        gen = self._generation
        sid = self.state.session_id
        self._tick_handle = self.scheduler.schedule(
            TICK_MS, lambda: self._on_tick(gen, sid))

    def _on_tick(self, gen: int, session_id: int):
        self._tick_handle = None
        # 回调代号 + 会话 ID 双重校验:暂停/重置/新会话后旧回调直接失效
        if self._closed or gen != self._generation or session_id != self.state.session_id:
            return
        if self.state.phase is not Phase.RUNNING:
            return
        self._apply(Command(CommandType.TICK))
        self._emit()
        if self.state.phase is Phase.RUNNING:
            self._tick_handle = self.scheduler.schedule(
                TICK_MS, lambda: self._on_tick(gen, session_id))

    def _restore_status(self, gen: int, session_id: int):
        self._reminder_handle = None
        if self._closed or gen != self._generation:
            return
        if session_id != self.state.session_id:
            return
        if self.state.phase is Phase.RUNNING:
            self._status_override = None
            self._emit()

    def _cancel_tick(self):
        if self._tick_handle is not None:
            self.scheduler.cancel(self._tick_handle)
            self._tick_handle = None

    def _cancel_reminder_restore(self):
        if self._reminder_handle is not None:
            self.scheduler.cancel(self._reminder_handle)
            self._reminder_handle = None
        self._status_override = None

    def _schedule_rollover(self):
        # 跨日检查与计时刷新解耦:不共享 _generation(它会随 start/resume 增长),
        # 否则首个会话后链路永久失效。close() 已取消句柄并置 _closed。
        self._rollover_handle = self.scheduler.schedule(
            ROLLOVER_CHECK_MS, lambda: self._on_rollover())

    def _on_rollover(self):
        self._rollover_handle = None
        if self._closed:
            return
        before = self.config.get("daily", {}).get("count", 0)
        self._roll_daily_count()
        if self.config.get("daily", {}).get("count", 0) != before:
            self._request_save()
            self._emit()
        self._schedule_rollover()

    def _roll_daily_count(self):
        today = self.clock.today_iso()
        daily = self.config.setdefault("daily", {"date": today, "count": 0})
        if daily.get("date") != today:
            daily["date"] = today
            daily["count"] = 0

    def _request_save(self):
        ok = self.settings.save(self.config)
        self._save_failed = not ok

    def _emit(self):
        phase = self.state.phase
        if phase is Phase.RUNNING:
            status = self._status_override or "running"
        elif phase is Phase.PAUSED:
            status = "paused"
        elif phase is Phase.COMPLETED:
            status = "completed"
        else:
            status = "ready"
        seconds = (self.state.display_seconds()
                   if self.state.phase is not Phase.IDLE
                   else self.default_minutes * 60)
        self.render(ViewModel(
            phase=phase,
            seconds=seconds,
            progress=self.state.progress_percent(),
            status=status,
            reminder_minutes=self._reminder_minutes,
            daily_count=self.config.get("daily", {}).get("count", 0),
            save_failed=self._save_failed,
        ))