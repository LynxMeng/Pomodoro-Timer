# 🍅 番茄钟应用 (Pomodoro Timer)

一个简洁美观的个人番茄钟桌面应用，基于 Python + Tkinter 开发，专为 Windows 11 设计。

![Python Version](https://img.shields.io/badge/Python-3.10+-blue.svg)
![Platform](https://img.shields.io/badge/Platform-Windows%2011-0078D6.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

---

## ✨ 功能特性

- 🕐 **自定义时间**：支持自定义倒计时时间（分钟），范围 1-999 分钟
- ⚡ **快捷按钮**：提供 15/20/25/30/45/60 分钟快捷设置按钮
- ▶️ **开始/暂停**：一键开始或暂停计时
- 🔄 **重置功能**：随时重置计时器
- 🔊 **内置铃声**：提供 5 种内置提示音（叮声、钟声、闹钟、风铃、双响），无需额外下载
- 🔔 **间隔提醒**：每隔 N 分钟播放"叮"声提醒，帮助保持专注（默认每 3 分钟）
- ☕ **休息阶段与轮次**：专注完成后自动进入短休（每 4 轮长休），休息结束回到专注待开始；短休/长休时长与长休间隔可配置（默认 5 / 15 分钟、每 4 轮），只有专注完成计入今日专注
- 🎵 **自定义铃声**：支持选择本地音频文件作为结束提示铃声（MP3/WAV/OGG/FLAC）
- 📊 **进度条显示**：直观显示倒计时进度
- 💾 **配置保存**：自动保存用户设置（时间、铃声、间隔提醒），损坏时自动回退默认值
- 🍅 **今日专注计数**：记录当天完成的番茄数，跨天自动清零
- ⌨️ **快捷键**：空格开始/暂停，ESC 重置（输入框聚焦时不会误触发）
- 🎨 **现代界面**：美观的深色主题界面设计

---

## 📁 项目结构

```
Pomodoro Timer/
├── pomodoro_timer.py    # 兼容入口：DPI、组装对象、主循环
├── pomodoro/            # 分层架构包
│   ├── domain.py        # 纯计时状态机（可无窗口/声卡测试）
│   ├── controller.py    # 应用控制器：命令串行化、完成结算、每日计数
│   ├── ports.py         # 时钟/调度/设置/音频接口
│   ├── tk_view.py       # Tk 视图：控件、输入、快捷键、渲染、弹窗
│   ├── tk_scheduler.py  # after/after_cancel 调度适配器
│   ├── settings.py      # v2 设置 + v1 兼容迁移 + 原子保存
│   ├── paths.py         # 程序目录/用户目录解析
│   ├── audio.py         # 音频服务：优先级队列、降级、安全关闭
│   └── tones.py         # WAV 合成与缓存（按需生成、损坏重建）
├── sounds.py            # 内置铃声兼容层（实现已迁入 pomodoro/tones.py）
├── tests/               # 自动化测试（假时钟/假调度器 + Tk 冒烟）
├── build.bat            # 一键打包脚本
├── PomodoroTimer.spec   # PyInstaller 配置文件
├── requirements.txt     # Python 依赖库列表
├── requirements.lock.txt# 发布锁定清单（构建环境版本固定）
├── README.md            # 中文说明文档（本文件）
└── README_EN.md         # 英文说明文档
```

运行时数据（不入库）：默认在 `%LOCALAPPDATA%\PomodoroTimer\` 下生成
`settings.v2.json` 与 `sounds\`；程序目录存在旧配置或 `pomodoro_portable.flag`
时启用便携模式，数据写在程序目录。

---

## 🔧 环境要求

### Python 版本

- **Python 3.10+**（CI 在 3.10 与 3.14 上验证；更旧版本未测试，且 pygame-ce 预编译包仅覆盖较新 Python）
- 可以在命令行输入 `python --version` 查看当前版本

### 操作系统

- **Windows 10 / Windows 11**

### 依赖库

| 库名        | 用途             | 是否必需               |
| ----------- | ---------------- | ---------------------- |
| `tkinter`   | GUI 图形界面     | ✅ 必需（Python 自带） |
| `pygame-ce` | 音频播放（推荐） | ⭕ 可选                |
| `winsound`  | 音频兜底         | ✅ Windows 自带        |

> **注意**：
> - `tkinter` 是 Python 标准库的一部分，在 Windows 上默认已安装。
> - `pygame-ce` 是 `pygame` 的社区分支，API 完全兼容（同样 `import pygame`），更新更活跃，为新版 Python（3.13/3.14 等）提供预编译 wheel。**不要与原版 pygame 同时安装**。
> - 未安装任何音频库时，Windows 下自动使用标准库 `winsound` 兜底（WAV 可正常播放，其他格式退化为系统提示音）。

---

## 🚀 安装与运行

### 步骤 1：安装 Python

如果尚未安装 Python，请从官网下载安装：

- 官网地址：https://www.python.org/downloads/
- 安装时勾选 **"Add Python to PATH"** 选项

### 步骤 2：安装依赖库

打开命令提示符（CMD）或 PowerShell，运行以下命令：

```bash
# 安装 pygame-ce（推荐，支持新版 Python）
pip install pygame-ce

# 或者按依赖清单安装
pip install -r requirements.txt
```

### 步骤 3：运行程序

```bash
# 替换为你的实际项目目录（克隆/解压后的 Pomodoro-Timer 文件夹）
cd path\to\Pomodoro-Timer
python pomodoro_timer.py
```

或者直接双击 `pomodoro_timer.py` 文件运行。

---

## 📖 使用说明

### 基本操作

1. **设置时间**：

   - 在输入框中输入倒计时分钟数
   - 或点击快捷按钮（15 分/20 分/25 分等）快速设置

2. **设置铃声**：

   - 从下拉菜单选择内置铃声
   - 或选择"自定义..."并浏览本地音频文件
   - 点击「▶ 试听」预听铃声

3. **间隔提醒**：

   - 勾选「🔔 启用间隔提醒」
   - 设置提醒间隔（默认 3 分钟）

4. **开始计时**：

   - 点击「▶ 开始」按钮开始倒计时
   - 计时过程中可点击「⏸ 暂停」暂停
   - 暂停后点击「▶ 继续」继续计时

5. **重置计时**：

   - 点击「⟲ 重置」按钮重置计时器

6. **计时完成**：
   - 倒计时结束后会自动播放提示铃声
   - 并弹出提示框通知用户

---

## ⚙️ 配置文件

新版使用 v2 格式 `settings.v2.json`（默认在 `%LOCALAPPDATA%\PomodoroTimer\`，
便携模式在程序目录）：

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
    "custom_path": "C:\\Users\\用户名\\Music\\alarm.mp3"
  },
  "daily": { "date": "2026-12-12", "count": 4 }
}
```

| 配置项                    | 说明                                        |
| ------------------------- | ------------------------------------------- |
| `timer.focus_minutes`     | 默认倒计时分钟数（1-999）                   |
| `timer.interval_minutes`  | 间隔提醒分钟数（1-999）                     |
| `timer.interval_enabled`  | 是否启用间隔提醒                            |
| `timer.short_break_minutes` | 短休时长分钟数（1-999，默认 5）           |
| `timer.long_break_minutes` | 长休时长分钟数（1-999，默认 15）           |
| `timer.long_break_interval` | 每完成多少轮专注进入一次长休（1-999，默认 4）|
| `audio.selection`         | 稳定 ID：custom/ding/bell/alarm/chime/double_beep |
| `audio.custom_path`       | 自定义铃声完整路径（丢失时临时用闹钟，不清除）|
| `daily.date` / `daily.count` | 当日专注计数（跨天自动清零）             |

**旧版兼容**：首次运行自动读取旧 `pomodoro_config.json` 并迁移（原件保留，
迁移幂等，只继承当天计数）；退出时反向导出旧格式，回退旧版 EXE 不丢设置。
配置损坏或未知更高版本时保留原件、用默认值运行，不静默覆盖。
保存失败时状态栏显示"本次设置未保存"，内存数据保留供重试。

---

## 🔊 音频支持

### 支持的音频格式

- MP3 (`.mp3`)
- WAV (`.wav`)
- OGG (`.ogg`)
- FLAC (`.flac`)

### 音频库选择

| 库          | 优点                                   | 缺点                 |
| ----------- | -------------------------------------- | -------------------- |
| `pygame-ce` | 功能强大，支持格式多，支持新版 Python  | 体积较大（约 10MB）  |
| `winsound`  | Windows 标准库，零依赖                 | 仅支持 WAV           |

> **推荐**：使用 `pygame-ce`（`pip install pygame-ce`），稳定性和兼容性更好。原版 `pygame` 在较新的 Python 上可能没有预编译包。

### 备用方案

如果未安装 pygame，或音频文件解码/播放失败，程序会自动回退：WAV 文件用 `winsound` 播放，其他情况使用 Windows 系统提示音，确保提醒不会静默丢失。

---

## 📦 打包成 EXE 文件

### 方法一：使用一键打包脚本（推荐）

双击运行项目目录下的 `build.bat` 文件即可自动完成打包。

### 方法二：手动打包

#### 步骤 1：安装 PyInstaller

```bash
pip install pyinstaller
```

#### 步骤 2：执行打包命令

```bash
# 替换为你的实际项目目录
cd path\to\Pomodoro-Timer

# 使用 spec 文件打包（推荐）
pyinstaller PomodoroTimer.spec --clean

# 或使用命令行参数打包
pyinstaller --onefile --windowed --name "PomodoroTimer" --add-data "sounds.py;." pomodoro_timer.py
```

#### 步骤 3：获取打包结果

打包完成后，可执行文件位于：

```
dist\PomodoroTimer.exe
```

### 打包参数说明

| 参数         | 说明                                           |
| ------------ | ---------------------------------------------- |
| `--onefile`  | 打包成单个 exe 文件                            |
| `--windowed` | 不显示控制台窗口（GUI 程序必须）               |
| `--name`     | 指定输出的 exe 文件名                          |
| `--icon`     | 指定程序图标（可选，如 `--icon=pomodoro.ico`） |
| `--clean`    | 清理临时文件后重新打包                         |

### 打包后的使用说明

1. **首次运行**：默认在 `%LOCALAPPDATA%\PomodoroTimer\` 下创建 `settings.v2.json` 与 `sounds\` 文件夹（内置铃声缓存）；仅便携模式（exe 同目录存在 `pomodoro_portable.flag` 或旧 `pomodoro_config.json`）时才写在 exe 所在目录
2. **分发给他人**：只需复制 `PomodoroTimer.exe` 即可，无需安装 Python
3. **文件大小**：打包后约 30 MB（包含 pygame 库）

---

## ❓ 常见问题

### Q1: 程序无法启动，提示找不到 tkinter

**解决方法**：重新安装 Python，确保勾选了 "tcl/tk and IDLE" 选项。

### Q2: 铃声无法播放

**可能原因**：

1. 未安装 `pygame-ce`（此时仅 WAV 能通过 winsound 播放）
2. 音频文件路径包含中文或特殊字符
3. 音频文件格式不支持

**解决方法**：

1. 运行 `pip install pygame-ce` 安装音频库
2. 将音频文件移动到纯英文路径
3. 使用 MP3 或 WAV 格式的音频文件

### Q3: 界面模糊（高 DPI 屏幕）

程序已内置 DPI 感知设置。如仍模糊：右键 Python 程序 → 属性 → 兼容性 → 更改高 DPI 设置 → 勾选"替代高 DPI 缩放行为"。

### Q4: 打包后运行闪退

**解决方法**：使用命令行运行 exe 查看错误信息：

```bash
cd dist
PomodoroTimer.exe
```

### Q5: 杀毒软件误报

这是 PyInstaller 打包的常见问题。**解决方法**：

- 将 exe 添加到杀毒软件白名单
- 或使用代码签名证书签名 exe

---

## 📝 技术细节

- **架构**：纯计时状态机（domain）→ 应用控制器（controller）→ Tk 视图（tk_view），系统能力经接口（ports）注入；计时规则可无窗口/声卡测试
- **计时机制**：整数纳秒单调时钟截止时间；`after(200ms)` 只负责唤醒，显示才取整；暂停按点击时刻取样精确余量，反复暂停零漂移；回调代号 + 会话 ID 防旧回调复活
- **间隔提醒**：按有效专注时长整数倍触发，序号去重；一次跨过多个节点只提示最近一次；关闭期间推进序号不追补；休息阶段不触发提醒
- **休息阶段**：纯状态机增加 FOCUS / SHORT_BREAK / LONG_BREAK 与已完成轮次；专注完成自动进入短休（每 N 轮长休），休息完成回到专注待开始；仅专注完成计入今日专注
- **配置存储**：v2 JSON，原子写入 + 读回校验；v1 自动迁移（幂等、原件保留）与回退导出；单实例互斥
- **音频服务**：单一工作线程拥有播放资源，有界优先级队列（完成 > 间隔 > 试听，试听去重）；pygame → winsound(WAV) → 系统提示音三级降级；关闭由资源所有者线程释放 mixer
- **铃声缓存**：按需生成、WAV 结构校验、损坏原子重建；缓存不可写跳过合成不阻塞启动
- **系统集成**：Windows Per-Monitor DPI 感知（创建窗口前设置，64 位伪句柄正确传参）；窗口按内容自适应防高 DPI 裁切

## 🧪 测试

```bash
python -m pip install -r requirements.lock.txt
python -m pytest tests/ -q
```

- `test_timer.py`：状态转换表逐行覆盖（假时钟，无真实等待）
- `test_controller.py`：乱序/过期回调、弹窗重入、跨午夜、保存失败重试、关闭语义
- `test_settings.py`：v1↔v2 来回转换、迁移幂等、损坏/未知版本保护
- `test_audio.py`：优先级、降级、损坏缓存重建、播放中安全关闭
- `test_tk_smoke.py`：真实窗口冒烟（需 Windows 桌面环境）

CI（`.github/workflows/ci.yml`）：Windows 上跑纯逻辑测试（Python 3.10/3.14 矩阵）+ Tk 冒烟 + PyInstaller 打包并记录 EXE 校验和。

---

## 📜 许可证

本项目基于 MIT 许可证开源（与顶部徽章一致）。欢迎自由使用、修改和分发，保留版权声明即可。

---

## 🎯 番茄工作法简介

番茄工作法是一种时间管理方法，核心是：

1. 选择一个待完成的任务
2. 设置 25 分钟的番茄钟
3. 专注工作直到番茄钟响铃
4. 短暂休息 5 分钟
5. 每完成 4 个番茄钟，休息 15-30 分钟

使用本应用，让你的工作更高效！🍅
