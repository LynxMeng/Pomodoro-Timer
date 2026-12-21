# -*- coding: utf-8 -*-
"""M3 控制器测试:假调度器/假时钟,事件次数、重入、关闭、乱序回调。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pomodoro.controller import Controller, ViewModel, TICK_MS  # noqa: E402
from pomodoro.domain import Phase, Stage, NS_PER_SEC  # noqa: E402

SEC = NS_PER_SEC
MIN = 60 * SEC


class FakeClock:
    def __init__(self):
        self.ns = 0
        self.date = "2026-12-12"

    def now_ns(self):
        return self.ns

    def today_iso(self):
        return self.date


class FakeScheduler:
    """手动推进的调度器:记录句柄,fire 触发,支持乱序/过期回调。"""

    def __init__(self):
        self._next = 0
        self.pending = {}   # handle -> callback
        self.cancelled = []

    def schedule(self, ms, callback):
        self._next += 1
        self.pending[self._next] = callback
        return self._next

    def cancel(self, handle):
        self.cancelled.append(handle)
        self.pending.pop(handle, None)

    def fire(self, handle):
        cb = self.pending.pop(handle, None)
        if cb:
            cb()

    def fire_all(self):
        """只触发调用时刻已存在的句柄(模拟一个事件循环批次);
        回调内新安排的回调句柄更大,留到下一批,避免同步无限级联。
        被取消后重新启用的同号句柄不在此批触发。"""
        snapshot = list(self.pending)
        for h in snapshot:
            if h in self.pending:
                self.fire(h)

    def tick_handles(self):
        return list(self.pending)


class FakeSettings:
    def __init__(self, initial=None, fail=False):
        self.data = initial or {}
        self.fail = fail
        self.saves = 0

    def load(self):
        return dict(self.data)

    def save(self, config):
        self.saves += 1
        if self.fail:
            return False
        self.data = dict(config)
        return True


class FakeAudio:
    def __init__(self):
        self.plays = []
        self.shutdowns = 0

    def play(self, kind, path=None):
        self.plays.append((kind, path))

    def shutdown(self):
        self.shutdowns += 1


def make(initial=None, fail=False):
    clock = FakeClock()
    sched = FakeScheduler()
    settings = FakeSettings(initial, fail)
    audio = FakeAudio()
    renders = []
    dialogs = []
    ctrl = Controller(
        clock, sched, settings, audio,
        render=renders.append,
        show_completion_dialog=lambda: dialogs.append(1),
        resolve_end_sound=lambda: "end.wav",
        resolve_ding_sound=lambda: "ding.wav",
    )
    return ctrl, clock, sched, settings, audio, renders, dialogs


class TestNormalFlow:
    def test_start_tick_complete_sequence(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make()
        assert ctrl.start(1, 3)
        assert renders[-1].status == "running"
        clock.ns = 60 * SEC
        sched.fire_all()  # tick
        assert ctrl.state.phase is Phase.RUNNING
        assert ctrl.state.stage is Stage.SHORT_BREAK
        assert ctrl.state.completed_rounds == 1
        assert len(dialogs) == 1
        assert ("complete", "end.wav") in audio.plays
        assert settings.data["daily"]["count"] == 1
        assert renders[-1].status == "short_break"

    def test_invalid_start_returns_false(self):
        ctrl, *_ = make()
        assert not ctrl.start(0, 3)
        assert not ctrl.start(1000, 3)

    def test_pause_resume_via_single_entry(self):
        ctrl, clock, sched, *_ = make()
        ctrl.start(1, 3)
        clock.ns = 10_800_000_000
        ctrl.pause_or_resume()
        assert ctrl.state.phase is Phase.PAUSED
        assert ctrl.state.remaining_ns == 49_200_000_000
        clock.ns = 30 * SEC
        ctrl.pause_or_resume()
        assert ctrl.state.deadline_ns == 79_200_000_000

    def test_reset_no_ring_no_count(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make()
        ctrl.start(1, 3)
        clock.ns = 59 * SEC
        ctrl.reset()
        clock.ns = 120 * SEC
        sched.fire_all()
        assert dialogs == []
        assert settings.data.get("daily", {}).get("count", 0) == 0
        assert renders[-1].status == "ready"


class TestStaleCallbacks:
    def test_old_tick_after_reset_is_ignored(self):
        ctrl, clock, sched, *_ = make()
        ctrl.start(1, 3)
        stale = sched.tick_handles()[0]
        ctrl.reset()
        sched.pending[stale] = sched.pending.get(stale)  # 可能已被 cancel
        # 即使句柄没被取消(模拟乱序),代号校验也要拦截
        clock.ns = 61 * SEC
        sched.fire(stale)
        assert ctrl.state.phase is Phase.IDLE

    def test_old_session_tick_after_restart_ignored(self):
        ctrl, clock, sched, _, _, _, dialogs = make()
        ctrl.start(1, 3)
        old_handles = sched.tick_handles()
        ctrl.reset()
        ctrl.start(5, 3)
        clock.ns = 61 * SEC
        for h in old_handles:
            sched.fire(h)  # 旧会话回调不得结算新会话
        assert ctrl.state.phase is Phase.RUNNING
        assert dialogs == []

    def test_pause_then_stale_tick_no_resurrect(self):
        ctrl, clock, sched, *_ = make()
        ctrl.start(1, 3)
        h = sched.tick_handles()[0]
        clock.ns = 5 * SEC
        ctrl.pause_or_resume()
        sched.fire(h)
        assert ctrl.state.phase is Phase.PAUSED

    def test_delayed_7min_single_completion(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make()
        ctrl.start(1, 3)
        clock.ns = 7 * MIN
        sched.fire_all()
        assert len(dialogs) == 1
        assert settings.data["daily"]["count"] == 1
        assert sum(k == "complete" for k, _ in audio.plays) == 1


class TestReentrancy:
    def test_dialog_reentry_does_not_double_count(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make()
        reentered = []

        def dialog():
            dialogs.append(1)
            # 弹窗期间嵌套事件:用户立刻点了开始+重置
            if len(dialogs) == 1:
                ctrl.start(1, 3)
                ctrl.reset()
                reentered.append(1)

        ctrl.show_completion_dialog = dialog
        ctrl.start(1, 3)
        clock.ns = 60 * SEC
        sched.fire_all()
        assert reentered == [1]
        assert settings.data["daily"]["count"] == 1

    def test_double_click_start_pause(self):
        ctrl, clock, sched, *_ = make()
        ctrl.start(1, 3)
        ctrl.pause_or_resume()
        ctrl.pause_or_resume()
        assert ctrl.state.phase is Phase.RUNNING


class TestDailyCount:
    def test_midnight_completion_counts_new_day(self):
        ctrl, clock, sched, settings, *_ = make(
            initial={"daily": {"date": "2026-12-11", "count": 5}})
        clock.date = "2026-12-12"
        ctrl.start(1, 3)
        clock.ns = 60 * SEC
        sched.fire_all()
        assert settings.data["daily"]["count"] == 1
        assert settings.data["daily"]["date"] == "2026-12-12"

    def test_rollover_check_resets_without_completion(self):
        # 启动时是同一天(计数 5),挂着跨过午夜后由周期回调清零并保存
        ctrl, clock, sched, settings, _, renders, _ = make()
        clock.date = "2026-12-11"
        ctrl.config["daily"]["date"] = "2026-12-11"
        ctrl.config["daily"]["count"] = 5
        clock.date = "2026-12-12"  # 跨午夜
        sched.fire_all()  # rollover 回调
        assert settings.data["daily"]["count"] == 0
        assert settings.data["daily"]["date"] == "2026-12-12"
        assert renders[-1].daily_count == 0
    def test_rollover_survives_session_start(self):
        # 回归:先开始会话(generation 已增长)再跨午夜,跨日链不得断裂
        ctrl, clock, sched, settings, _, renders, _ = make()
        clock.date = "2026-12-11"
        ctrl.config["daily"]["date"] = "2026-12-11"
        ctrl.config["daily"]["count"] = 4
        assert ctrl.start(25, 3)
        clock.date = "2026-12-12"
        sched.fire_all()  # 触发到期 rollover(及 tick)
        assert ctrl.config["daily"] == {"date": "2026-12-12", "count": 0}
        assert settings.data["daily"]["count"] == 0
        assert sched.pending  # 仍有待触发回调,链条未断

    def test_start_honors_persisted_interval_disabled(self):
        ctrl, clock, sched, _, audio, _, _ = make(
            initial={"timer": {"interval_enabled": False}})
        assert ctrl.start(25, 3)
        assert ctrl.state.interval_enabled is False
        clock.ns = 4 * MIN
        sched.fire_all()
        assert not any(kind == "interval" for kind, _ in audio.plays)


class TestSaveFailure:
    def test_save_failure_visible_in_viewmodel(self):
        ctrl, clock, sched, settings, _, renders, _ = make(fail=True)
        ctrl.start(1, 3)
        assert renders[-1].save_failed is True
        # 计数快照保留在内存,恢复后可重试
        settings.fail = False
        clock.ns = 60 * SEC
        sched.fire_all()
        assert settings.data["daily"]["count"] == 1
        assert renders[-1].save_failed is False


class TestClose:
    def test_close_cancels_all_and_shuts_audio(self):
        ctrl, clock, sched, settings, audio, *_ = make()
        ctrl.start(1, 3)
        ctrl.close()
        assert sched.pending == {}
        assert audio.shutdowns == 1
        # 关闭后拒收新命令
        assert not ctrl.start(1, 3)
        ctrl.pause_or_resume()
        ctrl.reset()
        assert ctrl.state.phase is Phase.RUNNING  # close 不改计时状态,只拒收

    def test_close_saves_pending_settings(self):
        ctrl, clock, sched, settings, *_ = make()
        ctrl.start(42, 5)
        saves_before = settings.saves
        ctrl.close()
        assert settings.saves == saves_before + 1
        assert settings.data["timer"]["focus_minutes"] == 42


class TestIntervalThroughController:
    def test_reminder_audio_and_status_restore(self):
        ctrl, clock, sched, _, audio, renders, _ = make()
        ctrl.start(25, 3)
        clock.ns = 3 * MIN
        sched.fire_all()
        assert ("interval", "ding.wav") in audio.plays
        assert renders[-1].status == "reminder"
        assert renders[-1].reminder_minutes == 3
        sched.fire_all()  # 1.5s 恢复回调
        assert renders[-1].status == "running"

class TestBreakFlow:
    def test_focus_completion_starts_break_and_break_does_not_count(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make()
        assert ctrl.start(1, 3)
        clock.ns = 60 * SEC
        sched.fire_all()
        assert ctrl.state.phase is Phase.RUNNING
        assert ctrl.state.stage is Stage.SHORT_BREAK
        assert ctrl.state.total_ns == 5 * MIN
        assert ctrl.state.completed_rounds == 1
        assert settings.data["daily"]["count"] == 1
        assert renders[-1].status == "short_break"
        assert renders[-1].stage is Stage.SHORT_BREAK
        assert renders[-1].completed_rounds == 1
        assert len(dialogs) == 1
        # 休息中不允许开始新一轮专注
        assert not ctrl.start(2, 3)

        clock.ns = ctrl.state.deadline_ns
        sched.fire_all()
        assert ctrl.state.phase is Phase.IDLE
        assert ctrl.state.stage is Stage.FOCUS
        assert ctrl.state.completed_rounds == 1
        assert settings.data["daily"]["count"] == 1  # 休息完成不计数
        assert renders[-1].status == "ready"
        assert len(dialogs) == 2
        assert sum(kind == "complete" for kind, _ in audio.plays) == 2

    def test_configured_break_settings_and_long_break_cadence(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make(
            initial={"timer": {
                "short_break_minutes": 2,
                "long_break_minutes": 7,
                "long_break_interval": 3,
                "interval_minutes": 1,
                "interval_enabled": True,
            }})
        for round_no in range(1, 7):
            assert ctrl.start(1, 1)
            clock.ns = ctrl.state.deadline_ns
            sched.fire_all()
            expected = Stage.LONG_BREAK if round_no % 3 == 0 else Stage.SHORT_BREAK
            assert ctrl.state.phase is Phase.RUNNING
            assert ctrl.state.stage is expected
            assert ctrl.state.total_ns == (7 if expected is Stage.LONG_BREAK else 2) * MIN
            assert ctrl.state.completed_rounds == round_no
            assert settings.data["daily"]["count"] == round_no
            assert renders[-1].status == (
                "long_break" if expected is Stage.LONG_BREAK else "short_break")

            clock.ns = ctrl.state.deadline_ns
            sched.fire_all()
            assert ctrl.state.phase is Phase.IDLE and ctrl.state.stage is Stage.FOCUS
            assert settings.data["daily"]["count"] == round_no
            assert renders[-1].status == "ready"

    def test_break_stage_never_triggers_interval_reminder(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make()
        assert ctrl.start(5, 1)
        clock.ns = 1 * MIN
        sched.fire_all()
        assert sum(kind == "interval" for kind, _ in audio.plays) == 1

        clock.ns = 5 * MIN
        sched.fire_all()
        assert ctrl.state.phase is Phase.RUNNING
        assert ctrl.state.stage is Stage.SHORT_BREAK
        reminders = sum(kind == "interval" for kind, _ in audio.plays)

        for minute in range(6, 11):
            clock.ns = minute * MIN
            sched.fire_all()
            assert sum(kind == "interval" for kind, _ in audio.plays) == reminders
        assert ctrl.state.phase is Phase.IDLE and ctrl.state.stage is Stage.FOCUS
        assert settings.data["daily"]["count"] == 1

    def test_pause_and_resume_during_break(self):
        ctrl, clock, sched, *_ = make()
        ctrl.start(1, 3)
        clock.ns = 60 * SEC
        sched.fire_all()
        clock.ns = 120 * SEC
        ctrl.pause_or_resume()
        assert ctrl.state.phase is Phase.PAUSED
        assert ctrl.state.stage is Stage.SHORT_BREAK
        assert ctrl.state.remaining_ns == 4 * MIN
        assert len(sched.pending) == 1  # 仅剩跨日检查,没有刷新回调
        clock.ns = 300 * SEC
        ctrl.pause_or_resume()
        assert ctrl.state.phase is Phase.RUNNING
        assert ctrl.state.stage is Stage.SHORT_BREAK

    def test_pause_at_focus_expiry_auto_enters_break_and_keeps_tick(self):
        ctrl, clock, sched, settings, audio, renders, dialogs = make()
        ctrl.start(1, 3)
        clock.ns = 60 * SEC
        ctrl.pause_or_resume()  # PAUSE 恰好在到期时触发完成结算
        assert ctrl.state.phase is Phase.RUNNING
        assert ctrl.state.stage is Stage.SHORT_BREAK
        assert settings.data["daily"]["count"] == 1
        assert sched.pending  # 休息阶段仍需刷新回调
        clock.ns = ctrl.state.deadline_ns
        sched.fire_all()
        assert ctrl.state.phase is Phase.IDLE and ctrl.state.stage is Stage.FOCUS
