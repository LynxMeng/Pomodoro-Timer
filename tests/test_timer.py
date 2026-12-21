# -*- coding: utf-8 -*-
"""M2 计时核心测试:假时钟 + 状态转换表,每行至少一项,无真实等待。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pomodoro.domain import (  # noqa: E402
    Command, CommandType, Phase, Stage, TimerState, transition,
    Started, DisplayChanged, IntervalReminder, Paused, Resumed, Completed, Reset,
    set_interval_enabled, NS_PER_SEC,
)

SEC = NS_PER_SEC
MIN = 60 * SEC


def start(state=None, minutes=25, interval=3, enabled=True, now=0,
          short_break=5, long_break=15, long_every=4):
    state = state or TimerState()
    return transition(state, Command(
        CommandType.START, minutes, interval, enabled,
        short_break_minutes=short_break,
        long_break_minutes=long_break,
        long_break_interval=long_every,
    ), now)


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
        assert s.phase is Phase.RUNNING and s.stage is Stage.SHORT_BREAK
        # 休息期间不允许直接开启新一轮专注
        blocked, blocked_ev = start(s, minutes=5, now=70 * SEC)
        assert blocked is s and blocked_ev == []
        # 休息完成后回到专注待开始,才能再开始
        s, _ = tick(s, s.deadline_ns)
        assert s.phase is Phase.IDLE and s.stage is Stage.FOCUS
        s2, ev2 = start(s, minutes=5, now=70 * SEC)
        assert s2.session_id == s.session_id + 1
        assert s2.phase is Phase.RUNNING and s2.stage is Stage.FOCUS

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
        assert s2.phase is Phase.RUNNING and s2.stage is Stage.SHORT_BREAK
        completions = [e for e in ev if isinstance(e, Completed)]
        assert len(completions) == 1
        assert completions[0].stage is Stage.FOCUS
        # 休息完成只结算一次,随后回到专注待开始
        s3, ev3 = tick(s2, s2.deadline_ns)
        assert s3.phase is Phase.IDLE and s3.stage is Stage.FOCUS
        assert len([e for e in ev3 if isinstance(e, Completed)]) == 1
        s4, ev4 = tick(s3, s3.deadline_ns)
        assert s4 is s3 and ev4 == []

    def test_tick_after_long_delay_no_catchup_loop(self):
        # 主线程延迟 7 分钟:一次 tick 直接完成专注并进入短休,不补算错过的回调
        s, _ = start(minutes=1, now=0)
        s2, ev = tick(s, 7 * MIN)
        assert s2.phase is Phase.RUNNING and s2.stage is Stage.SHORT_BREAK
        assert s2.completed_rounds == 1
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
        assert s2.phase is Phase.RUNNING and s2.stage is Stage.SHORT_BREAK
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
        assert s2.stage is Stage.SHORT_BREAK and s2.completed_rounds == 1
        assert any(isinstance(e, Completed) and e.stage is Stage.FOCUS for e in ev)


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
            assert s2.phase is Phase.IDLE and s2.stage is Stage.FOCUS
            assert s2.remaining_ns == 0 and s2.deadline_ns == 0
            assert s2.completed_rounds == s.completed_rounds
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
        s = set_interval_enabled(s, True)
        s, ev = tick(s, 11 * MIN)
        assert not any(isinstance(e, IntervalReminder) for e in ev)  # 不追补
        s, ev = tick(s, 12 * MIN)
        assert any(isinstance(e, IntervalReminder) and e.index == 4 for e in ev)

    def test_no_reminder_at_completion(self):
        s, _ = start(minutes=3, interval=3, now=0)
        s, ev = tick(s, 3 * MIN)
        assert s.phase is Phase.RUNNING and s.stage is Stage.SHORT_BREAK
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
        s, _ = tick(s, 60 * SEC - 1)
        assert 99.9 < s.progress_percent() < 100.0
        s, _ = tick(s, 61 * SEC)
        assert s.stage is Stage.SHORT_BREAK and s.progress_percent() == 0.0

    def test_999_minutes_supported(self):
        s, _ = start(minutes=999, now=0)
        assert s.total_ns == 999 * MIN
        s, ev = tick(s, 999 * MIN)
        assert s.stage is Stage.SHORT_BREAK and s.completed_rounds == 1
        assert any(isinstance(e, Completed) and e.stage is Stage.FOCUS for e in ev)

class TestBreakStages:
    def test_focus_completion_auto_starts_short_break(self):
        s, _ = start(minutes=1, now=0)
        s, ev = tick(s, 60 * SEC)
        assert s.phase is Phase.RUNNING
        assert s.stage is Stage.SHORT_BREAK
        assert s.completed_rounds == 1
        assert s.total_ns == 5 * MIN
        assert s.remaining_ns == 5 * MIN
        assert s.interval_ns == 0
        completed = [e for e in ev if isinstance(e, Completed)]
        assert len(completed) == 1
        assert completed[0].stage is Stage.FOCUS
        assert completed[0].next_stage is Stage.SHORT_BREAK
        assert completed[0].completed_rounds == 1

    def test_break_completion_returns_to_focus_ready(self):
        s, _ = start(minutes=1, now=0)
        s, _ = tick(s, 60 * SEC)
        s, ev = tick(s, s.deadline_ns)
        assert s.phase is Phase.IDLE
        assert s.stage is Stage.FOCUS
        assert s.completed_rounds == 1
        assert s.remaining_ns == 0 and s.total_ns == 0
        completed = [e for e in ev if isinstance(e, Completed)]
        assert len(completed) == 1
        assert completed[0].stage is Stage.SHORT_BREAK
        assert completed[0].next_stage is Stage.FOCUS

    def test_every_fourth_round_starts_long_break_and_custom_durations(self):
        s = None
        now = 0
        for round_no in range(1, 9):
            s, _ = start(s, minutes=1, interval=1, now=now,
                         short_break=2, long_break=7, long_every=4)
            now = s.deadline_ns
            s, ev = tick(s, now)
            expected = Stage.LONG_BREAK if round_no % 4 == 0 else Stage.SHORT_BREAK
            assert s.phase is Phase.RUNNING
            assert s.stage is expected
            assert s.completed_rounds == round_no
            assert s.total_ns == (7 if expected is Stage.LONG_BREAK else 2) * MIN
            completed = [e for e in ev if isinstance(e, Completed)]
            assert len(completed) == 1 and completed[0].stage is Stage.FOCUS
            now = s.deadline_ns
            s, ev = tick(s, now)
            assert s.phase is Phase.IDLE and s.stage is Stage.FOCUS
            assert s.completed_rounds == round_no
            break_done = [e for e in ev if isinstance(e, Completed)]
            assert len(break_done) == 1 and break_done[0].stage is expected
            now += 1

    def test_custom_long_break_interval(self):
        s, _ = start(minutes=1, now=0, short_break=1, long_break=4, long_every=2)
        s, _ = tick(s, s.deadline_ns)
        assert s.stage is Stage.SHORT_BREAK and s.total_ns == 1 * MIN
        s, _ = tick(s, s.deadline_ns)
        s, _ = start(s, minutes=1, now=s.deadline_ns or 1,
                     short_break=1, long_break=4, long_every=2)
        s, _ = tick(s, s.deadline_ns)
        assert s.stage is Stage.LONG_BREAK and s.total_ns == 4 * MIN

    def test_break_never_emits_interval_reminder(self):
        s, _ = start(minutes=1, interval=1, now=0)
        s, ev = tick(s, 1 * MIN)
        assert s.stage is Stage.SHORT_BREAK and s.interval_ns == 0
        assert not any(isinstance(e, IntervalReminder) for e in ev)
        for minute in range(2, 7):
            s, ev = tick(s, minute * MIN)
            assert not any(isinstance(e, IntervalReminder) for e in ev)
            if minute < 6:
                assert s.stage is Stage.SHORT_BREAK
        assert s.phase is Phase.IDLE and s.stage is Stage.FOCUS

    def test_pause_resume_and_reset_during_break(self):
        s, _ = start(minutes=1, now=0)
        s, _ = tick(s, 1 * MIN)
        s, ev = pause(s, 2 * MIN)
        assert s.phase is Phase.PAUSED and s.stage is Stage.SHORT_BREAK
        assert s.remaining_ns == 4 * MIN
        assert any(isinstance(e, Paused) for e in ev)
        s, ev = resume(s, 10 * MIN)
        assert s.phase is Phase.RUNNING and s.stage is Stage.SHORT_BREAK
        assert s.deadline_ns == 14 * MIN
        s, _ = tick(s, 13 * MIN)
        assert s.phase is Phase.RUNNING
        s2, ev = reset(s, 13 * MIN)
        assert s2.phase is Phase.IDLE and s2.stage is Stage.FOCUS
        assert s2.completed_rounds == 1
        assert any(isinstance(e, Reset) for e in ev)

    def test_invalid_break_config_rejected(self):
        for kwargs in (
            {"short_break": 0},
            {"long_break": 1000},
            {"long_every": 0},
        ):
            s, ev = start(**kwargs)
            assert s.phase is Phase.IDLE and ev == []
