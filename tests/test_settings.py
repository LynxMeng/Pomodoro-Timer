# -*- coding: utf-8 -*-
"""M4 设置存储测试:迁移幂等、来回转换、损坏/未知版本/写入失败。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pomodoro.settings import (  # noqa: E402
    SettingsStore, migrate_v1, export_v1, sanitize_v2, defaults,
    V2_FILENAME, V1_FILENAME,
)

TODAY = "2026-12-12"

V1_SAMPLE = {
    "default_minutes": 42,
    "sound_path": r"C:\Music\alarm.mp3",
    "interval_minutes": 5,
    "interval_enabled": False,
    "selected_builtin_sound": 0,
    "completed_date": TODAY,
    "completed_count": 3,
}


class TestMigration:
    def test_v1_to_v2_mapping(self):
        cfg = migrate_v1(V1_SAMPLE, TODAY)
        assert cfg["schema_version"] == 2
        assert cfg["timer"]["focus_minutes"] == 42
        assert cfg["timer"]["interval_minutes"] == 5
        assert cfg["timer"]["interval_enabled"] is False
        assert cfg["audio"]["selection"] == "custom"
        assert cfg["audio"]["custom_path"] == r"C:\Music\alarm.mp3"
        assert cfg["daily"] == {"date": TODAY, "count": 3}

    def test_v2_to_v1_roundtrip(self):
        cfg = migrate_v1(V1_SAMPLE, TODAY)
        back = export_v1(cfg)
        assert back == V1_SAMPLE

    def test_stale_day_count_not_inherited(self):
        raw = dict(V1_SAMPLE, completed_date="2020-01-01", completed_count=9)
        cfg = migrate_v1(raw, TODAY)
        assert cfg["daily"]["count"] == 0
        assert cfg["daily"]["date"] == TODAY

    def test_invalid_date_count_zero(self):
        raw = dict(V1_SAMPLE, completed_date="not-a-date")
        cfg = migrate_v1(raw, TODAY)
        assert cfg["daily"]["count"] == 0

    def test_bool_minutes_rejected(self):
        cfg = migrate_v1({"default_minutes": True, "interval_minutes": False}, TODAY)
        assert cfg["timer"]["focus_minutes"] == 25
        assert cfg["timer"]["interval_minutes"] == 3

    def test_sound_index_fixed_mapping(self):
        for idx, name in [(1, "ding"), (2, "bell"), (3, "alarm"), (4, "chime"), (5, "double_beep")]:
            cfg = migrate_v1({"selected_builtin_sound": idx}, TODAY)
            assert cfg["audio"]["selection"] == name
            assert export_v1(cfg)["selected_builtin_sound"] == idx


class TestStore:
    def test_fresh_install_defaults(self, tmp_path):
        store = SettingsStore(str(tmp_path), today=TODAY)
        cfg = store.load()
        assert cfg == defaults(TODAY)
        assert store.status == "OK"

    def test_migration_keeps_original_and_idempotent(self, tmp_path):
        legacy = tmp_path / V1_FILENAME
        legacy.write_text(json.dumps(V1_SAMPLE), encoding="utf-8")
        original = legacy.read_bytes()
        store = SettingsStore(str(tmp_path), legacy_path=str(legacy), today=TODAY)
        cfg1 = store.load()
        assert store.status == "MIGRATED"
        assert legacy.read_bytes() == original  # 原件不动
        v2_bytes = (tmp_path / V2_FILENAME).read_bytes()
        # 二次运行:读 v2,结果相同,不重复加计数
        store2 = SettingsStore(str(tmp_path), legacy_path=str(legacy), today=TODAY)
        cfg2 = store2.load()
        assert cfg2 == cfg1
        assert cfg2["daily"]["count"] == 3
        assert (tmp_path / V2_FILENAME).read_bytes() == v2_bytes

    def test_v2_preferred_over_legacy(self, tmp_path):
        legacy = tmp_path / V1_FILENAME
        legacy.write_text(json.dumps(V1_SAMPLE), encoding="utf-8")
        v2 = sanitize_v2({"timer": {"focus_minutes": 15}}, TODAY)
        (tmp_path / V2_FILENAME).write_text(json.dumps(v2), encoding="utf-8")
        store = SettingsStore(str(tmp_path), legacy_path=str(legacy), today=TODAY)
        cfg = store.load()
        assert cfg["timer"]["focus_minutes"] == 15

    def test_unknown_higher_version_not_overwritten(self, tmp_path):
        v2 = defaults(TODAY)
        v2["schema_version"] = 99
        path = tmp_path / V2_FILENAME
        path.write_text(json.dumps(v2), encoding="utf-8")
        original = path.read_bytes()
        store = SettingsStore(str(tmp_path), today=TODAY)
        cfg = store.load()
        assert store.status == "UNKNOWN_VERSION"
        assert cfg["timer"]["focus_minutes"] == 25  # 默认值运行
        assert path.read_bytes() == original       # 不覆盖
        # 回归:首次普通保存/导出也不得覆盖高版本原件
        assert store.save(cfg) is False
        assert path.read_bytes() == original
        legacy = tmp_path / V1_FILENAME
        store.legacy_path = str(legacy)
        assert store.export_legacy(cfg) is False
        assert not legacy.exists()

    def test_corrupt_v2_preserved(self, tmp_path):
        path = tmp_path / V2_FILENAME
        path.write_text("{broken json", encoding="utf-8")
        store = SettingsStore(str(tmp_path), today=TODAY)
        cfg = store.load()
        assert store.status == "CORRUPT"
        assert cfg == defaults(TODAY)
        assert path.read_text(encoding="utf-8") == "{broken json"
        # 回归:保存不得把损坏原件替换成默认值
        assert store.save(cfg) is False
        assert path.read_text(encoding="utf-8") == "{broken json"

    def test_corrupt_v1_preserved(self, tmp_path):
        legacy = tmp_path / V1_FILENAME
        legacy.write_text("Infinity everywhere {{{", encoding="utf-8")
        store = SettingsStore(str(tmp_path), legacy_path=str(legacy), today=TODAY)
        cfg = store.load()
        assert store.status == "CORRUPT"
        assert cfg == defaults(TODAY)

    def test_save_atomic_and_readback(self, tmp_path):
        store = SettingsStore(str(tmp_path), today=TODAY)
        cfg = store.load()
        cfg["timer"]["focus_minutes"] = 33
        assert store.save(cfg) is True
        saved = json.loads((tmp_path / V2_FILENAME).read_text(encoding="utf-8"))
        assert saved["timer"]["focus_minutes"] == 33
        assert not list(tmp_path.glob("*.tmp"))  # 无残留临时文件

    def test_save_failure_keeps_data_for_retry(self, tmp_path):
        store = SettingsStore(str(tmp_path), today=TODAY)
        cfg = store.load()
        cfg["daily"]["count"] = 7
        # 用目录占位 v2 文件使写入失败
        (tmp_path / V2_FILENAME).mkdir()
        assert store.save(cfg) is False
        assert store.status == "SETTINGS_WRITE_FAILED"
        assert cfg["daily"]["count"] == 7  # 内存快照保留
        (tmp_path / V2_FILENAME).rmdir()
        assert store.save(cfg) is True
        assert store.status == "OK"

    def test_no_storage_session_defaults(self):
        store = SettingsStore("", today=TODAY)
        cfg = store.load()
        assert store.status == "NO_STORAGE"
        assert cfg == defaults(TODAY)
        assert store.save(cfg) is False

    def test_export_legacy_backs_up_original(self, tmp_path):
        legacy = tmp_path / V1_FILENAME
        legacy.write_text(json.dumps(V1_SAMPLE), encoding="utf-8")
        store = SettingsStore(str(tmp_path), legacy_path=str(legacy), today=TODAY)
        cfg = migrate_v1(V1_SAMPLE, TODAY)
        cfg["daily"]["count"] = 5
        assert store.export_legacy(cfg) is True
        exported = json.loads(legacy.read_text(encoding="utf-8"))
        assert exported["completed_count"] == 5  # 快照,不相加
        backup = json.loads((tmp_path / (V1_FILENAME + ".bak")).read_text(encoding="utf-8"))
        assert backup == V1_SAMPLE

class TestBreakSettings:
    def test_defaults_include_break_config(self):
        cfg = defaults(TODAY)
        assert cfg["timer"]["short_break_minutes"] == 5
        assert cfg["timer"]["long_break_minutes"] == 15
        assert cfg["timer"]["long_break_interval"] == 4

    def test_sanitize_break_config_and_invalid_fallback(self):
        cfg = sanitize_v2({"timer": {
            "short_break_minutes": 8,
            "long_break_minutes": 20,
            "long_break_interval": 6,
        }}, TODAY)
        assert cfg["timer"]["short_break_minutes"] == 8
        assert cfg["timer"]["long_break_minutes"] == 20
        assert cfg["timer"]["long_break_interval"] == 6

        bad = sanitize_v2({"timer": {
            "short_break_minutes": 0,
            "long_break_minutes": True,
            "long_break_interval": 1000,
        }}, TODAY)
        assert bad["timer"]["short_break_minutes"] == 5
        assert bad["timer"]["long_break_minutes"] == 15
        assert bad["timer"]["long_break_interval"] == 4

    def test_accept_long_break_every_alias(self):
        cfg = sanitize_v2({"timer": {"long_break_every": 3}}, TODAY)
        assert cfg["timer"]["long_break_interval"] == 3

    def test_v1_migration_uses_break_defaults_and_export_unchanged(self):
        cfg = migrate_v1(V1_SAMPLE, TODAY)
        assert cfg["timer"]["short_break_minutes"] == 5
        assert cfg["timer"]["long_break_minutes"] == 15
        assert cfg["timer"]["long_break_interval"] == 4
        assert export_v1(cfg) == V1_SAMPLE
