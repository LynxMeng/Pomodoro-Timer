# -*- coding: utf-8 -*-
"""纯计时状态机(方案第4节)。

- 不可变状态 + 枚举;transition(state, command, now_ns) -> (new_state, events)
- 时间由外部传入(单调时钟整数纳秒);返回事件只是数据
- 本模块不导入 Tk/pygame,不启动线程,不读写文件,不弹窗
"""
from dataclasses import dataclass, replace
from enum import Enum, auto
from typing import Tuple, List, Optional

NS_PER_SEC = 1_000_000_000


class Phase(Enum):
    IDLE = auto()
    RUNNING = auto()
    PAUSED = auto()
    COMPLETED = auto()


class CommandType(Enum):
    START = auto()
    TICK = auto()
    PAUSE = auto()
    RESUME = auto()
    RESET = auto()


@dataclass(frozen=True)
class Command:
    type: CommandType
    # START 携带本轮参数;其余命令无参数
    focus_minutes: int = 0
    interval_minutes: int = 0
    interval_enabled: bool = True


@dataclass(frozen=True)
class TimerState:
    phase: Phase = Phase.IDLE
    session_id: int = 0
    total_ns: int = 0
    deadline_ns: int = 0          # RUNNING 时有效
    remaining_ns: int = 0         # PAUSED/IDLE/COMPLETED 时有效
    interval_ns: int = 0
    interval_enabled: bool = True
    last_interval_index: int = 0  # 已处理的间隔序号(去重)
    settled: bool = False         # 本会话是否已结算完成

    def display_seconds(self) -> int:
        """显示秒数:仅渲染时向上取整,内部绝不使用"""
        return (self.remaining_ns + NS_PER_SEC - 1) // NS_PER_SEC

    def progress_percent(self) -> float:
        if self.total_ns <= 0:
            return 0.0
        done = self.total_ns - self.remaining_ns
        return max(0.0, min(100.0, done * 100.0 / self.total_ns))


# ---- 事件(纯数据) ----

@dataclass(frozen=True)
class Started:
    session_id: int


@dataclass(frozen=True)
class DisplayChanged:
    seconds: int
    progress: float


@dataclass(frozen=True)
class IntervalReminder:
    session_id: int
    index: int          # 第几个间隔节点
    elapsed_minutes: int


@dataclass(frozen=True)
class Paused:
    remaining_ns: int


@dataclass(frozen=True)
class Resumed:
    session_id: int


@dataclass(frozen=True)
class Completed:
    session_id: int


@dataclass(frozen=True)
class Reset:
    pass


Event = object


def _running_remaining(state: TimerState, now_ns: int) -> int:
    return max(0, state.deadline_ns - now_ns)


def _with_remaining(state: TimerState, remaining_ns: int) -> TimerState:
    return replace(state, remaining_ns=remaining_ns)


def _check_intervals(state: TimerState, now_ns: int) -> Tuple[TimerState, List[Event]]:
    """按有效专注时长的整数倍触发;一次跨过多个节点只提示最近一次。

    关闭提醒期间序号仍推进,重新打开不追补。到期时不发间隔提醒。
    """
    if state.interval_ns <= 0:
        return state, []
    remaining = _running_remaining(state, now_ns)
    if remaining <= 0:
        return state, []
    elapsed_ns = state.total_ns - remaining
    index = elapsed_ns // state.interval_ns
    if index <= state.last_interval_index:
        return state, []
    new_state = replace(state, last_interval_index=index)
    if not state.interval_enabled:
        return new_state, []
    events = [IntervalReminder(
        session_id=state.session_id,
        index=index,
        elapsed_minutes=(index * state.interval_ns) // (60 * NS_PER_SEC),
    )]
    return new_state, events


def transition(state: TimerState, command: Command, now_ns: int) -> Tuple[TimerState, List[Event]]:
    """唯一的状态转换入口。不合法命令不改变状态、不产生事件。"""
    t = command.type

    if t is CommandType.RESET:
        if state.phase is Phase.IDLE and state.total_ns == 0:
            return state, []
        return TimerState(session_id=state.session_id), [Reset()]

    if t is CommandType.START:
        if state.phase not in (Phase.IDLE, Phase.COMPLETED):
            return state, []
        if not (1 <= command.focus_minutes <= 999):
            return state, []
        if not (1 <= command.interval_minutes <= 999):
            return state, []
        total = command.focus_minutes * 60 * NS_PER_SEC
        new_state = TimerState(
            phase=Phase.RUNNING,
            session_id=state.session_id + 1,
            total_ns=total,
            deadline_ns=now_ns + total,
            remaining_ns=total,
            interval_ns=command.interval_minutes * 60 * NS_PER_SEC,
            interval_enabled=command.interval_enabled,
            last_interval_index=0,
            settled=False,
        )
        return new_state, [Started(session_id=new_state.session_id),
                           DisplayChanged(seconds=new_state.display_seconds(), progress=0.0)]

    if t is CommandType.TICK:
        if state.phase is not Phase.RUNNING:
            return state, []
        remaining = _running_remaining(state, now_ns)
        if remaining <= 0:
            return _settle(state), [Completed(session_id=state.session_id)]
        new_state = _with_remaining(state, remaining)
        events: List[Event] = []
        if new_state.display_seconds() != state.display_seconds():
            events.append(DisplayChanged(
                seconds=new_state.display_seconds(),
                progress=new_state.progress_percent(),
            ))
        new_state, reminder_events = _check_intervals(new_state, now_ns)
        events.extend(reminder_events)
        return new_state, events

    if t is CommandType.PAUSE:
        if state.phase is not Phase.RUNNING:
            return state, []
        remaining = _running_remaining(state, now_ns)
        if remaining <= 0:
            # 已到期但刷新未触发:先结算完成,不允许暂停复活会话
            return _settle(state), [Completed(session_id=state.session_id)]
        new_state = replace(state, phase=Phase.PAUSED, remaining_ns=remaining)
        return new_state, [Paused(remaining_ns=remaining)]

    if t is CommandType.RESUME:
        if state.phase is not Phase.PAUSED:
            return state, []
        new_state = replace(
            state, phase=Phase.RUNNING,
            deadline_ns=now_ns + state.remaining_ns,
        )
        return new_state, [Resumed(session_id=state.session_id)]

    return state, []


def _settle(state: TimerState) -> TimerState:
    return replace(
        state, phase=Phase.COMPLETED, remaining_ns=0, settled=True,
    )


def set_interval_enabled(state: TimerState, enabled: bool,
                         now_ns: int) -> TimerState:
    """切换提醒开关,并跳过切换前已经跨过的提醒节点。"""
    if enabled == state.interval_enabled:
        return state
    new_state = replace(state, interval_enabled=enabled)
    if state.interval_ns <= 0:
        return new_state
    if state.phase is Phase.RUNNING:
        elapsed_ns = state.total_ns - _running_remaining(state, now_ns)
    elif state.phase is Phase.PAUSED:
        elapsed_ns = state.total_ns - state.remaining_ns
    else:
        return new_state
    elapsed_ns = max(0, min(state.total_ns, elapsed_ns))
    index = elapsed_ns // state.interval_ns
    return replace(new_state, last_interval_index=max(state.last_interval_index, index))
