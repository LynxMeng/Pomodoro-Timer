# -*- coding: utf-8 -*-
"""设置存储(方案第5节):字段校验、v1/v2 迁移、原子保存、兼容导出。

- v2 文件 settings.v2.json 优先;不存在时读旧程序目录 pomodoro_config.json
- 迁移只读旧文件,不改动原件;二次迁移结果幂等,不重复加计数
- 未知更高版本:保留原件、用默认值运行,不覆盖
- 保存失败:内存数据保留供重试,返回 False 由上层显示可见提示
- export_v1:回退旧版时把 v2 反向映射为旧七字段(当天次数取快照,不相加)
"""
import json
import os
import tempfile
from datetime import date
from typing import Optional, Tuple

from .domain import (
    DEFAULT_SHORT_BREAK_MINUTES,
    DEFAULT_LONG_BREAK_MINUTES,
    DEFAULT_LONG_BREAK_INTERVAL,
)

SCHEMA_VERSION = 2
V2_FILENAME = "settings.v2.json"
V1_FILENAME = "pomodoro_config.json"

# 固定映射:不依赖界面列表顺序
SOUND_IDS = {0: "custom", 1: "ding", 2: "bell", 3: "alarm", 4: "chime", 5: "double_beep"}
SOUND_INDEX = {name: idx for idx, name in SOUND_IDS.items()}

DEFAULT_MINUTES = 25
DEFAULT_INTERVAL = 3
DEFAULT_SHORT_BREAK = DEFAULT_SHORT_BREAK_MINUTES
DEFAULT_LONG_BREAK = DEFAULT_LONG_BREAK_MINUTES
DEFAULT_LONG_BREAK_EVERY = DEFAULT_LONG_BREAK_INTERVAL


def _clamp_int(value, default, lo, hi):
    if isinstance(value, bool):  # 拒绝把布尔当分钟
        return default
    try:
        v = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return v if lo <= v <= hi else default


