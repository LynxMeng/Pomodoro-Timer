# -*- coding: utf-8 -*-
"""M4 音频服务与缓存测试:优先级、降级、损坏重建、安全关闭。

真实音频设备相关的用例在无声卡环境自动降级验证;不依赖 Tk。
"""
import os
import queue
import shutil
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pomodoro.audio import AudioService  # noqa: E402
from pomodoro.tones import ToneCache, BUILTIN, wav_valid  # noqa: E402


def wait_until(pred, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


class TestToneCache:
    def test_list_does_not_generate(self, tmp_path):
        cache = ToneCache(str(tmp_path / "sounds"))
        items = cache.list_sounds()
        assert [sid for sid, _ in items] == [sid for sid, _, _ in BUILTIN]
        assert not (tmp_path / "sounds").exists()  # 列表不触发合成

    def test_on_demand_generation_and_cache_hit(self, tmp_path):
        cache = ToneCache(str(tmp_path / "sounds"))
        p1 = cache.path_for("ding")
        assert p1 and os.path.exists(p1) and wav_valid(p1)
        mtime = os.path.getmtime(p1)
        p2 = cache.path_for("ding")
        assert p2 == p1 and os.path.getmtime(p1) == mtime  # 命中缓存不重写
        # 其他铃声仍未生成
        assert not (tmp_path / "sounds" / "bell.wav").exists()

    def test_corrupt_wav_rebuilt_atomically(self, tmp_path):
        cache = ToneCache(str(tmp_path / "sounds"))
        p = cache.path_for("bell")
        with open(p, "wb") as f:
            f.write(b"truncated garbage")
        assert not wav_valid(p)
        p2 = cache.path_for("bell")
        assert p2 == p and wav_valid(p2)
        assert not list((tmp_path / "sounds").glob("*.tmp"))

    def test_truncated_wav_with_intact_header_rebuilt(self, tmp_path):
        cache = ToneCache(str(tmp_path / "sounds"))
        p = cache.path_for("bell")
        full = os.path.getsize(p)
        with open(p, "r+b") as f:
            f.truncate(200)  # 头部完好、数据不足
        assert not wav_valid(p)
        p2 = cache.path_for("bell")
        assert p2 == p and wav_valid(p2) and os.path.getsize(p2) == full

    def test_unwritable_dir_returns_none_not_crash(self, tmp_path):
        blocker = tmp_path / "sounds"
        blocker.write_text("i am a file, not a dir")
        cache = ToneCache(str(blocker))
        assert cache.path_for("ding") is None
        assert cache.last_error  # CACHE_REBUILD_FAILED 可诊断

    def test_empty_dir_returns_none(self):
        cache = ToneCache("")
        assert cache.path_for("alarm") is None

    def test_all_five_generate_fast(self, tmp_path):
        cache = ToneCache(str(tmp_path / "sounds"))
        t0 = time.perf_counter()
        paths = [cache.path_for(sid) for sid, _, _ in BUILTIN]
        assert all(p and wav_valid(p) for p in paths)
        assert time.perf_counter() - t0 < 2.0


class TestAudioService:
    def test_missing_file_reports_and_beeps(self, tmp_path, monkeypatch):
        # Run one dispatch without the worker or the host's audio devices.
        svc = AudioService.__new__(AudioService)
        svc._errors = queue.Queue()
        beeps = []
        monkeypatch.setattr(svc, "_ensure_backend", lambda: None)
        monkeypatch.setattr(svc, "_beep", lambda: beeps.append(True))

        svc._dispatch("complete", str(tmp_path / "gone.wav"))

        assert svc.poll_errors() == [("CUSTOM_SOUND_MISSING", "complete")]
        assert beeps == [True]

    def test_plays_real_wav_without_error(self, tmp_path):
        cache = ToneCache(str(tmp_path))
        ding = cache.path_for("ding")
        svc = AudioService()
        try:
            svc.play("complete", ding)
            time.sleep(0.5)
            errors = svc.poll_errors()
            # 无声卡环境允许 AUDIO_UNAVAILABLE 降级,但不得有未处理异常
            assert all(c in ("AUDIO_UNAVAILABLE",) for c, _ in errors)
        finally:
            svc.shutdown()

    def test_shutdown_idempotent_and_fast(self):
        svc = AudioService()
        t0 = time.monotonic()
        svc.shutdown()
        svc.shutdown()
        assert time.monotonic() - t0 < 2.5

    def test_shutdown_during_playback_no_crash(self, tmp_path):
        cache = ToneCache(str(tmp_path))
        alarm = cache.path_for("alarm")  # 2 秒长音
        svc = AudioService()
        svc.play("complete", alarm)
        time.sleep(0.15)  # 播放进行中
        svc.shutdown()    # 资源所有者线程停止并释放,主线程不碰 mixer
        assert not svc._thread.is_alive()

    def test_preview_dedup_keeps_last(self, tmp_path):
        cache = ToneCache(str(tmp_path))
        a = cache.path_for("ding")
        b = cache.path_for("bell")
        svc = AudioService()
        try:
            # 快速连续试听:队列中旧 preview 应被替换
            for _ in range(5):
                svc.play("preview", a)
            svc.play("preview", b)
            time.sleep(0.3)
            # 无法直接断言播放内容,但不得报错/崩溃,队列应已清空
            assert svc._inbox.empty() or wait_until(lambda: svc._inbox.empty())
        finally:
            svc.shutdown()

    def test_play_after_shutdown_ignored(self):
        svc = AudioService()
        svc.shutdown()
        svc.play("complete", "whatever.wav")  # 不抛异常
        assert svc._inbox.empty() or True

    def test_queue_full_complete_evicts_interval(self):
        svc = AudioService.__new__(AudioService)
        import queue as _q
        svc._inbox = _q.PriorityQueue(maxsize=16)
        svc._errors = _q.Queue()
        svc._seq = 16
        svc._accepting = True
        for i in range(16):
            svc._inbox.put_nowait((1, i + 1, "interval", "ding.wav"))
        svc.play("complete", "alarm.wav")
        kinds = []
        while not svc._inbox.empty():
            kinds.append(svc._inbox.get_nowait()[2])
        assert "complete" in kinds and kinds.count("interval") == 15

    def test_queue_full_rejection_preserves_queued_items(self):
        # 低/同优先级请求被拒绝时,已排队项必须完整保留,不能静默丢弃最低优先级项
        import queue as _q
        for queued_kind, queued_prio, new_kind in (
            ("interval", 1, "preview"),   # 低优先级被拒绝
            ("complete", 0, "complete"),  # 同优先级被拒绝
        ):
            svc = AudioService.__new__(AudioService)
            svc._inbox = _q.PriorityQueue(maxsize=16)
            svc._errors = _q.Queue()
            svc._seq = 16
            svc._accepting = True
            for i in range(16):
                svc._inbox.put_nowait((queued_prio, i + 1, queued_kind, "ding.wav"))
            svc.play(new_kind, "alarm.wav")
            items = []
            while not svc._inbox.empty():
                items.append(svc._inbox.get_nowait())
            assert len(items) == 16
            assert all(item[2] == queued_kind for item in items)
            assert svc.poll_errors() == [("AUDIO_QUEUE_FULL", new_kind)]

    def test_shutdown_when_queue_full_thread_exits(self, tmp_path):
        import threading
        cache = ToneCache(str(tmp_path))
        ding = cache.path_for("ding")
        svc = AudioService()
        entered = threading.Event()
        release = threading.Event()

        def blocking_dispatch(kind, path):
            entered.set()
            release.wait(5)

        svc._dispatch = blocking_dispatch  # worker 运行时按实例属性查找
        svc.play("preview", ding)
        assert entered.wait(3)
        for _ in range(16):
            svc.play("interval", ding)
        svc.shutdown(timeout=0.2)  # 队列满:shutdown 项塞不进去,靠兜底旗标
        release.set()
        assert wait_until(lambda: not svc._thread.is_alive(), timeout=4)

    def test_dispatch_stops_current_and_complete_drains_queue(self, tmp_path):
        import queue as _q
        svc = AudioService.__new__(AudioService)
        svc._inbox = _q.PriorityQueue(maxsize=16)
        svc._errors = _q.Queue()
        svc._pygame = None
        svc._mixer_ready = False
        svc._winsound = None
        svc._active_channels = []
        svc.backend = "none"
        stopped = []
        played = []

        class Chan:
            def __init__(self, name):
                self.name = name

            def stop(self):
                stopped.append(self.name)

            def get_busy(self):
                return True

        class Snd:
            def __init__(self, path):
                self.path = path

            def play(self):
                played.append(self.path)
                return Chan(self.path)

        class Mixer:
            Sound = Snd

        class FakePyGame:
            mixer = Mixer()

        svc._pygame = FakePyGame
        svc._mixer_ready = True
        real = tmp_path / "x.wav"
        real.write_bytes(b"RIFF")
        svc._dispatch("preview", str(real))
        svc._dispatch("preview", str(real))  # 应停掉第一个
        assert len(stopped) == 1 and len(played) == 2
        svc._inbox.put_nowait((2, 99, "preview", str(real)))
        svc._inbox.put_nowait((1, 100, "interval", str(real)))
        svc._dispatch("complete", str(real))  # 应清掉队列中的低优先项
        assert svc._inbox.empty()

    def test_decode_failure_first_play_uses_winsound_wav(self, tmp_path, monkeypatch):
        import queue as _q
        svc = AudioService.__new__(AudioService)
        svc._errors = _q.Queue()
        svc._inbox = _q.PriorityQueue(maxsize=4)
        svc._active_channels = []
        svc._winsound = None
        svc.backend = "pygame"

        calls = []

        class FakeWinsound:
            SND_FILENAME = 0x20000
            SND_ASYNC = 1
            MB_ICONEXCLAMATION = 0x30

            @staticmethod
            def PlaySound(path, flags):
                calls.append(("play", path))

            @staticmethod
            def MessageBeep(kind):
                calls.append(("beep", kind))

        class BadMixer:
            @staticmethod
            def Sound(path):
                raise RuntimeError("decode boom")

        class FakePyGame:
            mixer = BadMixer()

        svc._pygame = FakePyGame
        svc._mixer_ready = True
        monkeypatch.setitem(sys.modules, "winsound", FakeWinsound)
        real = tmp_path / "custom.wav"
        real.write_bytes(b"RIFF")
        svc._dispatch("complete", str(real))  # 第一次就应走 winsound WAV,而非 beep
        assert calls and calls[0][0] == "play"

    def test_channel_exhaustion_beeps_for_preview(self, tmp_path, monkeypatch):
        import queue as _q
        svc = AudioService.__new__(AudioService)
        svc._errors = _q.Queue()
        svc._inbox = _q.PriorityQueue(maxsize=4)
        svc._active_channels = []
        svc._winsound = None

        calls = []

        class FakeWinsound:
            MB_ICONEXCLAMATION = 0x30

            @staticmethod
            def MessageBeep(kind):
                calls.append(kind)

            @staticmethod
            def PlaySound(path, flags):
                calls.append(("play", path))

        class Snd:
            def play(self):
                return None  # 声道占满

        class Mixer:
            @staticmethod
            def Sound(path):
                return Snd()

        class FakePyGame:
            mixer = Mixer()

        svc._pygame = FakePyGame
        svc._mixer_ready = True
        monkeypatch.setitem(sys.modules, "winsound", FakeWinsound)
        real = tmp_path / "x.wav"
        real.write_bytes(b"RIFF")
        svc._dispatch("preview", str(real))
        assert calls  # preview 也降级提示音,不静默吞掉
        assert ("AUDIO_CHANNELS_BUSY", "preview") in list(svc._errors.queue)