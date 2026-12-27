"""Tk desktop workbench. Solver calls never run on the Tk event thread."""

import json
import math
import os
import queue
import shutil
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np

from .cases import CASES, defaults, prepare
from .import_view import import_surface
from .profiles import coordinates
from .solvers import resolve

NAVY, INK, MUTED = "#132c42", "#203953", "#516b82"
BG, LINE, TEAL = "#edf2f6", "#dbe5ed", "#00796e"
FONT = "Microsoft YaHei UI"
LAYERS = ("总位移", "剪应变增量", "塑性状态", "竖向位移")
FLAGS = ("#dce6ed", "#95a5b6", "#008d85", "#efa936", "#993a65")
PALETTES = (
    ("#e5f6f1", "#61c4bd", "#147592", "#1c3061"),
    ("#fcf3dc", "#fbbe58", "#e8583e", "#741a4b"),
    FLAGS,
    ("#a32831", "#f2a67c", "#f7f7f5", "#8abed6", "#245782"),
)


def palette(colors):
    rgb = np.array([list(bytes.fromhex(c[1:])) for c in colors])
    v = np.linspace(0, len(rgb) - 1, 129)
    table = np.stack([np.interp(v, np.arange(len(rgb)), channel) for channel in rgb.T], axis=1)
    return ["#%02x%02x%02x" % tuple(row) for row in table.astype(int)]


RAMPS = [palette(c) for c in PALETTES]


def label(parent, text, size=14, color=INK, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        font=(FONT, -size, "bold" if bold else "normal"),
        bg=parent["bg"],
        fg=color,
        **kw,
    )


def button(parent, text, command, bg=BG, fg=INK):
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        bd=0,
        activebackground="#b9e7df",
        activeforeground=NAVY,
        cursor="hand2",
        font=(FONT, -14, "bold"),
        padx=12,
        pady=7,
        relief="flat",
    )


def row(parent, color="white", **pack):
    frame = tk.Frame(parent, bg=color)
    frame.pack(fill="x", **pack)
    return frame


NAMES = {
    "slope": "\u56db\u7ea7\u8fb9\u5761",
    "road": "\u77e9\u5f62\u5df7\u9053",
    "profile": "\u81ea\u5b9a\u4e49\u5730\u8868",
}