def _valid_date(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def defaults(today: Optional[str] = None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "timer": {
            "focus_minutes": DEFAULT_MINUTES,
            "interval_minutes": DEFAULT_INTERVAL,
            "interval_enabled": True,
            "short_break_minutes": DEFAULT_SHORT_BREAK,
            "long_break_minutes": DEFAULT_LONG_BREAK,
            "long_break_interval": DEFAULT_LONG_BREAK_EVERY,
        },
        "audio": {"selection": "alarm", "custom_path": ""},
        "daily": {"date": today or date.today().isoformat(), "count": 0},
    }


def sanitize_v2(raw: dict, today: Optional[str] = None) -> dict:
    """逐字段校验 v2 数据;非法值回退默认。"""
    cfg = defaults(today)
    if not isinstance(raw, dict):
        return cfg
    timer = raw.get("timer") or {}
    if isinstance(timer, dict):
        cfg["timer"]["focus_minutes"] = _clamp_int(timer.get("focus_minutes"), DEFAULT_MINUTES, 1, 999)
        cfg["timer"]["interval_minutes"] = _clamp_int(timer.get("interval_minutes"), DEFAULT_INTERVAL, 1, 999)
        if isinstance(timer.get("interval_enabled"), bool):
            cfg["timer"]["interval_enabled"] = timer["interval_enabled"]
        cfg["timer"]["short_break_minutes"] = _clamp_int(
            timer.get("short_break_minutes"), DEFAULT_SHORT_BREAK, 1, 999)
        cfg["timer"]["long_break_minutes"] = _clamp_int(
            timer.get("long_break_minutes"), DEFAULT_LONG_BREAK, 1, 999)
        long_break_raw = timer.get(
            "long_break_interval",
            timer.get("long_break_every", DEFAULT_LONG_BREAK_EVERY),
        )
        cfg["timer"]["long_break_interval"] = _clamp_int(
            long_break_raw, DEFAULT_LONG_BREAK_EVERY, 1, 999)
    audio = raw.get("audio") or {}
    if isinstance(audio, dict):
        sel = audio.get("selection")
        if isinstance(sel, str) and sel in SOUND_INDEX:
            cfg["audio"]["selection"] = sel
        if isinstance(audio.get("custom_path"), str):
            cfg["audio"]["custom_path"] = audio["custom_path"]
    daily = raw.get("daily") or {}
    if isinstance(daily, dict):
        if _valid_date(daily.get("date")):
            cfg["daily"]["date"] = daily["date"]
            cfg["daily"]["count"] = _clamp_int(daily.get("count"), 0, 0, 10**9)
        # 日期无效:保持今天 + 0(不继承可疑计数)
    return cfg


def migrate_v1(raw: dict, today: Optional[str] = None) -> dict:
    """旧七字段 -> v2。只读取,不改动原文件。"""
    cfg = defaults(today)
    if not isinstance(raw, dict):
        return cfg
    cfg["timer"]["focus_minutes"] = _clamp_int(raw.get("default_minutes"), DEFAULT_MINUTES, 1, 999)
    cfg["timer"]["interval_minutes"] = _clamp_int(raw.get("interval_minutes"), DEFAULT_INTERVAL, 1, 999)
    if isinstance(raw.get("interval_enabled"), bool):
        cfg["timer"]["interval_enabled"] = raw["interval_enabled"]
    idx = _clamp_int(raw.get("selected_builtin_sound"), 3, 0, 5)
    cfg["audio"]["selection"] = SOUND_IDS[idx]
    if isinstance(raw.get("sound_path"), str):
        cfg["audio"]["custom_path"] = raw["sound_path"]
    # 仅继承当天有效非负计数;跨日或日期无效归零
    if _valid_date(raw.get("completed_date")) and raw["completed_date"] == (today or date.today().isoformat()):
        cfg["daily"]["date"] = raw["completed_date"]
        cfg["daily"]["count"] = _clamp_int(raw.get("completed_count"), 0, 0, 10**9)
    return cfg


def export_v1(cfg: dict) -> dict:
    """v2 -> 旧七字段(回退兼容导出)。当天次数取当前快照,不相加。"""
    cfg = sanitize_v2(cfg)
    return {
        "default_minutes": cfg["timer"]["focus_minutes"],
        "sound_path": cfg["audio"]["custom_path"],
        "interval_minutes": cfg["timer"]["interval_minutes"],
        "interval_enabled": cfg["timer"]["interval_enabled"],
        "selected_builtin_sound": SOUND_INDEX[cfg["audio"]["selection"]],
        "completed_date": cfg["daily"]["date"],
        "completed_count": cfg["daily"]["count"],
    }


def _atomic_write(path: str, data: dict) -> bool:
    tmp_path = None
    try:
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
        # 读回校验
        with open(path, "r", encoding="utf-8") as f:
            json.load(f)
        return True
    except Exception:
        return False
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


class SettingsStore:
    """v2 优先、v1 兼容迁移的原子设置存储。

    status 记录最近一次加载/保存的诊断码,供界面显示可操作提示:
    OK / MIGRATED / UNKNOWN_VERSION / CORRUPT / SETTINGS_WRITE_FAILED / NO_STORAGE
    """

    def __init__(self, directory: str, legacy_path: Optional[str] = None,
                 today: Optional[str] = None):
        self.directory = directory
        self.legacy_path = legacy_path
        self.today = today
        self.status = "OK"
        self.last_error = ""
        self._preserve_v2 = False  # 未知版本/损坏的 v2 原件保护:禁止任何覆盖写入

    @property
    def v2_path(self) -> str:
        return os.path.join(self.directory, V2_FILENAME) if self.directory else ""

    def load(self) -> dict:
        today = self.today or date.today().isoformat()
        # 1) v2 优先
        if self.v2_path and os.path.exists(self.v2_path):
            try:
                with open(self.v2_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                version = raw.get("schema_version") if isinstance(raw, dict) else None
                if isinstance(version, int) and version > SCHEMA_VERSION:
                    self.status = "UNKNOWN_VERSION"  # 保留原件,不覆盖
                    self._preserve_v2 = True
                    return defaults(today)
                self.status = "OK"
                return sanitize_v2(raw, today)
            except Exception as e:
                self.status = "CORRUPT"  # 保留原件,不静默覆盖
                self._preserve_v2 = True
                self.last_error = str(e)
                return defaults(today)
        # 2) 旧文件迁移(原件不动)
        if self.legacy_path and os.path.exists(self.legacy_path):
            try:
                with open(self.legacy_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                cfg = migrate_v1(raw, today)
                if self.directory and _atomic_write(self.v2_path, cfg):
                    self.status = "MIGRATED"
                else:
                    self.status = "SETTINGS_WRITE_FAILED"
                return cfg
            except Exception as e:
                self.status = "CORRUPT"
                self.last_error = str(e)
                return defaults(today)
        # 3) 全新安装
        self.status = "OK" if self.directory else "NO_STORAGE"
        return defaults(today)

    def save(self, config: dict) -> bool:
        if not self.directory:
            self.status = "NO_STORAGE"
            return False
        if self._preserve_v2 or self.status == "UNKNOWN_VERSION":
            # 高版本/损坏原件零容忍:拒绝覆盖,状态保持以便界面提示保存失败
            return False
        cfg = sanitize_v2(config, self.today)
        ok = _atomic_write(self.v2_path, cfg)
        if not ok:
            self.status = "SETTINGS_WRITE_FAILED"
        elif self.status == "SETTINGS_WRITE_FAILED":
            self.status = "OK"
        return ok

    def export_legacy(self, config: dict) -> bool:
        """回退兼容导出:先备份旧文件再替换;失败保留两份原件。"""
        if not self.legacy_path or self._preserve_v2 or self.status == "UNKNOWN_VERSION":
            return False
        data = export_v1(config)
        try:
            if os.path.exists(self.legacy_path):
                backup = self.legacy_path + ".bak"
                with open(self.legacy_path, "r", encoding="utf-8") as f:
                    original = f.read()
                with open(backup, "w", encoding="utf-8") as f:
                    f.write(original)
            return _atomic_write(self.legacy_path, data)
        except Exception:
            return False