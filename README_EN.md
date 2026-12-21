# 🍅 Pomodoro Timer

A clean, modern Pomodoro desktop app built with Python + Tkinter, designed for Windows 11.

![Python Version](https://img.shields.io/badge/Python-3.10+-blue.svg)
![Platform](https://img.shields.io/badge/Platform-Windows%2011-0078D6.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

---

## ✨ Features

- 🕐 **Custom Time**: Set countdown from 1-999 minutes
- ⚡ **Quick Buttons**: 15/20/25/30/45/60 minute presets
- ▶️ **Start/Pause**: One-click control
- 🔄 **Reset**: Reset anytime
- 🔊 **Built-in Sounds**: 5 notification sounds (Ding, Bell, Alarm, Chime, Double Beep)
- 🔔 **Interval Reminders**: Play "ding" every N minutes (default: 3 min)
- 🎵 **Custom Sound**: Use your own MP3/WAV/OGG/FLAC files
- 📊 **Progress Bar**: Visual countdown progress
- 💾 **Auto-save Settings**: Remembers your preferences; corrupted configs self-heal to defaults
- ☕ **Break Stages & Rounds**: Focus automatically flows into a short break (long break every 4th round), and breaks return to focus-ready; break lengths and long-break cadence are configurable (default 5 / 15 min, every 4 rounds), and only completed focus sessions count toward the daily total
- 🍅 **Daily Focus Counter**: Tracks completed pomodoros per day, auto-resets at midnight
- ⌨️ **Shortcuts**: Space to start/pause, ESC to reset (suppressed while typing in inputs)
- 🎨 **Modern Dark UI**: Beautiful dark theme design

---

## 📁 Project Structure

```
Pomodoro Timer/
├── pomodoro_timer.py    # Composition root: DPI, assembly, main loop
├── pomodoro/            # Layered architecture package
│   ├── domain.py        # Pure timer state machine (testable headless)
│   ├── controller.py    # Command serialization, completion, daily count
│   ├── ports.py         # Clock/Scheduler/Settings/Audio interfaces
│   ├── tk_view.py       # Tk view: widgets, input, shortcuts, rendering
│   ├── tk_scheduler.py  # after/after_cancel adapter
│   ├── settings.py      # v2 settings + v1 migration + atomic save
│   ├── paths.py         # App-dir / user-dir resolution
│   ├── audio.py         # Audio service: priority queue, fallback, shutdown
│   └── tones.py         # WAV synthesis & cache (on-demand, self-healing)
├── sounds.py            # Compatibility shim (implementation in pomodoro/tones.py)
├── tests/               # Automated tests (fake clock/scheduler + Tk smoke)
├── build.bat            # One-click build script
├── PomodoroTimer.spec   # PyInstaller config file
├── requirements.txt     # Python dependencies
├── requirements.lock.txt# Pinned release build environment
├── README.md            # Chinese documentation
└── README_EN.md         # English documentation (this file)
```

Runtime data (git-ignored): `settings.v2.json` and `sounds\` are created
under `%LOCALAPPDATA%\PomodoroTimer\` by default; portable mode (legacy
config or `pomodoro_portable.flag` next to the app) keeps them beside the app.

---

## 🔧 Requirements

### Python Version

- **Python 3.10+** (CI verifies 3.10 and 3.14; older versions are untested and pygame-ce wheels target newer Python)
- Check version: `python --version`

### Operating System

- Windows 10 / Windows 11

### Dependencies

| Library     | Purpose                      | Required                     |
| ----------- | ---------------------------- | ---------------------------- |
| `tkinter`   | GUI framework                | ✅ Yes (bundled with Python) |
| `pygame-ce` | Audio playback (recommended) | ⭕ Optional                  |
| `winsound`  | Audio fallback               | ✅ Bundled with Windows      |

> **Notes**:
> - `tkinter` is included with Python on Windows by default.
> - `pygame-ce` is the community fork of `pygame` with an identical API (same `import pygame`), actively maintained, and ships prebuilt wheels for new Python versions (3.13/3.14+). **Do not install it alongside the original pygame.**
> - With no audio library installed, the app falls back to the stdlib `winsound` on Windows (WAV files play normally; other formats degrade to the system beep).

---

## 🚀 Installation & Running

### Step 1: Install Python

Download from https://www.python.org/downloads/

- ✅ Check "Add Python to PATH" during installation

### Step 2: Install Audio Library

```bash
# Recommended (supports new Python versions)
pip install pygame-ce

# OR install from the dependency list
pip install -r requirements.txt
```

### Step 3: Run the App

```bash
# Replace with your actual project directory (the cloned/extracted Pomodoro-Timer folder)
cd path\to\Pomodoro-Timer
python pomodoro_timer.py
```

Or simply double-click `pomodoro_timer.py`.

---

## 📖 How to Use

1. **Set Time**: Enter minutes or click a quick button (15/20/25/30/45/60)
2. **Set Sound**: Choose from built-in sounds or select a custom file
3. **Enable Interval Reminder**: Check the box and set reminder interval (default: 3 min)
4. **Start**: Click "▶ 开始" (Start) button
5. **Pause/Resume**: Click "⏸ 暂停" (Pause) / "▶ 继续" (Continue)
6. **Reset**: Click "⟲ 重置" (Reset)
7. **Timer Complete**: Sound plays and notification appears

---

## ⚙️ Configuration

The app saves settings to `settings.v2.json` (schema version 2), under
`%LOCALAPPDATA%\PomodoroTimer\` by default, or beside the app in portable mode:

```json
{
  "schema_version": 2,
  "timer": {
    "focus_minutes": 25,
    "interval_minutes": 3,
    "interval_enabled": true,
    "short_break_minutes": 5,
    "long_break_minutes": 15,
    "long_break_interval": 4
  },
  "audio": {
    "selection": "alarm",
    "custom_path": "C:\\Users\\User\\Music\\alarm.mp3"
  },
  "daily": { "date": "2026-12-12", "count": 4 }
}
```

| Setting                   | Description                                          |
| ------------------------- | ---------------------------------------------------- |
| `timer.focus_minutes`     | Default countdown minutes (1-999)                    |
| `timer.interval_minutes`  | Minutes between interval reminders (1-999)           |
| `timer.interval_enabled`  | Enable/disable interval reminders                    |
| `timer.short_break_minutes` | Short break length in minutes (1-999, default 5)  |
| `timer.long_break_minutes`  | Long break length in minutes (1-999, default 15)  |
| `timer.long_break_interval` | Rounds between long breaks (1-999, default 4)     |
| `audio.selection`         | Stable ID: custom/ding/bell/alarm/chime/double_beep  |
| `audio.custom_path`       | Full custom sound path (kept even if file is missing)|
| `daily.date` / `daily.count` | Today's focus count (auto-resets at midnight)     |

**Legacy compatibility**: on first run the old `pomodoro_config.json` is
migrated automatically (original preserved, idempotent, same-day count only);
on exit the settings are exported back to the legacy format so rolling back to
an older EXE keeps your preferences. Corrupt or unknown-newer-version files are
preserved and defaults are used instead of silently overwriting. If a save
fails, the status bar shows "本次设置未保存" and in-memory data is kept for retry.

---

## 🔊 Audio Support

### Supported Formats

- MP3 (`.mp3`)
- WAV (`.wav`)
- OGG (`.ogg`)
- FLAC (`.flac`)

### Audio Library Comparison

| Library     | Pros                                        | Cons                |
| ----------- | ------------------------------------------- | ------------------- |
| `pygame-ce` | Powerful, many formats, new Python support  | Larger size (~10MB) |
| `winsound`  | Windows stdlib, zero dependencies           | WAV only            |

> **Recommendation**: Use `pygame-ce` (`pip install pygame-ce`) for better stability. The original `pygame` may lack prebuilt wheels for recent Python versions.

### Fallback

If pygame is not installed, or a file fails to decode/play, the app falls back automatically: WAV files play via `winsound`, everything else uses the Windows system beep — reminders are never silently lost.

---

## 📦 Build Standalone EXE

### Method 1: One-Click Build (Recommended)

Double-click `build.bat` to automatically build the executable.

### Method 2: Manual Build

#### Step 1: Install PyInstaller

```bash
pip install pyinstaller
```

#### Step 2: Build

```bash
# Replace with your actual project directory
cd path\to\Pomodoro-Timer

# Using spec file (recommended)
pyinstaller PomodoroTimer.spec --clean

# OR using command line
pyinstaller --onefile --windowed --name "PomodoroTimer" --add-data "sounds.py;." pomodoro_timer.py
```

#### Step 3: Get the Result

```
dist\PomodoroTimer.exe
```

### Build Parameters

| Parameter    | Description                                      |
| ------------ | ------------------------------------------------ |
| `--onefile`  | Bundle into single EXE                           |
| `--windowed` | No console window (required for GUI)             |
| `--name`     | Output filename                                  |
| `--icon`     | App icon (optional, e.g., `--icon=pomodoro.ico`) |
| `--clean`    | Clean temp files before build                    |

### After Building

1. **First Run**: By default creates `settings.v2.json` and a `sounds/` folder under `%LOCALAPPDATA%\PomodoroTimer\`; beside the EXE only in portable mode (a `pomodoro_portable.flag` or legacy `pomodoro_config.json` next to the EXE)
2. **Distribution**: Just copy the EXE file, no Python needed
3. **File Size**: ~30 MB (includes pygame)

---

## ❓ Troubleshooting

### Q: App fails to start with tkinter error

**Solution**: Reinstall Python and ensure "tcl/tk and IDLE" is selected.

### Q: Sound doesn't play

**Possible causes**:

1. No `pygame-ce` installed (only WAV plays via winsound in that case)
2. File path contains non-ASCII characters
3. Unsupported audio format

**Solution**:

1. Run `pip install pygame-ce`
2. Move audio file to ASCII-only path
3. Use MP3 or WAV format

### Q: UI looks blurry (high DPI)

The app enables DPI awareness. If still blurry: Right-click Python → Properties → Compatibility → High DPI settings → Override.

### Q: EXE crashes on startup

**Solution**: Run from command line to see error:

```bash
cd dist
PomodoroTimer.exe
```

### Q: Antivirus flags the EXE

This is common with PyInstaller. **Solution**: Add to whitelist or use code signing.

---

## 📝 Technical Details

- **Architecture**: pure timer state machine (domain) → application controller → Tk view; system capabilities injected through ports. Timer rules are testable without a window or sound card
- **Timer**: integer-nanosecond monotonic deadline; `after(200ms)` only wakes the loop, rounding happens at render time; pause samples exact remaining at click time — repeated pauses add zero drift; generation + session-id guards invalidate stale callbacks
- **Interval reminders**: fire on integer multiples of effective focus time with index dedup; skipping nodes reminds only the latest; disabled periods advance the index without catch-up; never fired during breaks
- **Break stages**: the pure state machine tracks FOCUS / SHORT_BREAK / LONG_BREAK and completed rounds; focus completion auto-starts a short break (long every Nth round), break completion returns to focus-ready; only completed focus sessions count toward the daily total
- **Config Storage**: v2 JSON, atomic write + readback; idempotent v1 migration (original preserved) and rollback export; single-instance mutex
- **Audio service**: one owner thread with a bounded priority queue (complete > interval > preview, preview dedup); pygame → winsound(WAV) → system beep degradation; mixer released only by the owner thread on shutdown
- **Sound cache**: on-demand generation, WAV structure validation, atomic rebuild of corrupt files; unwritable cache skips synthesis instead of blocking startup
- **System Integration**: Windows Per-Monitor DPI awareness (set before window creation with correct 64-bit pseudo-handle); window auto-sizes to content so high-DPI scaling cannot clip buttons

## 🧪 Testing

```bash
python -m pip install -r requirements.lock.txt
python -m pytest tests/ -q
```

- `test_timer.py`: every transition-table row (fake clock, no real waits)
- `test_controller.py`: stale/reordered callbacks, dialog reentry, midnight rollover, save-failure retry, close semantics
- `test_settings.py`: v1↔v2 roundtrip, idempotent migration, corrupt/unknown-version protection
- `test_audio.py`: priority, degradation, corrupt-cache rebuild, safe shutdown mid-playback
- `test_tk_smoke.py`: real-window smoke tests (requires a Windows desktop)

CI (`.github/workflows/ci.yml`): logic tests on Windows (Python 3.10/3.14 matrix) + Tk smoke + PyInstaller build with EXE checksum recorded.

---

## 📜 License

Licensed under the MIT License (matching the badge above). Free to use, modify, and distribute — just keep the copyright notice. See [LICENSE](LICENSE).

---

## 🎯 About Pomodoro Technique

The Pomodoro Technique is a time management method:

1. Choose a task to work on
2. Set timer for 25 minutes
3. Work until the timer rings
4. Take a 5-minute break
5. After 4 pomodoros, take a 15-30 minute break

Stay focused and work efficiently! 🍅
