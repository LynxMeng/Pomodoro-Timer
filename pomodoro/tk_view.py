# -*- coding: utf-8 -*-
"""Tk 视图(方案第3/6节):只负责控件、输入、快捷键、渲染、弹窗。

不含计时规则/截止时间/计数逻辑;命令转发给控制器,渲染由 ViewModel 驱动。
真实铃声路径来自控制器配置,视图只显示文件名。
"""
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from .domain import Phase, Stage, NS_PER_SEC
from .tones import DISPLAY_NAMES

BG = "#2C3E50"
PANEL = "#34495E"
FG = "#ECF0F1"
MUTED = "#BDC3C7"


class TkView:
    def __init__(self, root: tk.Tk, controller, config: dict, builtin_ids):
        self.root = root
        self.ctrl = controller
        self.config = config
        self.builtin_ids = builtin_ids  # [(id, display_name)]
        self._build()

    # ---- 构建界面 ----
    def _build(self):
        self.root.title("🍅 番茄钟 - Pomodoro Timer")
        self.root.resizable(False, False)
        self.root.configure(bg=BG)
        ttk.Style().theme_use("clam")

        title_frame = tk.Frame(self.root, bg=BG)
        title_frame.pack(pady=15)
        tk.Label(title_frame, text="🍅 番茄钟", font=("微软雅黑", 28, "bold"),
                 fg=FG, bg=BG).pack()
        tk.Label(title_frame, text="专注工作，高效生活", font=("微软雅黑", 11),
                 fg=MUTED, bg=BG).pack()

        timer_frame = tk.Frame(self.root, bg=PANEL, padx=40, pady=25)
        timer_frame.pack(pady=15, padx=30, fill="x")
        init_min = self.config["timer"]["focus_minutes"]
        self.timer_label = tk.Label(timer_frame, text=f"{init_min:02d}:00",
                                    font=("Consolas", 64, "bold"), fg="#E74C3C", bg=PANEL)
        self.timer_label.pack()
        self.status_label = tk.Label(timer_frame, text="准备就绪", font=("微软雅黑", 13),
                                     fg="#95A5A6", bg=PANEL)
        self.status_label.pack(pady=(5, 0))
        self.progress = ttk.Progressbar(timer_frame, length=350, mode="determinate", maximum=100)
        self.progress.pack(pady=(10, 0))

        settings = tk.Frame(self.root, bg=BG)
        settings.pack(pady=10, padx=30, fill="x")
        time_frame = tk.Frame(settings, bg=BG)
        time_frame.pack(fill="x", pady=5)
        tk.Label(time_frame, text="⏱️ 设置时间（分钟）：", font=("微软雅黑", 11),
                 fg=FG, bg=BG).pack(side="left")
        vcmd = (self.root.register(self._validate_minutes), "%P")
        self.time_entry = tk.Entry(time_frame, font=("Consolas", 14), width=6, justify="center",
                                   validate="key", validatecommand=vcmd)
        self.time_entry.pack(side="left", padx=10)
        self.time_entry.insert(0, str(init_min))

        quick = tk.Frame(settings, bg=BG)
        quick.pack(fill="x", pady=8)
        self.quick_buttons = []
        for m in (15, 20, 25, 30, 45, 60):
            b = tk.Button(quick, text=f"{m}分", font=("微软雅黑", 9), width=5, bg="#3498DB",
                          fg="white", relief="flat", cursor="hand2",
                          command=lambda mm=m: self._quick(mm))
            b.pack(side="left", padx=3)
            self.quick_buttons.append(b)

        interval_frame = tk.Frame(self.root, bg=BG)
        interval_frame.pack(pady=5, padx=30, fill="x")
        self.interval_enabled_var = tk.BooleanVar(value=self.config["timer"]["interval_enabled"])
        tk.Checkbutton(interval_frame, text="🔔 间隔提醒", font=("微软雅黑", 10), fg=FG, bg=BG,
                       selectcolor=PANEL, activebackground=BG, activeforeground=FG,
                       variable=self.interval_enabled_var,
                       command=self._toggle_interval).pack(side="left")
        tk.Label(interval_frame, text=" 每", font=("微软雅黑", 10), fg=FG, bg=BG).pack(side="left")
        ivcmd = (self.root.register(self._validate_minutes), "%P")
        self.interval_entry = tk.Entry(interval_frame, font=("Consolas", 12), width=4,
                                       justify="center", validate="key", validatecommand=ivcmd)
        self.interval_entry.pack(side="left", padx=5)
        self.interval_entry.insert(0, str(self.config["timer"]["interval_minutes"]))
        tk.Label(interval_frame, text="分钟提醒一次", font=("微软雅黑", 11), fg=FG, bg=BG).pack(side="left")

        break_frame = tk.Frame(self.root, bg=BG)
        break_frame.pack(pady=5, padx=30, fill="x")
        tk.Label(break_frame, text="☕ 短休", font=("微软雅黑", 10), fg=FG, bg=BG).pack(side="left")
        bscmd = (self.root.register(self._validate_minutes), "%P")
        self.short_break_entry = tk.Entry(break_frame, font=("Consolas", 12), width=4,
                                          justify="center", validate="key", validatecommand=bscmd)
        self.short_break_entry.pack(side="left", padx=(5, 10))
        self.short_break_entry.insert(0, str(self.config["timer"]["short_break_minutes"]))
        tk.Label(break_frame, text="分钟  长休", font=("微软雅黑", 10), fg=FG, bg=BG).pack(side="left")
        blcmd = (self.root.register(self._validate_minutes), "%P")
        self.long_break_entry = tk.Entry(break_frame, font=("Consolas", 12), width=4,
                                         justify="center", validate="key", validatecommand=blcmd)
        self.long_break_entry.pack(side="left", padx=5)
        self.long_break_entry.insert(0, str(self.config["timer"]["long_break_minutes"]))
        tk.Label(break_frame, text="分钟  每", font=("微软雅黑", 10), fg=FG, bg=BG).pack(side="left")
        becmd = (self.root.register(self._validate_minutes), "%P")
        self.long_break_interval_entry = tk.Entry(break_frame, font=("Consolas", 12), width=4,
                                                  justify="center", validate="key",
                                                  validatecommand=becmd)
        self.long_break_interval_entry.pack(side="left", padx=5)
        self.long_break_interval_entry.insert(0, str(self.config["timer"]["long_break_interval"]))
        tk.Label(break_frame, text="轮长休", font=("微软雅黑", 10), fg=FG, bg=BG).pack(side="left")

        top_frame = tk.Frame(self.root, bg=BG)
        top_frame.pack(pady=0, padx=30, fill="x")
        self.always_on_top_var = tk.BooleanVar(value=False)
        tk.Checkbutton(top_frame, text="📌 始终置顶", font=("微软雅黑", 10), fg=FG, bg=BG,
                       selectcolor=PANEL, activebackground=BG, activeforeground=FG,
                       variable=self.always_on_top_var,
                       command=lambda: self.root.attributes("-topmost", self.always_on_top_var.get())
                       ).pack(side="left")
        self.count_label = tk.Label(top_frame, text=f"今日专注: {self.config['daily']['count']}",
                                    font=("微软雅黑", 10), fg="#F1C40F", bg=BG)
        self.count_label.pack(side="right")

        self.root.bind("<space>", self._on_space)
        self.root.bind("<Escape>", self._on_escape)

        self._build_sound_section()
        self._build_buttons()
        self._build_backend_label()
        self.center()

    def _build_sound_section(self):
        section = tk.LabelFrame(self.root, text=" 🔊 铃声设置 ", font=("微软雅黑", 11, "bold"),
                                fg=FG, bg=BG, padx=10, pady=10)
        section.pack(pady=10, padx=30, fill="x")
        row = tk.Frame(section, bg=BG)
        row.pack(fill="x", pady=5)
        tk.Label(row, text="结束铃声：", font=("微软雅黑", 10), fg=MUTED, bg=BG).pack(side="left")

        self.sound_choices = ["自定义..."] + [name for _, name in self.builtin_ids]
        self.selected_sound_var = tk.StringVar()
        sel = self.config["audio"]["selection"]
        custom_path = self.config["audio"]["custom_path"]
        if sel == "custom" and custom_path and os.path.exists(custom_path):
            self.selected_sound_var.set("自定义...")
        elif sel == "custom":
            # 自定义丢失/未设置:临时用内置闹钟并提示,不清除原路径
            self.selected_sound_var.set(DISPLAY_NAMES.get("alarm", self.sound_choices[1]))
            if custom_path:
                self.status_label.config(text="⚠ 自定义铃声文件不存在，已改用内置铃声", fg="#F39C12")
        else:
            self.selected_sound_var.set(DISPLAY_NAMES.get(sel, self.sound_choices[1]))

        self.sound_dropdown = ttk.Combobox(row, textvariable=self.selected_sound_var,
                                           values=self.sound_choices, state="readonly", width=20,
                                           font=("微软雅黑", 10))
        self.sound_dropdown.pack(side="left", padx=10)
        self.sound_dropdown.bind("<<ComboboxSelected>>", self._on_sound_selected)
        tk.Button(row, text="▶ 试听", font=("微软雅黑", 9), bg="#9B59B6", fg="white",
                  relief="flat", cursor="hand2", command=self.ctrl.preview).pack(side="left", padx=5)

        self.custom_frame = tk.Frame(section, bg=BG)
        self.custom_frame.pack(fill="x", pady=5)
        tk.Label(self.custom_frame, text="自定义文件：", font=("微软雅黑", 10),
                 fg=MUTED, bg=BG).pack(side="left")
        self.sound_entry = tk.Entry(self.custom_frame, font=("微软雅黑", 9), width=22, state="readonly")
        self.sound_entry.pack(side="left", padx=5)
        tk.Button(self.custom_frame, text="浏览", font=("微软雅黑", 9), bg="#7F8C8D", fg="white",
                  relief="flat", cursor="hand2", command=self._browse).pack(side="left", padx=5)
        self._show_sound_name(custom_path)
        if self.selected_sound_var.get() != "自定义...":
            self.custom_frame.pack_forget()

    def _build_buttons(self):
        frame = tk.Frame(self.root, bg=BG)
        frame.pack(pady=20)
        self.start_btn = tk.Button(frame, text="▶ 开始", font=("微软雅黑", 14, "bold"), width=10,
                                   height=2, bg="#27AE60", fg="white", relief="flat",
                                   cursor="hand2", command=self._start_pause)
        self.start_btn.pack(side="left", padx=10)
        self.reset_btn = tk.Button(frame, text="⟲ 重置", font=("微软雅黑", 14, "bold"), width=10,
                                   height=2, bg="#E74C3C", fg="white", relief="flat",
                                   cursor="hand2", command=self.ctrl.reset)
        self.reset_btn.pack(side="left", padx=10)

    def _build_backend_label(self):
        backend = getattr(self.ctrl.audio, "backend", "none")
        if backend == "pygame":
            text, color = "音频引擎: pygame", "#27AE60"
        elif backend == "winsound":
            text, color = "音频引擎: winsound（建议安装 pygame 获得更好体验）", "#F39C12"
        else:
            text, color = "音频引擎: 待初始化", "#95A5A6"
        self.backend_label = tk.Label(self.root, text=text, font=("微软雅黑", 9), fg=color, bg=BG)
        self.backend_label.pack(side="bottom", pady=10)

    def center(self):
        self.root.update_idletasks()
        w = max(480, self.root.winfo_reqwidth())
        h = self.root.winfo_reqheight()
        x = (self.root.winfo_screenwidth() // 2) - (w // 2)
        y = max(0, (self.root.winfo_screenheight() // 2) - (h // 2))
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    # ---- 输入校验 ----
    def _validate_minutes(self, value):
        if value == "":
            return True
        try:
            return 1 <= int(value) <= 999
        except ValueError:
            return False

    def _read_minutes(self, entry, default):
        try:
            v = int(entry.get())
            return v if 1 <= v <= 999 else default
        except (ValueError, TypeError):
            return default

    # ---- 命令转发 ----
    def _start_pause(self):
        phase = self.ctrl.state.phase
        if phase in (Phase.IDLE, Phase.COMPLETED):
            minutes = self._read_minutes(self.time_entry, self.config["timer"]["focus_minutes"])
            if not (1 <= minutes <= 999):
                messagebox.showwarning("输入错误", "请输入 1-999 之间的分钟数！", parent=self.root)
                return
            interval = self._read_minutes(self.interval_entry, self.config["timer"]["interval_minutes"])
            short_break = self._read_minutes(
                self.short_break_entry, self.config["timer"]["short_break_minutes"])
            long_break = self._read_minutes(
                self.long_break_entry, self.config["timer"]["long_break_minutes"])
            long_every = self._read_minutes(
                self.long_break_interval_entry, self.config["timer"]["long_break_interval"])
            self.ctrl.start(minutes, interval, short_break, long_break, long_every)
        else:
            self.ctrl.pause_or_resume()

    def _quick(self, minutes):
        if self.ctrl.state.phase in (Phase.RUNNING, Phase.PAUSED):
            return
        self.ctrl.set_default_minutes(minutes)
        self.time_entry.delete(0, tk.END)
        self.time_entry.insert(0, str(minutes))
        self.timer_label.config(text=f"{minutes:02d}:00")
        self.progress["value"] = 0

    def _toggle_interval(self):
        self.ctrl.set_interval_enabled(self.interval_enabled_var.get())

    def _on_space(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Button, tk.Checkbutton)):
            return
        self._start_pause()
        return "break"

    def _on_escape(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox)):
            return
        self.ctrl.reset()
        return "break"

    # ---- 铃声选择 ----
    def _on_sound_selected(self, event=None):
        selected = self.selected_sound_var.get()
        if selected == "自定义...":
            self.custom_frame.pack(fill="x", pady=5)
            self.config["audio"]["selection"] = "custom"
        else:
            self.custom_frame.pack_forget()
            for sid, name in self.builtin_ids:
                if name == selected:
                    self.config["audio"]["selection"] = sid
                    break
        self.ctrl._request_save()

    def _browse(self):
        filepath = filedialog.askopenfilename(
            title="选择提示铃声",
            filetypes=[("音频文件", "*.mp3 *.wav *.ogg *.flac"), ("MP3文件", "*.mp3"),
                       ("WAV文件", "*.wav"), ("所有文件", "*.*")],
            initialdir=os.path.join(os.path.expanduser("~"), "Music"))
        if filepath:
            self.config["audio"]["custom_path"] = filepath
            self.ctrl._request_save()
            self._show_sound_name(filepath)

    def _show_sound_name(self, path):
        self.sound_entry.config(state="normal")
        self.sound_entry.delete(0, tk.END)
        if path:
            self.sound_entry.insert(0, os.path.basename(path))
        self.sound_entry.config(state="readonly")

    def resolve_end_sound(self, tone_cache):
        sel = self.config["audio"]["selection"]
        if sel == "custom":
            path = self.config["audio"]["custom_path"]
            if path and os.path.exists(path):
                return path
            return tone_cache.path_for("alarm")
        return tone_cache.path_for(sel)

    # ---- 渲染 ----
    def render(self, vm):
        secs = vm.seconds
        self.timer_label.config(text=f"{secs // 60:02d}:{secs % 60:02d}")
        self.progress["value"] = vm.progress
        self.count_label.config(text=f"今日专注: {vm.daily_count}")
        running = vm.phase in (Phase.RUNNING, Phase.PAUSED)
        self._set_controls_running(running)

        if vm.phase is Phase.RUNNING and vm.stage is Stage.SHORT_BREAK:
            self.root.title(f"☕ {secs // 60:02d}:{secs % 60:02d} - 短休 - Pomodoro Timer")
            self.start_btn.config(text="⏸ 暂停", bg="#F39C12")
            self.status_label.config(
                text=f"☕ 短休中...（已完成 {vm.completed_rounds} 轮）", fg="#27AE60")
        elif vm.phase is Phase.RUNNING and vm.stage is Stage.LONG_BREAK:
            self.root.title(f"🌿 {secs // 60:02d}:{secs % 60:02d} - 长休 - Pomodoro Timer")
            self.start_btn.config(text="⏸ 暂停", bg="#F39C12")
            self.status_label.config(
                text=f"🌿 长休中...（已完成 {vm.completed_rounds} 轮）", fg="#27AE60")
        elif vm.phase is Phase.RUNNING:
            self.root.title(f"🍅 {secs // 60:02d}:{secs % 60:02d} - Pomodoro Timer")
            self.start_btn.config(text="⏸ 暂停", bg="#F39C12")
            if vm.status == "reminder":
                self.status_label.config(text=f"已专注 {vm.reminder_minutes} 分钟 🔔", fg="#3498DB")
            else:
                self.status_label.config(text="计时中...", fg="#E74C3C")
        elif vm.phase is Phase.PAUSED:
            self.start_btn.config(text="▶ 继续", bg="#27AE60")
            if vm.stage is Stage.FOCUS:
                self.status_label.config(text="已暂停", fg="#F39C12")
            else:
                self.status_label.config(text="休息已暂停", fg="#F39C12")
        elif vm.phase is Phase.COMPLETED:
            self.start_btn.config(text="▶ 开始", bg="#27AE60")
            self.status_label.config(text="🎉 时间到！", fg="#27AE60")
            self.progress["value"] = 100
        else:
            self.start_btn.config(text="▶ 开始", bg="#27AE60")
            self.root.title("🍅 番茄钟 - Pomodoro Timer")
            if vm.save_failed:
                self.status_label.config(text="⚠ 本次设置未保存", fg="#F39C12")
            else:
                self.status_label.config(text="准备就绪", fg="#95A5A6")

        if vm.save_failed:
            self.root.title("🍅 番茄钟 ⚠ 设置未保存")

    def _set_controls_running(self, running):
        state = "disabled" if running else "normal"
        for entry in (self.time_entry, self.interval_entry,
                      self.short_break_entry, self.long_break_entry,
                      self.long_break_interval_entry):
            entry.config(state=state)
        for b in self.quick_buttons:
            b.config(state=state)

    def show_completion_dialog(self):
        if self.root.state() == "iconic":
            self.root.deiconify()
        self.root.attributes("-topmost", True)
        state = self.ctrl.state
        if state.stage is Stage.SHORT_BREAK:
            minutes = max(1, round(state.total_ns / (60 * NS_PER_SEC)))
            message = (
                f"🍅 专注完成！\n\n已自动开始 {minutes} 分钟短休"
                f"（已完成 {state.completed_rounds} 轮专注）。"
            )
        elif state.stage is Stage.LONG_BREAK:
            minutes = max(1, round(state.total_ns / (60 * NS_PER_SEC)))
            message = (
                f"🍅 专注完成！\n\n已自动开始 {minutes} 分钟长休"
                f"（已完成 {state.completed_rounds} 轮专注）。"
            )
        else:
            message = "☕ 休息结束！\n\n准备好开始下一轮专注了吗？"
        try:
            messagebox.showinfo("番茄钟", message, parent=self.root)
        finally:
            self.root.attributes("-topmost", self.always_on_top_var.get())