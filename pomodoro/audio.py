# -*- coding: utf-8 -*-
"""音频服务(方案第6节):一个工作线程拥有全部播放资源。

- 有界队列接收 Preview / Interval / Complete / Shutdown
- 优先级:complete > interval > preview;重复试听只保留最后一次
- mixer 延迟初始化;播放期间不阻塞命令消费(播放交给 mixer 通道,
  服务只跟踪引用与停止)
- 降级:pygame -> winsound(WAV) -> 系统提示音;任何失败不拦截视觉提示
- 关闭:先停收请求,由资源所有者线程停止播放并退出;主线程限时等待,
  绝不从 Tk 线程并发调用 mixer.quit()
- 错误经结果队列回报,只有主线程消费(本模块不触碰 Tk)
"""
import os
import queue
import sys
import threading
import time
from typing import Optional

PRIORITY = {"complete": 0, "interval": 1, "preview": 2}
QUEUE_MAX = 16


class AudioService:
    def __init__(self):
        self._inbox = queue.PriorityQueue(maxsize=QUEUE_MAX)
        self._errors = queue.Queue()
        self._seq = 0
        self._thread = threading.Thread(target=self._run, daemon=True, name="audio-service")
        self._accepting = True
        self._pygame = None
        self._mixer_ready = False
        self._active_channels = []   # (channel, sound) 保活引用
        self._winsound = None
        self._stop_requested = threading.Event()
        self.backend = "none"
        self._thread.start()

    # ---- 主线程 API ----

    def play(self, kind: str, path: Optional[str] = None):
        if not self._accepting or kind not in PRIORITY:
            return
        self._seq += 1
        item = (PRIORITY[kind], self._seq, kind, path)
        if kind == "preview":
            # 重复试听只保留最后一次:清掉队列里旧的 preview
            kept = []
            try:
                while True:
                    old = self._inbox.get_nowait()
                    if old[2] != "preview":
                        kept.append(old)
            except queue.Empty:
                pass
            for old in kept:
                try:
                    self._inbox.put_nowait(old)
                except queue.Full:
                    pass
        try:
            self._inbox.put_nowait(item)
        except queue.Full:
            # 挤出最低优先级项(数字越大越低),保证完成提醒能进队
            kept, worst = [], None
            try:
                while True:
                    old = self._inbox.get_nowait()
                    if worst is None or old[0] > worst[0] or (old[0] == worst[0] and old[1] > worst[1]):
                        if worst is not None:
                            kept.append(worst)
                        worst = old
                    else:
                        kept.append(old)
            except queue.Empty:
                pass
            evict = worst is not None and item[0] < worst[0]
            if not evict and worst is not None:
                # 未淘汰:最低优先级项仍须放回,只拒绝新请求,不能静默丢弃已排队项
                kept.append(worst)
            for old in kept:
                try:
                    self._inbox.put_nowait(old)
                except queue.Full:
                    pass
            if evict:
                try:
                    self._inbox.put_nowait(item)
                    return
                except queue.Full:
                    pass
            self._errors.put(("AUDIO_QUEUE_FULL", kind))

    def poll_errors(self):
        """主线程取走错误(诊断码, 详情);界面限频显示"""
        out = []
        try:
            while True:
                out.append(self._errors.get_nowait())
        except queue.Empty:
            pass
        return out

    def shutdown(self, timeout: float = 2.0):
        self._accepting = False
        # 兜底旗标:队列满时 shutdown 项可能塞不进去,worker 每轮轮询它 teardown
        self._stop_requested.set()
        try:
            self._inbox.put_nowait((-1, self._seq + 1, "shutdown", None))
        except queue.Full:
            pass
        self._thread.join(timeout=timeout)

    # ---- 音频工作线程(唯一触碰 mixer/winsound 的地方) ----

    def _run(self):
        while True:
            try:
                _, _, kind, path = self._inbox.get(timeout=0.1)
            except queue.Empty:
                if self._stop_requested.is_set():
                    self._stop_all()
                    self._release_mixer()
                    return
                self._reap_channels()
                continue
            if kind == "shutdown":
                self._stop_all()
                self._release_mixer()
                return
            if self._stop_requested.is_set():
                # 关闭兜底触发:丢弃剩余待播项并 teardown
                self._stop_all()
                self._release_mixer()
                return
            try:
                self._dispatch(kind, path)
            except Exception as e:
                self._errors.put(("AUDIO_PLAY_FAILED", f"{kind}: {type(e).__name__}"))
                self._beep()

    def _load_winsound(self):
        """懒加载标准库 winsound(仅 Windows);失败保持 None"""
        if self._winsound is None and sys.platform == "win32":
            try:
                import winsound
                self._winsound = winsound
            except Exception:
                self._winsound = None
        return self._winsound

    def _ensure_backend(self):
        if self._mixer_ready or self._pygame is False:
            return
        try:
            import pygame
            pygame.mixer.init()
            self._pygame = pygame
            self._mixer_ready = True
            self.backend = "pygame"
        except Exception as e:
            self._pygame = False
            self._errors.put(("AUDIO_UNAVAILABLE", f"pygame: {type(e).__name__}"))
            if self._load_winsound() is not None:
                self.backend = "winsound"
            else:
                self.backend = "none"

    def _drain_lower_priority(self):
        """完成派发时清掉队列里的 preview/interval,只保留 complete/shutdown"""
        kept = []
        try:
            while True:
                old = self._inbox.get_nowait()
                if old[2] in ("complete", "shutdown"):
                    kept.append(old)
        except queue.Empty:
            pass
        for old in kept:
            try:
                self._inbox.put_nowait(old)
            except queue.Full:
                pass

    def _dispatch(self, kind: str, path: Optional[str]):
        self._ensure_backend()
        if not path or not os.path.exists(path):
            if kind != "preview" or path:
                self._errors.put(("CUSTOM_SOUND_MISSING", kind))
            self._beep()
            return
        if kind == "complete":
            self._drain_lower_priority()
        # 一次只响一个:停掉当前声音再播新的(试听重复点击不重叠)
        self._stop_all()
        if self._mixer_ready:
            try:
                sound = self._pygame.mixer.Sound(path)
                channel = sound.play()
                if channel is None:
                    # 声道占满:所有类型都降级提示音并回报诊断
                    self._errors.put(("AUDIO_CHANNELS_BUSY", kind))
                    self._beep()
                    return
                self._active_channels.append((channel, sound))
                return
            except Exception as e:
                self._errors.put(("AUDIO_DECODE_FAILED", f"{type(e).__name__}"))
        # winsound 兜底:仅 WAV(解码失败时也要懒加载后重试)
        winsound = self._load_winsound()
        if winsound is not None and path.lower().endswith(".wav"):
            try:
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                return
            except Exception:
                pass
        self._beep()

    def _beep(self):
        winsound = self._load_winsound()
        if winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass

    def _reap_channels(self):
        if self._mixer_ready:
            self._active_channels = [(c, s) for c, s in self._active_channels if c.get_busy()]

    def _stop_all(self):
        if self._mixer_ready:
            for channel, _ in self._active_channels:
                try:
                    channel.stop()
                except Exception:
                    pass
            self._active_channels = []
        if self._winsound is not None:
            try:
                self._winsound.PlaySound(None, 0)
            except Exception:
                pass

    def _release_mixer(self):
        # 只有本线程(资源所有者)调用 quit,主线程从不并发触碰
        if self._mixer_ready:
            try:
                self._pygame.mixer.quit()
            except Exception:
                pass
            self._mixer_ready = False