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

from .bookmarks import Bookmarks, zoom_at
from .cut_view import CutView
from .comparison_view import ComparisonView, read_result, validate_project
from .workspace_view import WorkspaceView
from .study import save_json
from .cases import CASES, OPTIONS, defaults, geometry, prepare, normalize, slope_name
from .core.grid import preview
from .core.strata import plan_for
from .geology import Geology
from .layer_view import LayerView
from .monitor import Monitor
from .motion import displaced, folded
from .inspection import Inspection
from .publication import Publication
from .viewport import ViewTools, LAYERS, DASH, rgb, visible_section
from .import_view import import_surface
from .profiles import coordinates
from .solvers import resolve

NAVY, INK, MUTED = "#132c42", "#203953", "#516b82"
BG, LINE, TEAL = "#edf2f6", "#dbe5ed", "#00796e"
FONT = "Microsoft YaHei UI"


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
    "slope": "台阶式边坡",
    "road": "\u77e9\u5f62\u5df7\u9053",
    "profile": "\u81ea\u5b9a\u4e49\u5730\u8868",
}


def tool_icon(icon, color):
    from PIL import Image, ImageDraw, ImageTk

    im = Image.new("RGBA", (60, 60))
    d = ImageDraw.Draw(im)
    paths = {
        "new": [
            (12, 54, 12, 6, 35, 6, 48, 19, 48, 54, 12, 54),
            (35, 6, 35, 19, 48, 19),
            (20, 35, 40, 35),
            (30, 25, 30, 45),
        ],
        "open": [
            (6, 48, 6, 12, 23, 12, 29, 19, 50, 19, 50, 26),
            (6, 48, 15, 26, 56, 26, 48, 48, 6, 48),
        ],
        "save": [
            (7, 52, 7, 7, 45, 7, 53, 16, 53, 52, 7, 52),
            (18, 7, 18, 23, 40, 23, 40, 7),
            (16, 51, 16, 33, 44, 33, 44, 51),
        ],
        "in": [(6, 46, 17, 46, 33, 30, 53, 30), (19, 4, 19, 31), (8, 20, 19, 31, 30, 20)],
        "fit": [
            (6, 22, 6, 6, 22, 6),
            (38, 6, 54, 6, 54, 22),
            (54, 38, 54, 54, 38, 54),
            (22, 54, 6, 54, 6, 38),
        ],
        "grid": [
            (6, 6, 54, 6, 54, 54, 6, 54, 6, 6),
            (22, 6, 22, 54),
            (38, 6, 38, 54),
            (6, 22, 54, 22),
            (6, 38, 54, 38),
        ],
        "cube": [
            (6, 17, 30, 5, 54, 17, 54, 44, 30, 56, 6, 44, 6, 17, 30, 29, 54, 17),
            (30, 29, 30, 56),
        ],
        "clock": [(30, 14, 30, 31, 43, 38)],
    }
    if icon == "clock":
        d.ellipse((5, 5, 55, 55), outline=color, width=5)
    if icon == "run":
        d.polygon((12, 5, 54, 30, 12, 55), fill=color)
    for path in paths.get(icon, []):
        d.line(path, fill=color, width=5, joint="curve")
    return ImageTk.PhotoImage(im.resize((20, 20), Image.Resampling.LANCZOS))