class Workbench:
    def __init__(self, win, base=None, executable=None):
        self.win = win
        win.title("岩土工作台   /   FLAC3D Workflow")
        win.configure(bg=BG)
        win.geometry(
            f"{min(1360, win.winfo_screenwidth() - 48)}x{min(876, win.winfo_screenheight() - 86)}"
        )
        win.minsize(1020, 650)
        self.base = Path(base or Path.home() / "FLAC3D-Workflow")
        self.exe = executable or os.getenv("FLAC3D_CONSOLE") or shutil.which("flac3d700_console.exe")
        self.settings = self.base / "console.txt"
        if not self.exe and self.settings.is_file():
            self.exe = self.settings.read_text(encoding="utf8").strip()
        self.events = queue.Queue()
        self.busy = self.playing = self.dirty = False
        self.folder = self.data = self.timer = self.project = None
        self.mode, self.kind, self.layer = 0, "profile", 0
        self.entries = {}
        self.stage_id = -1
        self.body = tk.Frame(win, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.home()
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Control-s>", lambda e: self.save() if self.stage_id >= 0 and not self.busy else None)

    def clear(self):
        if self.timer is not None:
            self.stop()
        for child in self.body.winfo_children():
            child.destroy()

    def leave(self):
        if self.busy:
            return False
        if self.dirty:
            answer = messagebox.askyesnocancel("保存工程", "离开前保存当前工程吗？")
            if answer is None or (answer and not self.save()):
                return False
        self.dirty = False
        return True

    def home(self, page="home"):
        if not self.leave():
            return
        self.clear()
        self.stage_id = -1
        self.entries = {}
        left = tk.Frame(self.body, bg=NAVY, width=216)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        brand = row(left, NAVY, padx=22, pady=(34, 36))
        icon = tk.Canvas(brand, bg=NAVY, width=35, height=36, highlightthickness=0)
        icon.pack(side="left", padx=(0, 9))
        for dy in (0, 8, 16):
            icon.create_line(1, 16 + dy, 10, 16 + dy, 23, 3 + dy, 33, 3 + dy, fill="#7ae3bd", width=3)
        label(brand, "岩土工作台", 20, "white", True).pack(side="left")
        self.nav = {}
        for k, name in [
            ("home", "工程首页"),
            ("new", "新建工程"),
            ("samples", "示例库"),
            ("history", "计算记录"),
        ]:
            b = button(
                left,
                "     " + name,
                lambda key=k: self.home(key),
                "#244954" if k == page else NAVY,
                "white" if k == page else "#bacbd1",
            )
            b.configure(anchor="w", pady=12)
            b.pack(fill="x", padx=14, pady=2)
            self.nav[k] = b
        label(left, "WORKFLOW    /    0.5", 12, "#8cabb6", True).pack(side="bottom", pady=22)
        button(left, "设置求解器", self.select, "#233d4b", "white").pack(
            side="bottom", fill="x", padx=20
        )
        self.console = label(left, "", 12, "#99dfc3")
        self.console.pack(side="bottom", pady=12)
        self.refresh_console()
        panel = tk.Frame(self.body, bg=BG)
        panel.pack(fill="both", expand=True, padx=44, pady=(32, 20))
        top = row(panel, BG)
        label(
            top,
            dict(home="工程首页", new="新建工程", samples="示例库", history="计算记录")[page],
            28,
            NAVY,
            True,
        ).pack(side="left")
        button(top, "打开工程   ↗", self.open_project, "white").pack(side="right")
        self.status = label(panel, "", 13, MUTED, anchor="w")
        self.status.pack(side="bottom", fill="x")
        if page == "home":
            hero = tk.Canvas(panel, height=228, bg="#103e41", highlightthickness=0)
            hero.pack(fill="x", pady=(25, 27))
            hero.bind("<Configure>", self.hero)
            self.import_btn = button(hero, "  导入剖面   →  ", self.import_file, "#98efd1", "#103e41")
            self.import_btn.place(x=30, y=157)
            button(hero, "  手动建模  ", lambda: self.home("new"), "#245858", "white").place(
                x=184, y=157
            )
            label(panel, "最近工程", 19, NAVY, True).pack(anchor="w", pady=(0, 10))
            paths = sorted(
                (self.base / "projects").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
            )
            if not paths:
                box = row(panel, "white", pady=4)
                label(box, "还没有保存的工程", 16, INK, True).pack(anchor="w", padx=24, pady=(22, 5))
                label(box, "第一次使用？在示例库中打开一个算例，试用完整流程。", 14, MUTED).pack(
                    anchor="w", padx=24
                )
                button(box, "浏览示例库   →", lambda: self.home("samples"), "white", TEAL).pack(
                    anchor="w", padx=11, pady=(6, 14)
                )
            for p in paths[:4]:
                self.item(
                    panel,
                    p.stem,
                    datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d  %H:%M"),
                    "继续编辑",
                    lambda path=p: self.open_project(path),
                )
        elif page == "history":
            button(top, "打开结果目录", self.open_case, "white").pack(side="right", padx=10)
            label(panel, "选择计算记录，直接查看云图与过程回放。", 15, MUTED).pack(anchor="w", pady=24)
            paths = sorted(
                self.base.glob("*/summary.json"), key=lambda p: p.stat().st_mtime, reverse=True
            )
            self.records = []
            for path in paths[:6]:
                try:
                    meta = json.loads((path.parent / "inputs.json").read_text(encoding="utf8"))
                    name = meta["params"].get("name") or NAMES[meta["kind"]]
                except (OSError, ValueError, KeyError, AttributeError):
                    continue
                self.records.append(
                    self.item(
                        panel, name, path.parent.name, "查看结果", lambda p=path.parent: self.load(p)
                    )
                )
            if not self.records:
                self.status.configure(text="没有计算记录")
        else:
            sample = page == "samples"
            label(
                panel,
                "示例用于学习操作，可修改后另存为自己的工程。"
                if sample
                else "选择建模方式。先确认几何，再填写材料，最后计算。",
                15,
                MUTED,
            ).pack(anchor="w", pady=(16, 26))
            self.switch = []
            if not sample:
                self.item(
                    panel,
                    "从图纸或坐标开始",
                    "DXF 多段线、CSV 坐标、PNG 或 JPG 标定描线",
                    "导入剖面",
                    self.import_file,
                )
                self.item(
                    panel,
                    "自定义地表",
                    "输入 X、Z 折点坐标，自由定义坡面级数、坡高和平台宽度。",
                    "输入坐标",
                    lambda: self.form("profile"),
                )
            for k, title, desc in [
                ("slope", "四级台阶边坡", "4 × 10 m    /    45°    /    平台宽 8、6、6、6 m"),
                ("road", "矩形巷道开挖", "6 × 4 m    /    顶压 2 MPa    /    无支护"),
            ]:
                if sample or k == "road":
                    b = self.item(
                        panel,
                        title if sample else "矩形巷道",
                        desc if sample else "设置断面尺寸、顶部压力与侧压系数，分析开挖后的响应。",
                        "使用示例" if sample else "设置断面",
                        lambda kind=k: self.form(kind),
                    )
                    self.switch.append(b)

    def item(self, parent, title, desc, action, fn):
        box = row(parent, pady=3)
        b = button(box, action + "   →", fn, "#e4f4ef", TEAL)
        b.pack(side="right", padx=20)
        label(box, title[:38], 16, NAVY, True).pack(anchor="w", padx=22, pady=(14, 3))
        label(box, desc, 13, MUTED).pack(anchor="w", padx=22, pady=(0, 14))
        return b

    def hero(self, event):
        c, w = event.widget, event.width
        c.delete("all")
        for i in range(22):
            pts = []
            for x in range(max(420, w - 620), w + 8, 4):
                t = (x - w) / max(w * 0.46, 365)
                y = 85 + i * 8 - 70 * math.cos(4 * t + i * 0.045) + 19 * math.sin(10 * t - i * 0.08)
                pts.extend([x, y])
            c.create_line(
                *pts,
                fill="#49867b" if i % 5 == 0 else "#28625f",
                width=2 if i % 5 == 0 else 1,
                smooth=True,
            )
        for y, title, size, color in [
            (
                32,
                "01    几何     /     02    材料     /     03    计算     /     04    结果",
                13,
                "#9ae3c8",
            ),
            (82, "从一张剖面图开始", 30, "white"),
            (123, "导入 DXF、坐标表或图片，检查轮廓后再赋参。", 15, "#cae1df"),
        ]:
            c.create_text(
                30,
                y,
                text=title,
                anchor="w",
                font=(FONT, -size, "bold" if size == 30 else "normal"),
                fill=color,
            )

    def refresh_console(self):
        self.console.configure(
            text="●   FLAC3D 已配置" if self.exe and Path(self.exe).is_file() else "未配置控制台"
        )

    def select(self):
        exe = filedialog.askopenfilename(
            title="选择 FLAC3D 7 Console", filetypes=[("FLAC3D Console", "*console*.exe")]
        )
        if exe:
            self.exe = exe
            if self.stage_id == -1:
                self.refresh_console()
            self.base.mkdir(parents=True, exist_ok=True)
            self.settings.write_text(exe, encoding="utf8")

    def import_file(self, path=None):
        if not path:
            path = filedialog.askopenfilename(
                title="导入地表剖面", filetypes=[("剖面文件", "*.dxf *.csv *.txt *.jpg *.jpeg *.png")]
            )
        if not path:
            return
        try:
            path = Path(path)
            text = import_surface(self.win, path)
            if text and self.leave():
                self.form("profile", raw=dict(defaults("profile"), points=text, name=path.stem))
                self.dirty = True
        except Exception as exc:
            messagebox.showerror("无法导入剖面", str(exc)[:240])

    def open_project(self, path=None):
        if not path:
            path = filedialog.askopenfilename(
                initialdir=self.base / "projects", filetypes=[("工程文件", "*.json")]
            )
        if path:
            try:
                info = json.loads(Path(path).read_text(encoding="utf8"))
                prepare(info["kind"], info["params"])
                self.form(info["kind"], raw=info["params"])
                self.project = Path(path)
            except Exception as exc:
                messagebox.showerror("无法读取工程", str(exc)[:240])

    def save(self):
        try:
            prepare(self.kind, self.raw())
            directory = self.base / "projects"
            directory.mkdir(parents=True, exist_ok=True)
            path = filedialog.asksaveasfilename(
                title="保存工程",
                initialdir=directory,
                initialfile=self.name.get() + ".json",
                defaultextension=".json",
                filetypes=[("工程文件", "*.json")],
            )
            if not path:
                return False
            self.project = Path(path)
            self.project.write_text(
                json.dumps(dict(kind=self.kind, params=self.raw()), ensure_ascii=False, indent=2),
                encoding="utf8",
            )
            self.status.configure(text="已保存   " + self.project.name, fg=TEAL)
            self.dirty = False
            return True
        except (OSError, ValueError) as exc:
            self.status.configure(text=str(exc), fg="#b04c23")
            return False

    def raw(self):
        return {
            **{k: v.get() for k, v in self.entries.items()},
            "name": self.name.get().strip() or NAMES[self.kind],
        }

    def form(self, kind, reset=False, raw=None):
        if self.busy:
            return
        self.clear()
        self.kind = kind
        self.data = self.folder = self.project = None
        self.mode = 0
        self.dirty = False
        values = raw or defaults(kind)
        self.name = tk.StringVar(value=values.get("name", NAMES[kind]))
        self.entries = {k: tk.StringVar(value=values.get(k, v)) for k, v in defaults(kind).items()}
        if kind == "profile":
            self.entries["points"] = tk.StringVar(value=values.get("points", ""))
        for v in self.entries.values():
            v.trace_add("write", self.changed)
        self.name.trace_add("write", lambda *_: setattr(self, "dirty", True))
        bar = row(self.body, NAVY)
        self.back = button(bar, "‹   工程首页", self.home, NAVY, "white")
        self.back.pack(side="left", padx=12, pady=10)
        self.title = tk.Entry(
            bar,
            textvariable=self.name,
            width=25,
            font=(FONT, -16, "bold"),
            bg="#234452",
            relief="flat",
            fg="white",
            insertbackground="white",
            justify="center",
        )
        self.title.pack(side="left", ipady=6)
        self.save_btn = button(bar, "保存工程", self.save, "#28535a", "white")
        self.save_btn.pack(side="right", padx=18)
        self.choose = button(bar, "求解器设置", self.select, NAVY, "#d1e7e6")
        self.choose.pack(side="right")
        nav = row(self.body, "white")
        self.steps = []
        for i, text in enumerate(("检查几何", "设置材料", "确认计算", "分析结果")):
            b = button(nav, f"0{i + 1}     {text}", lambda j=i: self.goto(j), "white", MUTED)
            b.configure(pady=13)
            b.pack(side="left", expand=True, fill="x")
            self.steps.append(b)
        bottom = row(self.body, "white", side="bottom")
        self.prev = button(bottom, "上一步", lambda: self.goto(self.stage_id - 1))
        self.prev.pack(side="left", padx=16, pady=12)
        self.status = label(bottom, "", 14, MUTED, anchor="w", wraplength=536)
        self.status.pack(side="left", padx=10)
        self.go = button(bottom, "", self.advance, TEAL, "white")
        self.go.pack(side="right", padx=20, ipadx=12)
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=100)
        self.area = tk.Frame(self.body, bg=BG)
        self.area.pack(fill="both", expand=True, padx=20, pady=18)
        self.side = tk.Frame(self.area, bg="white", width=323)
        self.side.pack_propagate(False)
        main = self.main = tk.Frame(self.area, bg="white")
        main.pack(side="right", fill="both", expand=True)
        self.ribbon = row(main, padx=16, pady=(12, 0))
        self.tabs = []
        for i, text in enumerate(("几何", "计算云图", "过程回放")):
            b = button(self.ribbon, text, lambda m=i: self.show(m))
            if i:
                b.pack(side="left", padx=2)
            self.tabs.append(b)
        button(self.ribbon, "结果目录 ↗", self.open_dir).pack(side="right")
        if kind != "road":
            button(self.ribbon, "三维模型 ↗", self.open_3d).pack(side="right", padx=6)
        self.metrics = []
        cards = row(main, padx=15, pady=(14, 3))
        for _ in range(3):
            box = tk.Frame(cards, bg="#f3f7f8")
            box.pack(side="left", expand=True, fill="x", padx=3)
            key = label(box, "", 13, MUTED)
            key.pack(anchor="w", padx=13, pady=(10, 0))
            value = label(box, "", 21, NAVY, True)
            value.pack(anchor="w", padx=13, pady=(1, 9))
            self.metrics.append((key, value))
        self.caption = label(main, "", 14, TEAL, True, anchor="w")
        self.caption.pack(fill="x", padx=20, pady=(10, 0))
        self.alert = label(main, "", 13, "#96511d", anchor="w")
        self.alert.pack(side="bottom", fill="x", padx=20, pady=12)
        self.tools = tk.Frame(main, bg="white")
        self.play = button(self.tools, "▶ 播放", self.toggle, TEAL, "white")
        self.play.pack(side="left")
        self.step = label(self.tools, "", 13, MUTED, width=15)
        self.step.pack(side="right")
        self.slider = tk.Scale(
            self.tools,
            from_=0,
            to=30,
            orient="horizontal",
            showvalue=False,
            bg="white",
            troughcolor=LINE,
            highlightthickness=0,
            bd=0,
            sliderlength=17,
            command=lambda _: self.draw(),
        )
        self.slider.pack(side="left", fill="x", expand=True, padx=12)
        self.layers = []
        self.group = tk.Frame(main, bg="white")
        for i, name in enumerate(LAYERS):
            b = button(self.group, name, lambda j=i: self.set_layer(j))
            b.pack(side="left", padx=3)
            self.layers.append(b)
        self.canvas = tk.Canvas(main, bg="white", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=14, pady=4)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.stage_id = 0
        self.goto(0)

    def advance(self):
        if self.stage_id == 2:
            self.start()
        elif self.stage_id == 3:
            self.goto(0)
        else:
            self.goto(self.stage_id + 1)

    def changed(self, *_):
        self.dirty = True
        self.data = self.folder = None
        self.steps[3].configure(state="disabled")
        self.status.configure(text="参数已修改", fg=MUTED)
        self.draw()

    def convert(self):
        try:
            spec = prepare(self.kind, self.raw())
            raw = dict(
                self.raw(),
                points=coordinates(
                    [(x - spec.bench, z - spec.height / 2) for x, z in spec.profile[1:-1]]
                ),
            )
            self.form("profile", raw=raw)
            self.dirty = True
        except ValueError as exc:
            self.status.configure(text=str(exc), fg="#ab4425")

    def validate_step(self, stage):
        values = self.raw()
        for key, default in defaults(self.kind).items():
            if self.field_stage(key) > stage:
                values[key] = default
        return prepare(self.kind, values)

    @staticmethod
    def field_stage(key):
        if key in ("factor", "pressure", "ratio"):
            return 2
        if key in ("density", "friction", "cohesion", "young", "poisson", "tension"):
            return 1
        return 0

    def goto(self, index):
        if self.busy or index < 0 or (index == 3 and self.data is None):
            return
        if index > self.stage_id or index == 2:
            try:
                self.validate_step(index - 1)
            except ValueError as exc:
                self.status.configure(text=str(exc), fg="#ab4425")
                return
        self.stage_id = index
        self.stop()
        for i, b in enumerate(self.steps):
            b.configure(
                bg="#d8f3e9" if i == index else "white",
                fg=TEAL if i == index else MUTED,
                state="disabled"
                if (i == 3 and self.data is None) or (i == 2 and index == 0 and self.data is None)
                else "normal",
            )
        self.prev.configure(state="disabled" if index == 0 else "normal")
        self.go.configure(
            text=("下一步   设置材料  →", "下一步   确认计算  →", "▶   开始计算", "编辑参数")[index]
        )
        self.status.configure(
            text=(
                "检查图形与尺寸，坐标单位为米",
                "材料作用于整个均质模型",
                "确认输入后启动本机 FLAC3D",
                "结果已保存到本机",
            )[index],
            fg=MUTED,
        )
        self.ribbon.pack_forget()
        self.group.pack_forget()
        self.tools.pack_forget()
        self.side.pack_forget()
        for child in self.side.winfo_children():
            child.destroy()
        if index == 3:
            self.ribbon.pack(fill="x", before=self.main.winfo_children()[1], padx=16, pady=(12, 0))
            self.show(1)
            return
        self.side.pack(side="left", before=self.main, fill="y", padx=(0, 16))
        self.mode = 0
        self.editor(index)
        self.draw()

    def editor(self, index):
        road = self.kind == "road"
        profile = self.kind == "profile"
        head = ("地表坐标" if profile else "断面尺寸" if road else "台阶参数", "岩土材料", "计算设置")[
            index
        ]
        label(self.side, head, 19, NAVY, True).pack(anchor="w", padx=20, pady=(16, 7))
        if index == 0 and profile:
            label(self.side, "每行一组 X, Z  ·  从左至右，单位 m", 13, MUTED).pack(anchor="w", padx=20)
            tools = row(self.side, padx=18, pady=8)
            button(tools, "从文件导入", self.import_file).pack(side="left")
            button(tools, "清空", lambda: self.coords.delete("1.0", "end")).pack(side="right")
            box = row(self.side, padx=18, pady=(0, 7))
            scroll = ttk.Scrollbar(box)
            scroll.pack(side="right", fill="y")
            text = self.coords = tk.Text(
                box,
                height=8,
                font=("Consolas", -16),
                padx=10,
                pady=9,
                bg="#eff5f6",
                fg=INK,
                relief="flat",
                undo=True,
                yscrollcommand=scroll.set,
            )
            scroll.configure(command=text.yview)
            text.pack(fill="x")
            text.insert("1.0", self.entries["points"].get())
            text.edit_modified(False)

            def update(_):
                if text.edit_modified():
                    self.entries["points"].set(text.get("1.0", "end-1c"))
                    text.edit_modified(False)

            text.bind("<<Modified>>", update)
        if index == 1:
            label(self.side, "均质材料   /   Mohr–Coulomb", 14, TEAL).pack(
                anchor="w", padx=20, pady=(0, 10)
            )
        if index == 2:
            label(self.side, "FLAC3D 7   ·   小应变", 14, TEAL).pack(anchor="w", padx=20, pady=6)
            label(
                self.side,
                "初始应力平衡 → 贯通开挖" if road else "重力平衡 → 强度折减 → 独立回放",
                14,
                INK,
            ).pack(anchor="w", padx=20, pady=(0, 16))
        for key, name, unit, *_ in CASES[self.kind]:
            stage = self.field_stage(key)
            if stage != index:
                continue
            line = row(self.side, padx=20, pady=5)
            label(line, name, 14, anchor="w", width=12).pack(side="left")
            tk.Entry(
                line,
                textvariable=self.entries[key],
                width=9,
                justify="right",
                font=(FONT, -15),
                relief="flat",
                bg=BG,
                fg=INK,
                highlightthickness=1,
                highlightbackground=LINE,
                highlightcolor=TEAL,
            ).pack(side="left", ipady=4)
            label(line, unit, 13, MUTED).pack(side="left", padx=6)
        if index == 0 and self.kind == "slope":
            button(self.side, "改用自由折点编辑   →", self.convert, "#e4f4ef", TEAL).pack(
                anchor="w", padx=20, pady=9
            )
        if index == 0 and road:
            label(self.side, "采用 1 m 网格，请输入偶数米。", 14, MUTED).pack(
                anchor="w", padx=20, pady=12
            )
        if index == 2:
            helptext = (
                "计算至平衡，记录顶板下沉、底板隆起和移近量。"
                if road
                else "回放系数只控制演示强度，不改变安全系数搜索。系数过小时可能保持弹性。"
            )
            label(self.side, helptext, 13, MUTED, wraplength=275, justify="left").pack(
                anchor="w", padx=20, pady=12
            )
            raw = self.raw()
            label(self.side, "材料复核", 15, NAVY, True).pack(anchor="w", padx=20, pady=(10, 4))
            label(
                self.side,
                f"密度 {raw['density']} kg/m³     泊松比 {raw['poisson']}\n弹性模量 {raw['young']} MPa\n黏聚力 {raw['cohesion']} kPa     摩擦角 {raw['friction']}°",
                14,
                INK,
                justify="left",
            ).pack(anchor="w", padx=20)

    def set_busy(self, running):
        self.busy = running
        widgets = [
            self.back,
            self.save_btn,
            self.choose,
            self.title,
            self.prev,
            self.go,
            *self.steps[:3],
        ]
        for line in self.side.winfo_children():
            widgets.extend(w for w in line.winfo_children() if isinstance(w, tk.Entry))
        for widget in widgets:
            widget.configure(state="disabled" if running else "normal")
        if running:
            self.progress.pack(side="right", padx=7)
            self.progress.start(18)
        else:
            self.progress.stop()
            self.progress.pack_forget()

    def show(self, mode):
        self.stop()
        self.mode = mode
        for i, b in enumerate(self.tabs):
            self.mark(b, mode == i)
        self.tools.pack_forget()
        self.group.pack_forget()
        if mode == 2:
            self.tools.pack(side="bottom", fill="x", before=self.canvas, padx=18, pady=4)
        self.group.pack(side="bottom", fill="x", before=self.canvas, padx=16, pady=6)
        self.set_layer(self.layer)

    @staticmethod
    def mark(widget, active):
        widget.configure(bg=TEAL if active else BG, fg="white" if active else INK)

    def start(self):
        if self.busy:
            return
        raw, kind = self.raw(), self.kind
        try:
            prepare(kind, raw)
        except ValueError as exc:
            self.status.configure(text=str(exc), fg="#a52c1d")
            return
        if not self.exe or not Path(self.exe).is_file():
            self.select()
        if not self.exe or not Path(self.exe).is_file():
            return
        folder = self.base / (kind + datetime.now().strftime("-%Y%m%d-%H%M%S-%f"))
        self.data = self.folder = None
        self.steps[3].configure(state="disabled")
        self.set_busy(True)
        self.started = time.monotonic()
        self.stage = "启动求解器"

        def work():
            try:
                backend = resolve()
                backend.require("workstation")
                backend.workstation(
                    kind, raw, folder, self.exe, lambda msg: self.events.put(("stage", msg))
                )
                self.events.put(("done", folder))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=work, daemon=True).start()
        self.poll()

    def poll(self):
        while not self.events.empty():
            event, value = self.events.get()
            if event == "stage":
                self.stage = value
                continue
            self.set_busy(False)
            if event == "done":
                self.load(value)
            else:
                self.status.configure(text="计算未通过  ·  " + value[:120], fg="#a52c1d")
            return
        self.status.configure(text=f"{self.stage}     {int(time.monotonic() - self.started)} s")
        self.win.after(180, self.poll)

    def open_case(self):
        path = filedialog.askdirectory(title="选择含 summary.json 的计算目录", initialdir=self.base)
        if path:
            self.load(Path(path))

    def load(self, path):
        try:
            info = json.loads((path / "inputs.json").read_text(encoding="utf8"))
            stats = json.loads((path / "summary.json").read_text(encoding="utf8"))
            kind, raw = info["kind"], info["params"]
            prepare(kind, raw)
            with np.load(path / "section.npz", allow_pickle=False) as src:
                data = {key: src[key] for key in ("xy", "steps", "values", "final")}
            n = stats["zones"] // 2
            if (
                data["xy"].shape != (n, 4, 2)
                or data["final"].shape != (n, 4)
                or data["values"].shape != (31, n, 4)
                or data["steps"].shape != (31,)
                or not all(np.isfinite(v).all() for v in data.values())
            ):
                raise ValueError("剖面记录不完整")
            for v in (data["final"], data["values"]):
                if np.any((v[..., 2] < 0) | (v[..., 2] > 4)) or np.any(v[..., :2] < 0):
                    raise ValueError("Invalid field data")
            if np.any(data["xy"].max(axis=(0, 1)) <= 0):
                raise ValueError("Invalid geometry")
            self.form(kind, raw=raw)
            self.data, self.folder, self.stats = data, path, stats
            self.layer = 3 if kind == "road" else 1
            self.slider.set(0)
            self.goto(3)
            self.status.configure(text="已完成   /   " + path.name, fg=TEAL)
        except Exception as exc:
            self.data = self.folder = None
            self.status.configure(text="无法读取结果  ·  " + str(exc)[:120], fg="#a52c1d")

    def open_dir(self):
        if self.folder:
            if os.name == "nt":
                os.startfile(self.folder)
            else:
                webbrowser.open(self.folder.as_uri())

    def open_3d(self):
        if self.folder:
            webbrowser.open((self.folder / "fields/model.html").as_uri())

    def close(self):
        if self.busy:
            messagebox.showinfo("正在计算", "请等待当前求解完成后关闭，以保留完整结果。")
            return
        if self.leave():
            self.clear()
            self.win.destroy()

    def set_layer(self, layer):
        self.layer = layer
        for i, b in enumerate(self.layers):
            self.mark(b, layer == i)
        self.draw()

    def stop(self):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.playing = False
        self.play.configure(text="▶ 播放")

    def toggle(self):
        if self.playing:
            self.stop()
        elif self.mode == 2:
            if self.slider.get() == 30:
                self.slider.set(0)
            self.playing = True
            self.play.configure(text="Ⅱ 暂停")
            self.timer = self.win.after(200, self.tick)

    def tick(self):
        self.timer = None
        if self.slider.get() >= 30:
            self.stop()
            return
        self.slider.set(self.slider.get() + 1)
        self.timer = self.win.after(200, self.tick)

    def cards(self, rows):
        for (a, b), (title, value) in zip(self.metrics, rows):
            a.configure(text=title)
            b.configure(text=value)

    def draw(self):
        if self.stage_id < 0:
            return
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < 40:
            return
        road = self.kind == "road"
        if self.mode:
            self.draw_field(c, w, h, road)
            return
        c.delete("all")
        self.alert.configure(text="均质岩土   ·   小应变   ·   默认材料仅供演示，请依据勘察资料填写")
        self.caption.configure(
            text="矩形巷道  /  无支护贯通开挖"
            if road
            else "地表轮廓  /  坐标单位 m"
            if self.kind == "profile"
            else "四级边坡  /  平台宽度从坡脚向上依次标注"
        )
        if self.kind == "profile" and not self.entries["points"].get().strip():
            self.cards([("高差", "—"), ("折点", "0"), ("水平跨度", "—")])
            c.create_text(
                w / 2, h / 2 - 20, text="从左侧输入地表坐标", font=(FONT, -21, "bold"), fill=INK
            )
            c.create_text(
                w / 2,
                h / 2 + 18,
                text="例如逐行输入 0, 0 和 10, 8，可生成一个坡面。",
                font=(FONT, -15),
                fill=MUTED,
            )
            return
        try:
            p = self.validate_step(0)
        except ValueError as exc:
            self.cards([("几何检查", "待修改"), ("预览", "—"), ("尺寸", "—")])
            c.create_text(w / 2, h / 2, text=str(exc), fill="#a52c1d", font=(FONT, -16))
            return
        if road:
            self.cards(
                [
                    ("断面宽度", f"{p['width']} m"),
                    ("断面高度", f"{p['height']} m"),
                    ("开挖面积", f"{p['width'] * p['height']} m²"),
                ]
            )
            u = min((h - 50) / 40, (w - 110) / 40)
            x, y = w / 2, h / 2
            a, b = p["width"] * u / 2, p["height"] * u / 2
            c.create_rectangle(
                x - 20 * u, y - 20 * u, x + 20 * u, y + 20 * u, fill="#d3e9e8", outline=TEAL
            )
            for i in range(-19, 20):
                c.create_line(x + i * u, y - 20 * u, x + i * u, y + 20 * u, fill="#bfd9dc")
                c.create_line(x - 20 * u, y + i * u, x + 20 * u, y + i * u, fill="#bfd9dc")
            c.create_rectangle(x - a, y - b, x + a, y + b, fill="white", outline=NAVY, width=2)
            c.create_text(x, y - b - 16, text=f"宽 {p['width']} m", font=(FONT, -14, "bold"), fill=NAVY)
            c.create_text(
                x + a + 32, y, text=f"高 {p['height']} m", font=(FONT, -14, "bold"), fill=NAVY
            )
            c.create_text(
                x, h - 12, text="计算域 40 × 2 × 40 m     /     网格 1 m", fill=MUTED, font=(FONT, -13)
            )
        else:
            if self.kind == "profile":
                self.caption.configure(
                    text="\u5bfc\u5165\u5730\u8868   /   X-Z   /   \u7b49\u6bd4\u4f8b   /   \u7aef\u90e8\u6c34\u5e73\u5ef6\u4f38"
                )
                self.cards(
                    [
                        ("\u9ad8\u5dee", f"{p.height:g} m"),
                        ("\u6298\u70b9", str(len(p.terrain))),
                        ("\u6c34\u5e73\u8de8\u5ea6", f"{p.run:g} m"),
                    ]
                )
            else:
                self.cards(
                    [
                        ("总坡高", f"{p.height:g} m"),
                        ("各级坡角", f"{p.angle:g}°"),
                        ("水平投影（含平台）", f"{p.width - 2 * p.bench:.2f} m"),
                    ]
                )
            u = min((w - 72) / p.width, (h - 80) / (1.5 * p.height))
            x, y = (w - p.width * u) / 2, (h + 1.5 * p.height * u) / 2 + 4
            pts = [(x + i * u, y - j * u) for i, j in p.profile]
            c.create_polygon([(x, y), *pts, (w - x, y)], fill="#d3e9e8", outline="#9dbec3")
            c.create_line(pts, width=3, fill=NAVY)
            if p.terrain:
                c.create_line(pts[1:-1], width=3, fill=TEAL)
                for j, (a, b) in enumerate(pts[1:-1], 1):
                    c.create_oval(a - 4, b - 4, a + 4, b + 4, fill="white", outline=TEAL, width=2)
                    if len(p.terrain) <= 12:
                        c.create_text(a, b - 15, text=f"P{j}", font=(FONT, -12, "bold"), fill=TEAL)
            for i, width in enumerate(p.platforms):
                (a, b), (d, _) = pts[2 * i + 2 : 2 * i + 4]
                c.create_line(a, b, d, b, width=4, fill="#db773b")
                c.create_text(
                    (a + d) / 2, b - 14, text=f"{width:g} m", fill="#aa4f20", font=(FONT, -14, "bold")
                )
            for a, b in (pts[1], pts[-2]):
                c.create_line(a, b, a, y, fill=TEAL, dash=(4, 4))
            c.create_text(
                w / 2,
                y + 18,
                text=f"两侧各延伸 {p.bench:g} m     /     总宽 {p.width:.2f} m     /     厚度 4 m",
                font=(FONT, -13),
                fill=MUTED,
            )

    def draw_field(self, c, w, h, road):
        data, stats = self.data, self.stats
        idx = self.slider.get()
        replay = self.mode == 2
        layer = self.layer
        if road:
            self.cards(
                [
                    (name, f"{stats[key]:.3f} mm")
                    for name, key in zip(
                        ("最终顶板下沉", "最终底板隆起", "顶底板移近量"), ("roof", "floor", "closure")
                    )
                ]
            )
            title = "开挖卸荷过程" if replay else "开挖后平衡状态"
            warning = "塑性区按实算状态显示，未屈服时保持弹性颜色"
        else:
            self.cards(
                [
                    (name, f"{stats[key]:.5f}")
                    for name, key in zip(
                        ("安全系数 Fs", "稳定端", "失稳端"), ("factor_of_safety", "stable", "unstable")
                    )
                ]
            )
            title = f"独立回放  /  固定折减 {stats['factor']:g}" if replay else "强度折减  /  失稳端"
            warning = "安全系数仅作教学演示"
            if stats["contact"]:
                sides = {"left": "左侧", "right": "右侧", "base": "底部"}
                warning = (
                    "候选带接触"
                    + "、".join(sides[k] for k in stats["contact"])
                    + "边界，需扩大计算域复核"
                )
        self.alert.configure(text=warning + ("   ·   计算步不代表物理时间" if replay else ""))
        self.caption.configure(
            text=f"{title}    /    {LAYERS[layer]}    ·    中剖面    ·    {stats['zones']:,} 单元"
        )
        if replay:
            self.step.configure(text=f"第 {data['steps'][idx]} 步")
        series = (data["values"] if replay else data["final"][None])[:, :, layer]
        values = series[idx if replay else 0]
        limit = float(np.max(np.abs(series)))
        c.delete("all")
        xy = data["xy"]
        xmax, zmax = xy.max(axis=(0, 1))
        scale = min((w - 50) / xmax, (h - 76) / zmax)
        pts = xy * [scale, -scale] + [(w - xmax * scale) / 2, (h - 52 + zmax * scale) / 2]
        if layer == 2:
            colors = [FLAGS[int(v)] for v in values]
            for i, name in enumerate(("弹性", "曾屈服", "剪切", "拉伸", "剪拉")):
                x = w / 2 - 220 + i * 94
                c.create_rectangle(x, h - 35, x + 16, h - 19, fill=FLAGS[i], outline="")
                c.create_text(x + 22, h - 27, text=name, anchor="w", font=(FONT, -14), fill=INK)
        else:
            ramp = RAMPS[layer]
            lo = -limit if layer == 3 else 0
            ids = np.rint((values - lo) / max(limit - lo, 1e-24) * 128).astype(int)
            colors = [ramp[i] for i in ids]
            for i, color in enumerate(ramp):
                c.create_rectangle(
                    w / 2 - 193 + 3 * i, h - 35, w / 2 - 190 + 3 * i, h - 24, fill=color, outline=""
                )
            for x, v in [(w / 2 - 201, lo), (w / 2 + 201, limit)]:
                c.create_text(
                    x,
                    h - 30,
                    text=f"{v:.4g}",
                    anchor="e" if x < w / 2 else "w",
                    fill=INK,
                    font=(FONT, -13),
                )
            c.create_text(
                w / 2,
                h - 11,
                text=("无量纲" if layer == 1 else "mm") + ("   /   全过程统一色标" if replay else ""),
                fill=MUTED,
                font=(FONT, -12),
            )
        for poly, color in zip(pts, colors):
            c.create_polygon(poly.flatten().tolist(), fill=color, outline=color)


def main():
    root = tk.Tk()
    Workbench(root)
    root.mainloop()


if __name__ == "__main__":
    main()
