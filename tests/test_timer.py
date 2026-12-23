# -*- coding: utf-8 -*-
"""M2 计时核心测试:假时钟 + 状态转换表,每行至少一项,无真实等待。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pomodoro.domain import (  # noqa: E402
    Command, CommandType, Phase, TimerState, transition,
    Started, DisplayChanged, IntervalReminder, Paused, Resumed, Completed, Reset,
    set_interval_enabled, NS_PER_SEC,
)

SEC = NS_PER_SEC
MIN = 60 * SEC


def start(state=None, minutes=25, interval=3, enabled=True, now=0):
    state = state or TimerState()
    return transition(state, Command(CommandType.START, minutes, interval, enabled), now)


def tick(state, now):
    return transition(state, Command(CommandType.TICK), now)


def pause(state, now):
    return transition(state, Command(CommandType.PAUSE), now)


def resume(state, now):
    return transition(state, Command(CommandType.RESUME), now)


def reset(state, now=0):
    return transition(state, Command(CommandType.RESET), now)


class TestStartRow:
    def test_idle_start_creates_session_and_deadline(self):
        s, ev = start(minutes=25, now=100)
        assert s.phase is Phase.RUNNING
        assert s.session_id == 1
        assert s.total_ns == 25 * MIN
        assert s.deadline_ns == 100 + 25 * MIN
        assert any(isinstance(e, Started) for e in ev)

    def test_completed_can_start_new_session(self):
        s, _ = start(minutes=1, now=0)
        s, ev = tick(s, 61 * SEC)
        assert s.phase is Phase.COMPLETED
        s2, ev2 = start(s, minutes=5, now=70 * SEC)
        assert s2.session_id == s.session_id + 1
        assert s2.phase is Phase.RUNNING

    def test_running_start_is_noop(self):
        s, _ = start(now=0)
        s2, ev = start(s, minutes=5, now=10)
        assert s2 is s and ev == []

    def test_invalid_minutes_rejected(self):
        for bad in (0, 1000, -1):
            s, ev = start(minutes=bad)
            assert s.phase is Phase.IDLE and ev == []

    def test_invalid_interval_rejected(self):
        s, ev = start(interval=0)
        assert s.phase is Phase.IDLE and ev == []

    def test_start_freezes_interval(self):
        s, _ = start(interval=7)
        assert s.interval_ns == 7 * MIN


class TestTickRow:
    def test_tick_refreshes_display_on_second_change(self):
        s, _ = start(minutes=1, now=0)
        s2, ev = tick(s, 1 * SEC)
        assert s2.remaining_ns == 59 * SEC
        assert any(isinstance(e, DisplayChanged) and e.seconds == 59 for e in ev)

    def test_tick_within_same_second_no_display_event(self):
        s, _ = start(minutes=1, now=0)
        s2, ev = tick(s, 100_000_000)  # 0.1s,显示仍 60
        assert not any(isinstance(e, DisplayChanged) for e in ev)

    def test_tick_at_deadline_completes_once(self):
        s, _ = start(minutes=1, now=0)
        s2, ev = tick(s, 60 * SEC)
        assert s2.phase is Phase.COMPLETED and s2.settled
        assert sum(isinstance(e, Completed) for e in ev) == 1
        # 再次 tick 不重复结算
        s3, ev3 = tick(s2, 61 * SEC)
        assert s3 is s2 and ev3 == []

    def test_tick_after_long_delay_no_catchup_loop(self):
        # 主线程延迟 7 分钟:一次 tick 直接完成,不补算错过的回调
        s, _ = start(minutes=1, now=0)
        s2, ev = tick(s, 7 * MIN)
        assert s2.phase is Phase.COMPLETED
        assert sum(isinstance(e, Completed) for e in ev) == 1
        assert not any(isinstance(e, IntervalReminder) for e in ev)

    def test_tick_paused_is_noop(self):
        s, _ = start(now=0)
        s, _ = pause(s, 10 * SEC)
        s2, ev = tick(s, 20 * SEC)
        assert s2 is s and ev == []


class TestPauseRow:
    def test_pause_samples_exact_remaining(self):
        s, _ = start(minutes=1, now=0)
        s2, ev = pause(s, 10_800_000_000)  # 10.8s
        assert s2.phase is Phase.PAUSED
        assert s2.remaining_ns == 49_200_000_000
        assert any(isinstance(e, Paused) and e.remaining_ns == 49_200_000_000 for e in ev)
        assert s2.display_seconds() == 50  # 显示取整,内部精确

    def test_pause_after_expiry_settles(self):
        s, _ = start(minutes=1, now=0)
        s2, ev = pause(s, 61 * SEC)
        assert s2.phase is Phase.COMPLETED
        assert sum(isinstance(e, Completed) for e in ev) == 1

    def test_pause_idle_is_noop(self):
        s = TimerState()
        s2, ev = pause(s, 0)
        assert s2 is s and ev == []

    def test_repeated_pause_resume_zero_drift(self):
        s, _ = start(minutes=1, now=0)
        now = 0
        for _ in range(10):
            now += 300_000_000
            s, _ = tick(s, now)
            s, _ = pause(s, now)
            s, _ = resume(s, now)
        assert s.deadline_ns == now + s.remaining_ns
        s2, ev = tick(s, s.deadline_ns)
        assert s2.phase is Phase.COMPLETED


class TestResumeRow:
    def test_resume_rebuilds_deadline_same_session(self):
        s, _ = start(minutes=1, now=0)
        s, _ = pause(s, 10_800_000_000)
        s2, ev = resume(s, 30 * SEC)
        assert s2.phase is Phase.RUNNING
        assert s2.session_id == s.session_id  # 不新建会话
        assert s2.deadline_ns == 30 * SEC + 49_200_000_000  # 第 79.2 秒到期
        assert any(isinstance(e, Resumed) for e in ev)

    def test_resume_running_is_noop(self):
        s, _ = start(now=0)
        s2, ev = resume(s, 5 * SEC)
        assert s2 is s and ev == []


class TestResetRow:
    def test_reset_from_any_state(self):
        for phase_setup in (
            lambda: start(now=0)[0],
            lambda: pause(start(now=0)[0], 5 * SEC)[0],
            lambda: tick(start(minutes=1, now=0)[0], 61 * SEC)[0],
        ):
            s = phase_setup()
            s2, ev = reset(s)
            assert s2.phase is Phase.IDLE
            assert s2.remaining_ns == 0 and s2.deadline_ns == 0
            assert any(isinstance(e, Reset) for e in ev)
            assert not any(isinstance(e, Completed) for e in ev)

    def test_reset_keeps_session_counter_monotonic(self):
        s, _ = start(now=0)
        s2, _ = reset(s)
        assert s2.session_id == s.session_id  # 代号不回退,旧回调可判失效


class TestIntervalReminders:
    def test_25min_every_3min_fires_at_each_node(self):
        s, _ = start(minutes=25, interval=3, now=0)
        fired = []
        for minute in range(1, 25):
            s, ev = tick(s, minute * MIN)
            fired.extend(e.index for e in ev if isinstance(e, IntervalReminder))
        assert fired == [1, 2, 3, 4, 5, 6, 7, 8]  # 3,6,...,24 分钟

    def test_skipping_nodes_only_latest_reminder(self):
        s, _ = start(minutes=25, interval=3, now=0)
        s, ev = tick(s, 10 * MIN)  # 一次跨过 3/6/9 三个节点
        reminders = [e for e in ev if isinstance(e, IntervalReminder)]
        assert len(reminders) == 1 and reminders[0].index == 3

    def test_disabled_advances_index_no_catchup_on_reenable(self):
        s, _ = start(minutes=25, interval=3, enabled=False, now=0)
        s, ev = tick(s, 10 * MIN)
        assert not any(isinstance(e, IntervalReminder) for e in ev)
        assert s.last_interval_index == 3
        s = set_interval_enabled(s, True, 11 * MIN)
        s, ev = tick(s, 11 * MIN)
        assert not any(isinstance(e, IntervalReminder) for e in ev)  # 不追补
        s, ev = tick(s, 12 * MIN)
        assert any(isinstance(e, IntervalReminder) and e.index == 4 for e in ev)

    def test_no_reminder_at_completion(self):
        s, _ = start(minutes=3, interval=3, now=0)
        s, ev = tick(s, 3 * MIN)
        assert s.phase is Phase.COMPLETED
        assert not any(isinstance(e, IntervalReminder) for e in ev)

    def test_pause_excludes_paused_time_from_intervals(self):
        s, _ = start(minutes=25, interval=3, now=0)
        s, _ = pause(s, 2 * MIN)          # 有效专注 2 分钟
        s, _ = resume(s, 100 * MIN)       # 暂停很久
        s, ev = tick(s, 100 * MIN + 1 * MIN)  # 有效专注 3 分钟
        assert any(isinstance(e, IntervalReminder) and e.index == 1 for e in ev)


class TestDisplayHelpers:
    def test_display_ceiling(self):
        s, _ = start(minutes=1, now=0)
        s, _ = tick(s, 10_800_000_000)
        assert s.display_seconds() == 50
        assert s.remaining_ns == 49_200_000_000

    def test_progress_clamped(self):
        s, _ = start(minutes=1, now=0)
        assert s.progress_percent() == 0.0
        s, _ = tick(s, 30 * SEC)
        assert 49.9 < s.progress_percent() < 50.1
        s, _ = tick(s, 61 * SEC)
        assert s.progress_percent() == 100.0

    def test_999_minutes_supported(self):
        s, _ = start(minutes=999, now=0)
        assert s.total_ns == 999 * MIN
        s, ev = tick(s, 999 * MIN)
        assert s.phase is Phase.COMPLETED