class Workbench(
    WorkspaceView,
    ComparisonView,
    CutView,
    LayerView,
    Bookmarks,
    ViewTools,
    Monitor,
    Inspection,
    Publication,
    Geology,
):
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
        self.init_layers({})
        self.bench_summary = tk.StringVar()
        self.pan = [0, 0]
        self.zoom = 1.0
        self.grid = tk.BooleanVar(value=True)
        self.mesh = tk.BooleanVar(value=False)
        self.build()
        self.form("profile")
        win.protocol("WM_DELETE_WINDOW", self.close)
        for key, action in [
            ("<Control-n>", lambda: self.new("profile")),
            ("<Control-o>", self.open_project),
            ("<Control-s>", self.save),
            ("<Control-Shift-S>", self.save_analysis),
            ("<Control-i>", self.import_file),
            ("<Control-b>", self.save_camera),
            ("<F5>", self.start),
            ("<F6>", self.open_study),
            ("<F7>", self.toggle_cut),
            ("<F8>", self.compare_result),
            ("<F9>", self.open_pair_report),
            ("<Control-z>", self.layer_history),
            ("<Control-y>", lambda: self.layer_history(True)),
            ("<Home>", self.fit),
        ]:
            win.bind(key, lambda _, fn=action: None if self.busy else fn())

    def build(self):
        parent = self.win
        parent.option_add("*Menu.font", (FONT, -13))
        self.menu = tk.Menu(parent)
        parent.configure(menu=self.menu)
        self.menus = []

        def menu(name, items):
            m = tk.Menu(self.menu, tearoff=False)
            self.menu.add_cascade(label=name, menu=m)
            self.menus.append(m)
            for text, fn, key in items:
                if not text:
                    m.add_separator()
                else:
                    m.add_command(label=text, command=fn, accelerator=key)
            return m

        file = menu(
            "文件(F)",
            [
                ("新建地表工程", lambda: self.new("profile"), "Ctrl+N"),
                ("新建台阶式边坡", lambda: self.new("slope"), ""),
                ("新建矩形巷道", lambda: self.new("road"), ""),
                ("打开工程或工作区…", self.open_project, "Ctrl+O"),
                ("导入剖面…", self.import_file, "Ctrl+I"),
                ("保存工程…", self.save, "Ctrl+S"),
                ("保存分析工作区…", self.save_analysis, "Ctrl+Shift+S"),
            ],
        )
        self.recent = tk.Menu(file, tearoff=False, postcommand=self.list_projects)
        file.add_cascade(label="最近工程与工作区", menu=self.recent)
        file.add_separator()
        file.add_command(label="退出", command=self.close)
        view = menu(
            "视图(V)",
            [
                ("显示与色阶…", self.appearance, ""),
                ("适合窗口", self.fit, "Home"),
                ("放大", lambda: self.magnify(1.25), ""),
                ("缩小", lambda: self.magnify(0.8), ""),
            ],
        )
        self.bookmark_menu(view)
        view.add_separator()
        for text, var in [("坐标网格", self.grid), ("显示单元边线", self.mesh)]:
            view.add_checkbutton(label=text, variable=var, command=self.display_changed)
        menu(
            "模型(M)",
            [
                ("几何属性", lambda: self.focus_node("geometry"), ""),
                ("地层与材料", lambda: self.focus_node("rock"), ""),
                ("计算条件", lambda: self.focus_node("solve"), ""),
            ],
        )
        menu(
            "计算(S)",
            [
                ("开始计算", self.start, "F5"),
                ("敏感性与网格收敛…", self.open_study, "F6"),
                ("设置 FLAC3D 控制台…", self.select, ""),
            ],
        )
        result = menu(
            "结果(R)",
            [
                ("打开计算目录…", self.open_case, ""),
                ("结果文件夹", self.open_dir, ""),
                ("三维模型", self.open_3d, ""),
                ("三维剖切", self.toggle_cut, "F7"),
                ("工况对比 / 切换 A、B", self.compare_result, "F8"),
                ("对比报告…", self.open_pair_report, "F9"),
                ("科研出图与动画…", self.export_dialog, ""),
            ],
        )
        self.compare_recent = tk.Menu(result, tearoff=False, postcommand=self.list_companions)
        result.add_cascade(label="选择对照工况 B", menu=self.compare_recent)
        self.history = tk.Menu(result, tearoff=False, postcommand=self.list_history)
        result.add_cascade(label="最近计算", menu=self.history)
        self.examples = menu(
            "示例(E)",
            [
                (slope_name(4), lambda: self.new("slope"), ""),
                ("矩形巷道开挖", lambda: self.new("road"), ""),
                ("圆形巷道开挖", self.circle, ""),
                ("风化分层边坡", lambda: self.layer_example("weathered"), ""),
                ("倾斜软弱夹层边坡", lambda: self.layer_example("fitted"), ""),
                ("层状围岩巷道", lambda: self.layer_example("road"), ""),
                ("研究 · 夹层敏感性与网格", self.research_example, ""),
            ],
        )
        menu("帮助(H)", [("操作说明", self.help, "")])
        top = row(parent, "#ebedf0", pady=(0, 1))
        self.actions = []

        def tool(title, cmd, icon, color="#255785"):
            b = button(top, title, cmd, top["bg"], INK)
            b.image = tool_icon(icon, color)
            b.configure(
                image=b.image, compound="left", text=" " + title, font=(FONT, -13), padx=6, pady=5
            )
            b.pack(side="left", padx=1, pady=2)
            self.actions.append(b)
            return b

        def divider():
            tk.Frame(top, width=1, bg="#bcc3cb").pack(side="left", fill="y", padx=4, pady=6)

        tool("新建", lambda: self.new("profile"), "new")
        tool("打开", self.open_project, "open", "#ae7112")
        self.save_btn = tool("保存", self.save, "save")
        self.import_btn = tool("导入剖面", self.import_file, "in", "#087960")
        divider()
        tool("地层", lambda: self.focus_node("rock"), "cube", "#087960")
        tool("全图", self.fit, "fit")
        self.grid_menu = tk.Menu(top, tearoff=False)
        self.grid_menu.add_checkbutton(label="单元边线", variable=self.mesh, command=self.draw)
        self.grid_menu.add_checkbutton(
            label="坐标网格（中剖面）", variable=self.grid, command=self.display_changed
        )
        self.grid_menu.add_separator()
        self.grid_menu.add_command(label="显示与色阶…", command=self.appearance)

        def show_grid_menu():
            self.grid_menu.tk_popup(
                grid_button.winfo_rootx(), grid_button.winfo_rooty() + grid_button.winfo_height()
            )

        grid_button = tool("网格 ▾", show_grid_menu, "grid")
        divider()
        self.go = tool("计算 F5", self.start, "run", "#128150")
        self.study_button = tool("研究", self.open_study, "grid", "#00796e")
        tool("历史", self.open_case, "clock")
        tool("三维", self.open_3d, "cube")
        tool("显示", self.appearance, "grid", "#008379")
        self.probe_btn = tool("测点", self.toggle_points, "clock", "#ac5507")
        self.export_btn = tool("出图", self.export_dialog, "save", "#006e64")
        self.open_btn = tool("目录", self.open_dir, "open", "#ae7112")
        self.console = label(top, "", 12, MUTED)
        self.console.pack(side="right", padx=12)
        self.refresh_console()
        status = row(parent, "#e0e5eb", side="bottom")
        self.position = label(status, "", 12, INK, width=36)
        self.position.pack(side="right", padx=6)
        self.progress = ttk.Progressbar(status, mode="indeterminate", length=90)
        self.status = label(status, "就绪", 13, INK, anchor="w")
        self.status.pack(side="left", padx=8, pady=3)
        split = tk.PanedWindow(parent, orient="horizontal", bg="#aab2be", sashwidth=4, bd=0)
        split.pack(fill="both", expand=True)
        left = tk.PanedWindow(split, orient="vertical", bg="#b5bec8", sashwidth=4, bd=0)
        split.add(left, width=306, minsize=275, stretch="never")
        right = tk.PanedWindow(split, orient="vertical", bg="#aab2be", sashwidth=4, bd=0)
        split.add(right, minsize=660)
        objects = tk.Frame(left, bg="white")
        left.add(objects, height=189, minsize=125, stretch="never")
        self.sidebar = left
        self.header(objects, "工程对象")
        ttk.Style(self.win).configure("Model.Treeview", rowheight=26, font=(FONT, -13))
        self.tree = ttk.Treeview(
            objects, style="Model.Treeview", show="tree", selectmode="browse", height=5
        )
        bar = ttk.Scrollbar(objects, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.setup_layer_tree()
        self.icons = {
            k: tool_icon(n, col)
            for k, n, col in [
                ("root", "open", "#b07622"),
                ("geometry", "in", "#29728a"),
                ("rock", "cube", "#987021"),
                ("solve", "run", "#36824a"),
                ("fields", "grid", "#40699e"),
                ("movie", "clock", "#445e88"),
            ]
        }
        self.tree.insert("", "end", "root", text="工程", open=True, image=self.icons["root"])
        for key, text in [
            ("geometry", "几何"),
            ("rock", "材料   ·   Mohr-Coulomb"),
            ("solve", "计算条件"),
            ("fields", "计算云图"),
            ("movie", "过程回放"),
        ]:
            self.tree.insert("root", "end", key, text=text, image=self.icons[key])
        self.tree.bind("<<TreeviewSelect>>", self.pick)
        props = tk.Frame(left, bg="white")
        left.add(props, minsize=240, stretch="always")
        self.property_title = self.header(props, "属性")
        pane = tk.Canvas(props, bg="white", highlightthickness=0)
        scroll = ttk.Scrollbar(props, command=pane.yview)
        scroll.pack(side="right", fill="y")
        pane.configure(yscrollcommand=scroll.set)
        pane.pack(fill="both", expand=True)
        self.prop = tk.Frame(pane, bg="white")
        ident = pane.create_window(0, 0, anchor="nw", window=self.prop)
        pane.bind("<Configure>", lambda e: pane.itemconfigure(ident, width=e.width))
        self.prop.bind("<Configure>", lambda e: pane.configure(scrollregion=pane.bbox("all")))
        self.pane = pane
        viewport = tk.Frame(right, bg="#172331")
        right.add(viewport, minsize=315, stretch="always")
        strip = row(viewport, "#dfe4e9")
        self.setup_view(strip)
        self.cut_label = tk.StringVar(value="三维剖切  F7")
        self.setup_cut(viewport)
        self.setup_comparison(viewport)
        self.tabs = [
            button(strip, t, lambda j=i: self.show(j)) for i, t in enumerate(("几何", "云图", "回放"))
        ]
        self.layers = [button(strip, t, lambda j=i: self.set_layer(j)) for i, t in enumerate(LAYERS)]
        for i, b in enumerate(self.tabs + self.layers):
            b.configure(font=(FONT, -13), padx=6, pady=4)
            b.pack(side="left", padx=(16 if i == 3 else 1, 0), pady=2)
        self.tools = tk.Frame(viewport, bg="#e1e6eb")
        self.play = button(self.tools, "▶ 播放", self.toggle)
        self.play.pack(side="left")
        self.step = label(self.tools, "", 13, width=14)
        self.step.pack(side="right")
        self.slider = tk.Scale(
            self.tools,
            orient="horizontal",
            from_=0,
            to=30,
            showvalue=False,
            command=lambda _: self.draw(),
            highlightthickness=0,
        )
        self.slider.pack(side="left", expand=True, fill="x", padx=10)
        self.canvas = c = tk.Canvas(viewport, bg="#192634", highlightthickness=0, cursor="crosshair")
        c.pack(fill="both", expand=True)
        c.bind("<Configure>", lambda e: self.draw())
        c.bind("<MouseWheel>", lambda e: self.magnify(1.18 if e.delta > 0 else 1 / 1.18, e.x, e.y))
        c.bind("<Motion>", self.inspect)
        c.bind("<Double-Button-1>", lambda e: self.fit())
        for n in [1, 2]:
            c.bind(f"<ButtonPress-{n}>", lambda e: setattr(self, "drag", (e.x, e.y)))
            c.bind(f"<B{n}-Motion>", self.move)
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.spin)
        bottom = tk.Frame(right, bg="white")
        right.add(bottom, height=117, minsize=72, stretch="never")
        self.header(bottom, "输出   /   测点曲线")
        self.alert = label(bottom, "", 12, "#994410", anchor="w")
        self.alert.pack(fill="x", padx=7)
        self.log = tk.Text(
            bottom,
            height=3,
            font=("Consolas", -13),
            fg="#283e54",
            wrap="word",
            bd=0,
            padx=6,
            state="disabled",
        )
        self.log.pack(fill="both", expand=True)
        self.setup_inspection()
        self.setup_plot(right, bottom)
        self.note("就绪    Ctrl+I 导入剖面    |    在工程树中选择对象编辑属性    |    F5 计算")

    def header(self, frame, title):
        h = label(frame, title, 13, "#23384a", True, anchor="w", padx=8, pady=3)
        h.configure(bg="#cdd6df")
        h.pack(fill="x")
        return h

    def note(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", time.strftime("[%H:%M:%S]  ") + text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def list_projects(self):
        self.recent.delete(0, "end")
        directory = self.base / "projects"
        files = [p for ext in ("*.json", "*.fwz") for p in directory.glob(ext) if p.is_file()]
        for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:12]:
            label = ("工作区  ·  " if p.suffix.lower() == ".fwz" else "") + p.stem
            self.recent.add_command(label=label, command=lambda path=p: self.open_project(path))

    def list_history(self):
        self.history.delete(0, "end")
        for p in sorted(
            self.base.glob("*/summary.json"), key=lambda p: p.stat().st_mtime, reverse=True
        )[:15]:
            self.history.add_command(
                label=p.parent.name, command=lambda path=p.parent: self.restore(path)
            )

    def restore(self, path):
        self.load(path, check_leave=True)

    def help(self):
        messagebox.showinfo(
            "工作区操作",
            "Ctrl+I 导入 DXF、CSV、PNG 或 JPG。\nCtrl+S 保存模型参数。Ctrl+Shift+S 保存计算结果与视图。Ctrl+O 打开工程或工作区。\n在工程对象树中选择几何、地层与材料或计算条件。\n地层 → 绘制分界线，单击加点，右键完成。双击地层编辑参数。\n单击地层图标切换显隐，右键可隔离、定位或全部显示。\nF5 启动求解，F6 进行参数敏感性和网格对照。F7 开关三维剖切，F8 对比工况，F9 打开对比报告。\n显示可设颜色与色阶，视图菜单可开关单元边线。\n三维左键旋转，中键平移，滚轮缩放，双击全图。Ctrl+B 保存视角，可一并保存剖切。\n单击锁定单元读数，Esc 解除。右键可布点、切换网格或出图。\n测点模式下单击中剖面布点，勾选对比，点击曲线定位计算步。\n坐标为模型局部坐标。变形倍数仅影响显示。",
        )

    def refresh_console(self):
        self.console.configure(
            text="FLAC3D 7  ·  已配置" if self.exe and Path(self.exe).is_file() else "控制台未配置"
        )

    def new(self, kind):
        if self.leave():
            self.form(kind)

    def circle(self):
        if self.leave():
            self.form("road", raw=dict(defaults("road"), shape="圆形", name="圆形巷道"))

    def focus_node(self, key):
        self.tree.focus(key)
        self.tree.selection_set(key)
        self.tree.see(key)

    def pick(self, event=None):
        if not self.tree.selection() or self.busy:
            return
        key = self.tree.selection()[0]
        i = self.layer_node(key)
        if i is not None:
            self.active_stratum = i
            key = "rock"
        if key in ("fields", "movie"):
            if self.data is not None:
                if self.mode != (1 if key == "fields" else 2) or self.selected != "result":
                    self.show(1 if key == "fields" else 2)
            else:
                self.status.configure(text="尚无结果，请先计算或从结果菜单打开历史记录")
            return
        self.end_comparison()
        self.editor(key)
        if key in ("geometry", "rock"):
            self.show(0)
        else:
            self.draw()

    def editor(self, key):
        self.draw_line = self.line_drag = None
        self.selected = key
        self.pane.yview_moveto(0)
        for child in self.prop.winfo_children():
            child.destroy()
        self.property_title.configure(text="属性   /   " + self.tree.item(key, "text"))

        if key == "rock":
            self.layer_panel()
            if self.strata:
                return

        def field(name, var, unit=""):
            line = row(self.prop, "#e3e7eb")
            label(line, name, 13, anchor="w", width=13, padx=6).pack(side="left")
            tk.Entry(
                line,
                textvariable=var,
                font=(FONT, -13),
                bd=0,
                justify="right",
                relief="flat",
                highlightthickness=1,
                highlightbackground="#dce2e9",
                highlightcolor="#448ccd",
                width=9,
            ).pack(side="left", fill="x", expand=True, ipady=3)
            label(line, unit, 12, MUTED, width=6).pack(side="right")

        if key == "root":
            field("工程名称", self.name)
            label(
                self.prop,
                "模型单位   m / kg / s\n"
                + (f"{len(self.strata)} 层" if self.strata else "均质模型")
                + "   ·   小应变",
                13,
                justify="left",
            ).pack(anchor="w", padx=6, pady=8)
            return
        if key == "geometry" and self.kind == "profile":
            label(self.prop, "地表折点   X, Z   (m)     每行一个点", 13).pack(
                anchor="w", padx=5, pady=4
            )
            frame = row(self.prop)
            sb = ttk.Scrollbar(frame)
            sb.pack(side="right", fill="y")
            box = self.coords = tk.Text(
                frame,
                height=7,
                width=16,
                font=("Consolas", -14),
                undo=True,
                bd=1,
                relief="solid",
                yscrollcommand=sb.set,
            )
            sb.configure(command=box.yview)
            box.pack(fill="x")
            box.insert("1.0", self.entries["points"].get())
            box.edit_modified(False)

            def edit(_):
                if box.edit_modified():
                    self.entries["points"].set(box.get("1.0", "end-1c"))
                    box.edit_modified(False)

            box.bind("<<Modified>>", edit)

        def option(k, title):
            line = row(self.prop, "#e3e7eb")
            label(line, title, 13, anchor="w", width=11, padx=6).pack(side="left")
            box = ttk.Combobox(
                line,
                textvariable=self.entries[k],
                width=14,
                state="readonly",
                values=OPTIONS[k],
                font=(FONT, -13),
            )
            box.pack(side="left", fill="x", expand=True, pady=2)
            box.bind("<<ComboboxSelected>>", lambda _: self.editor(key))

        road = self.kind == "road"
        if key == "geometry":
            if road:
                option("shape", "巷道断面")
            option("density_level", "自动划网")
            if self.kind == "slope":
                self.bench_table()
                self.header(self.prop, "计算域")
        if key == "rock" and road:
            option("law", "本构模型")
        for k, name, unit, *_ in CASES[self.kind]:
            if road:
                if self.entries["shape"].get() == "圆形":
                    if k == "height":
                        continue
                    if k == "width":
                        name = "直径"
                if self.entries["law"].get() == "弹性" and k in (
                    "friction",
                    "cohesion",
                    "dilation",
                    "tension",
                ):
                    continue
            if ("geometry", "rock", "solve")[self.field_stage(k)] == key:
                field(name, self.entries[k], unit)
        if key == "geometry":
            tk.Checkbutton(
                self.prop, text="预览单元边线", variable=self.mesh, command=self.draw, bg="white"
            ).pack(anchor="w")
        if key == "geometry" and self.kind == "slope":
            button(self.prop, "转为自由折点", self.convert).pack(fill="x")
        hints = {
            "geometry": "断面尺寸输入偶数米 · 厚度 2 m"
            if self.kind == "road"
            else "最后一行无平台宽度，坡顶延伸单独设置"
            if self.kind == "slope"
            else "双击视图恢复全图",
            "rock": "按外接圆换算强度参数"
            if road and self.entries["law"].get() == "Drucker-Prager"
            else "均质参数作用于整个计算域",
            "solve": "开挖前先建立初始应力平衡"
            if self.kind == "road"
            else "回放系数不参与安全系数搜索",
        }
        label(self.prop, hints[key], 12, MUTED).pack(anchor="w", padx=6, pady=6)

    def leave(self):
        if self.busy:
            return False
        if self.dirty:
            answer = messagebox.askyesnocancel("保存工程", "离开前保存当前工程吗？")
            if answer is None or (answer and not self.save()):
                return False
        self.dirty = False
        return True

    def select(self):
        exe = filedialog.askopenfilename(
            title="选择 FLAC3D 7 Console", filetypes=[("FLAC3D Console", "*console*.exe")]
        )
        if exe:
            self.exe = exe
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
                initialdir=self.base / "projects",
                filetypes=[
                    ("工程或工作区", "*.json *.fwz"),
                    ("分析工作区", "*.fwz"),
                    ("工程文件", "*.json"),
                ],
            )
        if path:
            if Path(path).suffix.lower() == ".fwz":
                return self.open_analysis(Path(path))
            try:
                info = json.loads(Path(path).read_text(encoding="utf8"))
                validate_project(info["kind"], info["params"])
                if not self.leave():
                    return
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
            if Path(path).suffix.lower() == ".fwz":
                raise ValueError("保存工程请选择 .json，保存工作区请用 Ctrl+Shift+S")
            save_json(Path(path), dict(kind=self.kind, params=self.raw()))
            self.project = Path(path)
            self.status.configure(text="已保存   " + self.project.name, fg=TEAL)
            self.dirty = False
            return True
        except (OSError, ValueError) as exc:
            self.status.configure(text=str(exc), fg="#b04c23")
            return False

    def bench_vars(self, item):
        variables = {
            k: tk.StringVar(value=6 if k == "width" and item.get(k) is None else item[k])
            for k in ("height", "angle", "width")
        }
        for v in variables.values():
            v.trace_add("write", self.changed)
        return variables

    def resize_benches(self, count):
        if self.busy or self.kind != "slope" or count == self.count or not 1 <= count <= 32:
            return
        while len(self.bench_rows) < count:
            last = self.bench_rows[-1]
            self.bench_rows.append(
                self.bench_vars(dict(height=last["height"].get(), angle=last["angle"].get(), width=6))
            )
        if self.name.get() == slope_name(self.count):
            self.name.set(slope_name(count))
        self.count = count
        self.editor("geometry")
        self.changed()

    def bench_table(self):
        line = row(self.prop, "#e3e7eb")
        label(line, "台阶数量", 13, anchor="w", padx=6).pack(side="left")
        self.count_box = ttk.Combobox(
            line, values=list(range(1, 33)), state="readonly", font=(FONT, -13), width=5
        )
        self.count_box.set(self.count)
        self.count_box.pack(side="right", padx=4, pady=2)
        self.count_box.bind(
            "<<ComboboxSelected>>", lambda _: self.resize_benches(int(self.count_box.get()))
        )
        label(line, "坡脚 → 坡顶", 12, MUTED).pack(side="right", padx=4)
        table = row(self.prop, "#dce2e9")
        for j, title in enumerate(("编号", "高度 m", "坡面角 °", "平台宽 m")):
            table.columnconfigure(j, weight=(2, 3, 3, 4)[j], uniform="bench")
            label(table, title, 12, INK, anchor="center", pady=4).grid(row=0, column=j, sticky="ew")
        for n, record in enumerate(self.bench_rows[: self.count], 1):
            label(table, f"台阶 {n}", 12, INK).grid(row=n, column=0, sticky="nsew")
            for j, k in enumerate(("height", "angle", "width"), 1):
                if j == 3 and n == self.count:
                    label(table, "—", 13, MUTED).grid(row=n, column=j, sticky="nsew")
                    continue
                cell = tk.Entry(
                    table,
                    textvariable=record[k],
                    font=("Consolas", -14),
                    width=4,
                    justify="center",
                    bd=0,
                    highlightthickness=1,
                    highlightbackground="#dce2e9",
                    highlightcolor="#448ccd",
                )
                cell.grid(row=n, column=j, sticky="ew", ipady=4)
        tk.Label(
            self.prop,
            textvariable=self.bench_summary,
            bg="#edf3f7",
            fg="#204968",
            anchor="w",
            padx=6,
            pady=5,
            font=(FONT, -13, "bold"),
        ).pack(fill="x")

    def raw(self):
        values = {k: v.get() for k, v in self.entries.items()}
        if self.kind == "slope":
            values["benches"] = [
                dict(
                    height=item["height"].get(),
                    angle=item["angle"].get(),
                    width=item["width"].get() if n < self.count else None,
                )
                for n, item in enumerate(self.bench_rows[: self.count], 1)
            ]
        return {
            **values,
            "probes": self.probes,
            "strata": self.strata,
            "fit_layers": self.fit_layers,
            "name": self.name.get().strip() or NAMES[self.kind],
        }

    def form(self, kind, reset=False, raw=None, *, swapping=False):
        if self.busy:
            return
        if not swapping:
            self.end_comparison(redraw=False)
        self.reset_cut()
        self.kind = kind
        self.data = self.folder = self.project = None
        self.mode = 0
        self.dirty = False
        values = normalize(kind, raw or defaults(kind))
        self.init_layers(values)
        self.volume = self.solid = self.angle = self.motion = self.pin = self.pin_item = None
        self.factor.set("原形")
        self.metric.configure(values=self.metric_names(False))
        self.metric.current(0)
        self.view.set("中剖面")
        self.probes = [
            [float(x), float(z)]
            for x, z in values.get("probes", [])
            if math.isfinite(float(x)) and math.isfinite(float(z))
        ]
        self.sync_points(keep=swapping)
        self.bench_rows = (
            [self.bench_vars(item) for item in values.get("benches", [])] if kind == "slope" else []
        )
        self.count = len(self.bench_rows)
        default_name = (
            slope_name(self.count)
            if kind == "slope"
            else values["shape"] + "巷道"
            if kind == "road"
            else NAMES[kind]
        )
        self.name = tk.StringVar(value=values.get("name", default_name))
        self.entries = {
            k: tk.StringVar(value=values.get(k, v)) for k, v in defaults(kind).items() if k != "benches"
        }
        if kind == "profile":
            self.entries["points"] = tk.StringVar(value=values.get("points", ""))
        for v in self.entries.values():
            v.trace_add("write", self.changed)
        self.name.trace_add("write", self.rename)
        self.rename()
        self.dirty = False
        self.node_names()
        if swapping:
            return
        self.focus_node("geometry")
        self.editor("geometry")
        self.show(0)
        self.fit()
        self.status.configure(text="就绪", fg=INK)

    def rename(self, *_):
        self.dirty = True
        self.tree.item("root", text=self.name.get() or NAMES[self.kind])
        self.win.title(f"{self.name.get()}    —    岩土工作台 0.20.0")

    def node_names(self):
        self.sync_layer_tree()
        road = self.kind == "road"
        title = self.entries["shape"].get() + "巷道" if road else NAMES[self.kind]
        law = self.entries["law"].get() if road else "Mohr-Coulomb"
        self.tree.item("geometry", text=title + "   /   几何")
        self.tree.item(
            "rock",
            text=f"地层与材料   ·   {len(self.strata)} 层"
            if self.strata
            else "地层与材料   ·   " + law,
        )

    def changed(self, *_):
        self.end_comparison(redraw=False)
        self.reset_cut()
        self.hidden_layers = set()
        if self.kind == "road" and self.name.get() in ("矩形巷道", "圆形巷道"):
            self.name.set(self.entries["shape"].get() + "巷道")
        self.draw_line = self.line_drag = None
        self.node_names()
        self.solid = self.volume = self.motion = self.pin = None
        self.dirty = True
        self.data = self.folder = None
        self.show(0)
        self.status.configure(text="参数已修改，F5 重新计算", fg=INK)

    def convert(self):
        try:
            spec = prepare(self.kind, self.raw())
            if spec.platforms[-1] < spec.bench - 1e-6:
                raise ValueError("自由折点需对称外延，坡顶延伸应不短于坡脚延伸")
            pts = list(spec.profile[1:-1])
            if spec.platforms[-1] > spec.bench + 1e-6:
                pts.append((spec.width - spec.bench, 1.5 * spec.height))
            raw = dict(
                self.raw(),
                points=coordinates([(x - spec.bench, z - spec.height / 2) for x, z in pts]),
            )
            self.form("profile", raw=raw)
            self.dirty = True
        except ValueError as exc:
            self.status.configure(text=str(exc), fg="#ab4425")

    @staticmethod
    def field_stage(key):
        if key in ("factor", "pressure", "ratio"):
            return 2
        if key in ("density", "friction", "cohesion", "young", "poisson", "tension", "dilation"):
            return 1
        return 0

    def set_busy(self, running):
        if running:
            self.reset_visibility()
        self.busy = running
        state = "disabled" if running else "normal"
        for b in self.actions:
            b.configure(state=state)
        for i in range(len(self.menus)):
            self.menu.entryconfigure(i, state=state)

        def lock(frame):
            for w in frame.winfo_children():
                if isinstance(w, ttk.Combobox):
                    w.configure(state="disabled" if running else "readonly")
                elif isinstance(w, (tk.Text, tk.Entry, tk.Button, tk.Checkbutton)):
                    w.configure(state=state)
                else:
                    lock(w)

        self.show(0)
        lock(self.prop)
        if running:
            self.progress.pack(side="right")
            self.progress.start()
        else:
            self.progress.stop()
            self.progress.pack_forget()

    def show(self, mode):
        if mode and self.data is None:
            return
        self.stop()
        self.mode = mode
        if not mode:
            self.end_comparison(redraw=False)
            self.reset_cut()
        if mode:
            self.reset_visibility()
            self.draw_line = self.line_drag = None
        if not mode:
            self.pin = None
        if mode:
            key = "movie" if mode == 2 else "fields"
            if self.tree.selection() != (key,):
                self.focus_node(key)
            self.editor_result()
        elif getattr(self, "selected", None) == "result":
            self.focus_node("geometry")
            self.editor("geometry")
        self.tools.pack_forget()
        if mode == 2:
            self.tools.pack(side="bottom", fill="x", before=self.canvas)
        for i, b in enumerate(self.tabs):
            b.configure(state="disabled" if i and self.data is None else "normal")
            self.mark(b, i == mode)
        for i, b in enumerate(self.layers):
            b.configure(state="normal" if mode and (i != 4 or self.motion is not None) else "disabled")
        self.export_btn.configure(state="normal" if mode else "disabled")
        if mode and self.volume is None:
            self.angle = None
            self.view.set("中剖面")
        self.open_btn.configure(state="normal" if self.folder else "disabled")
        self.set_layer(self.layer)
        self.refresh_pair()

    def editor_result(self):
        self.selected = "result"
        self.pane.yview_moveto(0)
        for child in self.prop.winfo_children():
            child.destroy()
        self.property_title.configure(text="属性   /   计算结果")
        stats = self.stats
        rows = [("单元数", stats["zones"])]
        if self.kind == "slope":
            spec = prepare(self.kind, self.raw())
            rows.extend([("台阶数量", self.count), ("整体边坡角", f"{spec.overall_angle:.2f}°")])
        rows += (
            [
                ("顶板下沉", f"{stats['roof']:.3f} mm"),
                ("底板隆起", f"{stats['floor']:.3f} mm"),
                ("移近量", f"{stats['closure']:.3f} mm"),
            ]
            if self.kind == "road"
            else [
                ("安全系数", stats["factor_of_safety"]),
                ("稳定端", stats["stable"]),
                ("失稳端", stats["unstable"]),
                ("回放折减系数", stats["factor"]),
            ]
        )
        if self.strata:
            rows.append(
                (
                    "地层划分",
                    f"{len(self.strata)} 层  /  " + ("贴层网格" if self.fit_layers else "单元中心"),
                )
            )
        for title, value in rows:
            line = row(self.prop, "#e3e7eb")
            label(line, title, 13, anchor="w", width=14, padx=6, pady=4).pack(side="left")
            label(line, str(value), 13, INK, True, anchor="e", padx=8).pack(side="right")
        bar = row(self.prop)
        tk.Checkbutton(
            bar, text="显示单元边线", variable=self.mesh, command=self.draw, bg="white"
        ).pack(side="left")
        ttk.Button(bar, textvariable=self.cut_label, command=self.toggle_cut, width=15).pack(
            side="right", padx=5, pady=2
        )

        compare = row(self.prop)
        if self.pair:
            ttk.Button(compare, text="对比报告  F9", command=self.open_pair_report).pack(
                side="right", padx=5
            )
        ttk.Button(compare, textvariable=self.compare_label, command=self.compare_result).pack(
            side="left", expand=True, fill="x", padx=5, pady=(0, 2)
        )
        ttk.Button(self.prop, text="保存工作区…    Ctrl+Shift+S", command=self.save_analysis).pack(
            fill="x", padx=5, pady=(0, 2)
        )
        self.inspector()

    def mark(self, b, active):
        b.configure(bg="#285c88" if active else "#f4f6f8", fg="white" if active else INK)

    def research_example(self):
        from .examples import study_example

        if self.leave():
            kind, raw = study_example()
            self.form(kind, raw=raw)
            self.active_stratum = 1
            self.focus_node("rock")
            self.open_study()

    def open_study(self):
        from .study_view import StudyWindow

        if self.busy or getattr(self, "exporting", False):
            return
        if getattr(self, "research", None) and self.research.win.winfo_exists():
            self.research.win.lift()
            return
        if self.draw_line is not None:
            self.status.configure(text="请先完成分界线或按 Esc 取消")
            return
        self.stop()
        self.research = StudyWindow(self)

    def start(self):
        if self.busy:
            return
        if self.draw_line is not None:
            self.status.configure(text="请先右键完成分界线或按 Esc 取消")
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
        self.data = self.folder = self.motion = self.pin = None
        self.note(self.name.get() + "  /  开始计算")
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
                self.note(value)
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
            self.restore(Path(path))

    def load(self, path, *, check_leave=False):
        try:
            record = read_result(path)
            if check_leave and not self.leave():
                return
            self.form(record.kind, raw=record.raw)
            self.install_result(record)
            self.layer = 3 if record.road else 1
            self.slider.set(0)
            self.win.update_idletasks()
            self.show(1)
            self.note(self.alert["text"])
            self.status.configure(text="已完成   /   " + record.path.name, fg=TEAL)
        except Exception as exc:
            self.status.configure(text="无法读取结果  ·  " + str(exc)[:120], fg="#a52c1d")

    def open_dir(self):
        if self.folder:
            folder = self.folder
            if folder.parent.suffix.lower() == ".fwz" and not folder.is_dir():
                folder = folder.parent.parent
            if os.name == "nt":
                os.startfile(folder)
            else:
                webbrowser.open(folder.resolve().as_uri())

    def close(self):
        if getattr(self, "research", None) and self.research.win.winfo_exists():
            self.research.win.lift()
            return
        if getattr(self, "exporting", False):
            messagebox.showinfo("正在出图", "请等待导出完成后关闭。")
            return
        if self.busy:
            messagebox.showinfo("正在计算", "请等待当前求解完成后关闭，以保留完整结果。")
            return
        if self.leave():
            self.win.destroy()

    def set_layer(self, layer):
        if layer == 4 and self.motion is None:
            layer = 0
        self.layer = layer
        for i, b in enumerate(self.layers):
            self.mark(b, self.mode and layer == i)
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

    def fit(self):
        self.zoom = 1.0
        self.pan = [0, 0]
        self.draw()

    def toggle_grid(self):
        self.grid.set(not self.grid.get())
        self.display_changed()

    def display_changed(self):
        try:
            self.save_preferences()
        except OSError:
            pass
        self.draw()

    def magnify(self, factor, x=None, y=None):
        c = self.canvas
        z = min(30, max(0.25, self.zoom * factor))
        center = ((c.winfo_width() - (115 if self.mode else 0)) / 2, c.winfo_height() / 2)
        self.pan = zoom_at(self.pan, self.zoom, z, center, (x, y))
        self.zoom = z
        self.draw()

    def move(self, e):
        self.pan[0] += e.x - self.drag[0]
        self.pan[1] += e.y - self.drag[1]
        self.drag = e.x, e.y
        self.draw()

    def spin(self, e):
        self.dragging = True
        if self.geology_drag(e):
            return
        if self.angle is None:
            if not self.picking:
                self.move(e)
            return
        a, b = self.angle
        self.angle = (
            (a + (e.x - self.drag[0]) * 0.55) % 360,
            max(-90, min(90, b + (e.y - self.drag[1]) * 0.55)),
        )
        self.view.set("自由旋转")
        self.drag = e.x, e.y
        self.draw()

    def inspect(self, e):
        if self.mode and self.pin is None:
            self.show_cell(*self.hit_cell(e.x, e.y))
        if self.angle is not None:
            self.position.configure(text="左键旋转  ·  中键平移  ·  滚轮缩放")
            return
        if not hasattr(self, "ox"):
            return
        x = (e.x - self.ox) / self.scale
        z = (self.oy - e.y) / self.scale
        self.position.configure(text=f"X {x:9.3f}   Z {z:9.3f}   m   |   {self.zoom:.2f}×")

    def draw(self):
        if self.angle is None and self.cut_source is not None:
            self.reset_cut()
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < 50:
            return
        c.delete("all")
        self.mesh_frame = None
        self.hits = {}
        self.preview_hits = {}
        self.legend_hits = {}
        self.cube_hits = {}
        self.pin_item = None
        self.graph()
        bg, model, grid = self.colors
        c.configure(bg=bg)
        self.ink = ink = "#1b384a" if rgb(bg) @ [0.299, 0.587, 0.114] > 145 else "#deedf8"
        road = self.kind == "road"
        blank = self.kind == "profile" and not self.entries["points"].get().strip()
        error = None
        try:
            p = geometry(self.kind, self.raw())
        except ValueError as exc:
            error = str(exc)
            p = None
        if not self.mode:
            self.plan = None
        if p and not self.mode:
            try:
                self.plan = plan_for(p, self.raw())
            except ValueError as exc:
                error = str(exc)
        self.param = p
        if self.kind == "slope":
            self.bench_summary.set(
                f"总坡高  {p.height:g} m     整体边坡角  {p.overall_angle:.2f}°" if p else "请检查参数"
            )
        rw = w - 115 if self.mode else w
        xmax, zmax = (100, 60) if not p else (40, 40) if road else (p.width, p.height * 1.5)
        s = self.scale = min((rw - 128) / xmax, (h - 134) / zmax) * self.zoom
        s = self.scale = max(s, 0.01)
        x = self.ox = (rw - xmax * s) / 2 + self.pan[0]
        y = self.oy = (h + zmax * s) / 2 + self.pan[1]

        def pt(a, b):
            return x + a * s, y - b * s

        step = 10 ** math.floor(math.log10(100 / s))
        step *= next(v for v in (1, 2, 5, 10) if v * step * s >= 55)
        if self.grid.get() and self.angle is None:
            for axis, lim, origin in [(0, w, x), (1, h, y)]:
                for i in range(
                    math.floor(-origin / (step * s)), math.ceil((lim - origin) / (step * s))
                ):
                    pos = origin + i * s * step
                    c.create_line(
                        *((pos, 0, pos, h) if not axis else (0, pos, w, pos)),
                        fill=grid,
                        dash=DASH[self.pattern],
                    )
                    if pos > 25 and pos < lim - 25:
                        c.create_text(
                            *((pos, h - 12) if not axis else (18, pos)),
                            text=f"{i * step * (1 - 2 * axis):g}",
                            fill=ink,
                            font=("Consolas", -11),
                        )
        self.alert.configure(text="均质材料  |  小应变  |  默认参数仅供教学演示")
        if not p:
            title = "正视图   /   XZ"
            c.create_text(
                w / 2,
                h / 2 - 14,
                text="Ctrl+I    导入剖面" if blank else error,
                fill=ink,
                font=(FONT, -17),
            )
            if blank:
                c.create_text(
                    w / 2,
                    h / 2 + 18,
                    text="DXF   /   CSV   /   PNG   /   JPG      或在左侧输入 X, Z 坐标",
                    fill=ink,
                    font=(FONT, -13),
                )
        elif self.mode:
            title = self.draw_field(c, w, h, road)
            self.show_cell(self.pin, self.pin_item)
        else:
            polys = preview(p, self.plan)
            spacing = self.entries["density_level"].get()
            if road:
                shape = p["shape"]
                dim = f"Ø {p['width']} m" if shape == "圆形" else f"{p['width']} × {p['height']} m"
                title = f"{shape}巷道   /   {dim}   ·   厚 2 m"
            else:
                title = f"高差 {p.height:g} m   ·   宽 {p.width:.2f} m   ·   厚 {p.depth:g} m"
                if self.kind == "slope":
                    title = (
                        f"{self.count} 个台阶   ·   整体边坡角 {p.overall_angle:.2f}°   ·   " + title
                    )
            mesh_title = (
                f"贴层网格 · 水平{spacing}" if self.plan and self.fit_layers else f"{spacing}网格"
            )
            title += f"    |    {mesh_title}   {len(polys) * 2:,} 单元"
            if self.angle is not None:
                self.render_solid(p, w, h, None, polys)
            else:
                shown, labels = visible_section(polys, self.plan, self.hidden_layers, self.mesh.get())
                if labels is not None:
                    palette = self.preview_colors()
                    fills = [palette[j] for j in labels]
                else:
                    fills = [model] * len(shown)
                self.paint(shown * [s, -s] + [x, y], fills, materials=labels)
                if not road and not self.hidden_layers:
                    pts = [pt(*q) for q in p.profile]
                    c.create_line(pts, width=2, fill=ink)
                    for i, (a, b) in enumerate(pts[1:-1], 1):
                        c.create_oval(a - 3, b - 3, a + 3, b + 3, outline="#161f27", fill="#ffd682")
                        if self.kind == "slope":
                            if i % 2 and len(pts) <= 18 and (pts[i + 1][0] - a) > 30:
                                u, v = pts[i + 1]
                                c.create_text(
                                    (a + u) / 2 - 9,
                                    (b + v) / 2 - 14,
                                    text=f"台阶 {(i + 1) // 2}",
                                    fill=ink,
                                    font=(FONT, -12),
                                    anchor="e",
                                )
                        elif len(pts) <= 15:
                            c.create_text(a, b - 14, text=f"P{i}", fill=ink, font=("Consolas", -12))
            if self.plan and self.hidden_layers:
                title = f"几何预览    /    可见 {len(self.strata) - len(self.hidden_layers)} / {len(self.strata)} 层    ·    计算仍包含全部 {len(polys) * 2:,} 个单元"
            self.draw_geology(pt, polys, error)
        if self.angle is None:
            self.markers()
        else:
            step = 10 ** math.floor(math.log10(90 / self.scale))
            step *= next(v for v in (1, 2, 5, 10) if v * step * self.scale >= 45)
            s = self.scale
        c.create_rectangle(0, 0, w, 27, fill="#202f40", outline="")
        c.create_text(12, 14, anchor="w", text=title, fill="#d9eaf6", font=(FONT, -13))
        for dx, dy, k, col in (
            [] if self.angle is not None else [(34, 0, "X", "#ff7d69"), (0, -34, "Z", "#64b5ff")]
        ):
            c.create_line(48, h - 46, 48 + dx, h - 46 + dy, width=2, arrow="last", fill=col)
            c.create_text(48 + dx * 1.3, h - 46 + dy * 1.3, text=k, fill=col)
        length = step * s
        c.create_line(w - 25 - length, h - 43, w - 25, h - 43, fill=ink, width=2)
        c.create_text(w - 25 - length / 2, h - 56, text=f"{step:g} m", fill=ink)

    def draw_field(self, c, w, h, road):
        data, stats = self.data, self.stats
        replay = self.mode == 2
        layer = self.layer
        idx = self.slider.get()
        if road:
            title = "开挖卸荷过程" if replay else "开挖后平衡状态"
            warning = f"最终  |  顶板下沉 {stats['roof']:.3f} mm    底板隆起 {stats['floor']:.3f} mm    移近 {stats['closure']:.3f} mm"
        else:
            title = f"独立回放  /  固定折减 {stats['factor']:g}" if replay else "强度折减  /  失稳端"
            title += f"   |   Fs = {stats['factor_of_safety']:.5f}"
            warning = (
                f"Fs {stats['factor_of_safety']:.5f}   [{stats['stable']:.5f}, {stats['unstable']:.5f}]"
            )
            if stats["contact"]:
                sides = {"left": "左", "right": "右", "base": "底"}
                warning += (
                    "    剪应变增量前 15% 中的剪切连通区接触"
                    + "、".join(sides[k] for k in stats["contact"])
                    + "边界，建议扩大计算域对比"
                )
        if self.strata and not road and not stats["contact"]:
            warning += "    |    分层边坡，请对比加密网格结果"
        self.alert.configure(text=warning + ("   |   计算步非物理时间" if replay else ""))
        if replay:
            self.step.configure(text=f"第 {data['steps'][idx]} 步")
        solid = self.angle is not None
        colors, key = self.field_scale(self.volume if solid else data)
        if solid:
            self.render_solid(self.param, w, h, colors)
        else:
            self.display_xy = displaced(data, self.motion, self.frame, self.magnification)
            self.paint(self.display_xy * [self.scale, -self.scale] + [self.ox, self.oy], colors)
            self.overlay_section()
        self.legend(w, h, key)
        scene = "外表面" if solid else "中剖面"
        if solid and self.cut_source is not None:
            scene = f"剖切 {self.volume['cut_axis']} = {self.volume['cut_at']:.3f} m"
        badge = f"变形 ×{self.magnification:g}" if self.magnification else "原形"
        if self.magnification and folded(
            data["xy"], displaced(data, self.motion, self.frame, self.magnification)
        ):
            badge += "   ⚠ 剖面网格折叠"
            self.alert.configure(text="变形显示产生网格折叠，请减小倍数或切换为自动。")
        if not solid and self.vectors.get() and self.motion:
            badge += f" + 矢量 ×{self.magnification or 1:g}"
        if self.pair:
            title = self.pair_letter() + "    /    " + title
        return f"{title}    /    {LAYERS[layer]}    ·    {scene}    ·    {badge}"


def main():
    root = tk.Tk()
    Workbench(root)
    root.mainloop()


if __name__ == "__main__":
    main()
