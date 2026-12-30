"""Tk controls for sensitivity and mesh comparisons, separate from single-case results."""

from copy import deepcopy
from datetime import datetime
import math
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog
import webbrowser

from .core.study import PARAMETERS, Design
from .core.joint import joint_jobs
from .joint_view import Matrix
from .study import make_study, load_design, run_study, refinement_plan, refine_study
from .study_report import interpretation

NAVY = "#18364a"
ACCENT = "#006f69"
MUTED = "#46617a"
ALERT = "#a33d19"
FONT = "Microsoft YaHei UI"


def grid_table(parent, columns):
    box = ttk.Frame(parent)
    tree = ttk.Treeview(
        box, columns=[name for name, w in columns], show="headings", selectmode="browse"
    )
    for name, w in columns:
        tree.column(name, anchor="center", width=w, minwidth=42)
        tree.heading(name, text=name)
    tree.tag_configure("ok", foreground=ACCENT)
    tree.tag_configure("run", background="#fff0d2", foreground="#804500")
    tree.tag_configure("bad", foreground=ALERT)
    bar = ttk.Scrollbar(box, command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    return box, tree


class StudyWindow:
    def __init__(self, app):
        from .desktop import button, label

        self.app = app
        self.running = False
        self.folder = self.result = None
        self.win = win = tk.Toplevel(app.win, bg="#edf1f4")
        win.title("研究    /    参数敏感性与网格收敛")
        win.transient(app.win)
        win.geometry(
            f"{min(1180, win.winfo_screenwidth() - 52)}x{min(734, win.winfo_screenheight() - 82)}"
        )
        win.minsize(990, 620)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.grab_set()
        top = tk.Frame(win, bg="#dce4eb")
        top.pack(fill="x")
        self.reset_button = button(top, "当前工程", self.current, top["bg"])
        self.reset_button.pack(side="left")
        self.open_button = button(top, "打开研究…", self.open, top["bg"])
        self.open_button.pack(side="left")
        self.copy_button = button(
            top, "复制方案", lambda: self.configure(self.source, joint=self.joint), top["bg"]
        )
        self.copy_button.pack(side="left")
        self.refine_button = button(top, "加精复核", self.refine, top["bg"], ACCENT)
        self.refine_button.pack(side="left")
        self.folder_button = button(top, "结果目录", self.open_dir, top["bg"])
        self.folder_button.pack(side="right")
        self.head = label(top, "", 14, NAVY, True, anchor="w")
        self.head.pack(side="left", padx=12, fill="x", expand=True)
        bottom = tk.Frame(win, bg="#e0e7ed")
        bottom.pack(side="bottom", fill="x")
        self.progress = ttk.Progressbar(bottom, length=168)
        self.progress.pack(side="right", padx=9, pady=6)
        self.status = label(bottom, "", 13, NAVY, anchor="w", justify="left", wraplength=765)
        self.status.pack(fill="x", expand=True, padx=8, pady=6)
        panel = tk.Frame(win, bg="#f5f7f9", width=256)
        panel.pack(side="left", fill="y", padx=(0, 6))
        panel.pack_propagate(False)

        def header(text):
            app.header(panel, text)

        self.inputs = []

        def line():
            row = tk.Frame(panel, bg=panel["bg"])
            row.pack(fill="x", padx=9, pady=1)
            return row

        header("目标材料")
        self.target = ttk.Combobox(line(), state="readonly", width=20)
        self.target.pack(fill="x", pady=3)
        self.target.bind("<<ComboboxSelected>>", self.update_params)
        self.inputs.append(self.target)
        self.flags = {}
        self.values = {}
        for key, (name, unit, sym) in PARAMETERS.items():
            row = line()
            flag = self.flags[key] = tk.BooleanVar()
            w = tk.Checkbutton(
                row,
                text=f"{name}  {sym}",
                variable=flag,
                bg=row["bg"],
                font=(FONT, -13),
                command=self.preview,
            )
            w.pack(side="left")
            self.inputs.append(w)
            self.values[key] = label(row, "", 13, MUTED)
            self.values[key].pack(side="right")
        header("对照方案")

        def field(name):
            row = line()
            label(row, name, 13, NAVY).pack(side="left")
            value = tk.StringVar()
            w = ttk.Entry(row, textvariable=value, width=10, justify="right")
            w.pack(side="right", pady=1)
            self.inputs.append(w)
            value.trace_add("write", lambda *_: self.preview())
            return value

        self.percent = field("对称扰动 (%)")
        self.tolerance = field("相邻变化容差 (%)")
        self.resolution = field("Fs 搜索分辨率")
        self.axis = ttk.Combobox(line(), state="readonly")
        self.axis.pack(fill="x", pady=3)
        self.axis.bind("<<ComboboxSelected>>", lambda _: self.preview())
        self.inputs.append(self.axis)
        self.rows = field("目标层行数")
        self.row_input = self.inputs[-1]
        self.note = label(line(), "", 12, MUTED, wraplength=234, justify="left", anchor="w")
        self.note.pack(fill="x", pady=1)
        self.pause = button(panel, "本工况结束后暂停", self.request_stop, "#e0e7ed", NAVY)
        self.pause.pack(side="bottom", fill="x", padx=7, pady=5)
        self.start_button = button(panel, "开始研究", self.start, ACCENT, "white")
        self.start_button.pack(side="bottom", fill="x", padx=7)
        main = tk.Frame(win, bg="#edf1f4")
        main.pack(side="left", fill="both", expand=True, padx=(0, 6), pady=5)
        self.foot = label(main, "", 13, NAVY, anchor="w", justify="left")
        self.foot.pack(side="bottom", fill="x", pady=6)
        self.tabs = ttk.Notebook(main)
        self.tabs.pack(fill="both", expand=True)

        def table(name, columns):
            tab, tree = grid_table(self.tabs, columns)
            self.tabs.add(tab, text="  " + name + "  ")
            return tree

        self.cases = table(
            "工况",
            [
                ("网格", 58),
                ("X × Y × Z", 112),
                ("扰动项", 150),
                ("输入值", 90),
                ("Fs", 78),
                ("稳定端", 78),
                ("失稳端", 78),
                ("状态", 77),
            ],
        )
        self.effects = table(
            "参数敏感性",
            [
                ("网格", 70),
                ("参数", 135),
                ("S", 95),
                ("下界", 92),
                ("上界", 92),
                ("方向", 100),
                ("点估计排名", 110),
            ],
        )
        self.drift = table(
            "敏感系数极差",
            [("参数", 130), ("三档 S 极差", 116), ("极差下界", 112), ("极差上界", 112), ("判断", 170)],
        )
        self.steps = table(
            "网格检查",
            [
                ("加密步骤", 118),
                ("工况", 145),
                ("变化率", 105),
                ("最小变化", 105),
                ("最大变化", 105),
                ("判定", 85),
            ],
        )
        self.image = tk.Canvas(self.tabs, bg="white", bd=0, highlightthickness=0)
        self.tabs.add(self.image, text="  对比图  ")
        self.extra = table(
            "加精复核",
            [
                ("加密步骤", 110),
                ("工况", 122),
                ("原变化范围", 152),
                ("加精后范围", 152),
                ("复核判定", 92),
            ],
        )
        self.matrix = Matrix(self.tabs)
        self.image.bind("<Configure>", self.redraw)
        self.tabs.bind("<<NotebookTabChanged>>", self.redraw)
        self.refinable = False
        self.current()

    def announce(self, text, color=NAVY):
        self.status.configure(text=text, fg=color)

    def current(self):
        raw = deepcopy(self.app.raw())
        self.configure(Design(self.app.kind, raw, layer=self.app.active_stratum))

    def configure(self, design, folder=None, *, joint=False):
        self.updating = True
        self.folder = folder
        self.result = None
        self.source = design
        self.head.configure(
            text=(folder.name + "    /    " if folder else "") + design.params.get("name", "边坡")
        )
        layers = design.params.get("strata")
        self.target.configure(values=[item["name"] for item in layers] if layers else ["均质材料"])
        self.target.current(design.layer)
        for key, v in self.flags.items():
            v.set(key in design.keys)
        self.percent.set(f"{design.percent:g}")
        self.tolerance.set(f"{design.tolerance:g}")
        self.resolution.set(f"{design.resolution:g}")
        self.axis.configure(
            values=[
                "水平加密 · 固定各层行数",
                "目标层竖向加密 · 固定水平网格",
                "联合网格 · 水平 × 目标层行数",
            ]
            if design.params.get("fit_layers")
            else ["剖面 XZ 加密 · 粗 / 标准 / 细"]
        )
        self.axis.current(2 if joint else int(bool(design.rows)))
        self.rows.set(",".join(str(n) for n in design.rows) if design.rows else "1,2,3")
        self.updating = False
        self.update_params()
        self.lock(False)

    def update_params(self, event=None):
        layers = self.source.params.get("strata")
        rock = layers[self.target.current()] if layers else self.source.params
        for key, v in self.values.items():
            v.configure(text=f"{rock.get(key, '')} {PARAMETERS[key][1]}")
        self.preview()

    def design(self):
        try:
            rows = (
                tuple(int(n.strip()) for n in self.rows.get().replace("，", ",").split(","))
                if self.axis.current() > 0
                else ()
            )
            return Design(
                self.source.kind,
                self.source.params,
                self.target.current(),
                tuple(k for k, v in self.flags.items() if v.get()),
                float(self.percent.get()),
                float(self.tolerance.get()),
                float(self.resolution.get()),
                rows,
            )
        except ValueError:
            raise ValueError("请输入数字，三档行数请用逗号隔开") from None

    def preview(self):
        if self.updating or self.running:
            return
        for tree in (self.cases, self.effects, self.steps, self.drift, self.extra):
            tree.delete(*tree.get_children())
        self.image.delete("all")
        self.result = None
        self.graph = None
        self.precision_text = None
        self.foot.configure(text="单因素对称扰动，三档网格各自重新计算基准。")
        self.tabs.select(0)
        self.joint = self.axis.current() == 2
        self.matrix.result = None
        self.matrix.canvas.delete("all")
        for i in (2, 4, 5):
            self.tabs.tab(i, state="hidden" if self.joint else "normal")
        self.tabs.tab(self.matrix.frame, state="disabled" if self.joint else "hidden")
        self.refinable = False
        self.refine_button.configure(state="disabled")
        self.progress.configure(value=0)
        self.note.configure(text="")
        self.start_button.configure(state="disabled")
        self.row_input.configure(
            state="normal" if self.axis.current() > 0 and not self.folder else "disabled"
        )
        try:
            d = self.design()
            jobs = joint_jobs(d) if self.joint else d.jobs()
        except (ValueError, KeyError, TypeError) as exc:
            self.announce(str(exc) + "    |    可用“打开研究”查看已有结果", ALERT)
            self.jobs = []
            return
        self.jobs = jobs
        self.progress.configure(maximum=len(jobs))
        for j in jobs:
            value = f"{j.value:g} {PARAMETERS[j.key][1]}" if j.sign else "—"
            self.cases.insert(
                "",
                "end",
                iid=j.name,
                values=(
                    j.name[:4].upper() if self.joint else f"M{j.mesh}",
                    " × ".join(map(str, j.shape)),
                    j.label,
                    value,
                    "—",
                    "—",
                    "—",
                    "待算",
                ),
            )
        count = " / ".join(f"{math.prod(j.shape):,}" for j in jobs[:3])
        self.note.configure(text=f"{len(jobs)} 个工况  ·  单元数\n{count}")
        self.start_button.configure(state="normal", text="复核并继续" if self.folder else "开始研究")
        if self.joint:
            self.note.configure(
                text=f"3 × 3 网格  ·  {len(jobs)} 个工况\n每组 {math.prod(jobs[0].shape):,} – {math.prod(jobs[8].shape):,} 个单元"
            )
            self.foot.configure(text="X 表示水平列数档位，Z 表示目标层行数档位。其余各层行数不变。")
        axis = "联合网格" if self.joint else d.axis
        self.announce(f"{axis}    |    共 {len(jobs)} 次强度折减，逐项保存，可在工况之间暂停。")

    def lock(self, busy):
        self.running = busy
        self.refine_button.configure(
            state="normal" if not busy and self.result and self.refinable else "disabled"
        )
        for w in self.inputs:
            w.configure(
                state="disabled"
                if busy or self.folder
                else "readonly"
                if isinstance(w, ttk.Combobox)
                else "normal"
            )
        if self.axis.current() == 0:
            self.row_input.configure(state="disabled")
        for button in (self.open_button, self.reset_button):
            button.configure(state="disabled" if busy else "normal")
        self.copy_button.configure(state="normal" if self.folder and not busy else "disabled")
        self.folder_button.configure(state="normal" if self.folder else "disabled")
        self.start_button.configure(
            state="disabled" if busy or not self.jobs else "normal",
            text="复核并继续" if self.folder else "开始研究",
        )
        self.pause.configure(state="normal" if busy else "disabled")

    def open(self, folder=None):
        if not folder:
            folder = filedialog.askdirectory(
                parent=self.win,
                title="选择含 study.json 或 joint.json 的研究目录",
                initialdir=self.app.base / "studies",
            )
        if not folder:
            return
        try:
            folder = Path(folder)
            joint = (folder / "joint.json").is_file()
            self.configure(load_design(folder, joint=joint), folder, joint=joint)
            if all((folder / j.name / "fos.json").is_file() for j in self.jobs):
                if (folder / "results.json").is_file() and (folder / "comparison.png").is_file():
                    self.start(review=True)
                else:
                    self.announce("已有工况，点击“复核并继续”生成完整汇总。")
            else:
                self.announce("研究未完成。点击“复核并继续”，通过复核的工况会直接复用。")
        except Exception as exc:
            self.announce("无法打开研究 · " + str(exc), ALERT)

    def open_dir(self):
        if self.folder:
            if os.name == "nt":
                os.startfile(self.folder)
            else:
                webbrowser.open(self.folder.resolve().as_uri())

    def refine(self, review=False):
        if not self.result or self.running:
            return
        fine, jobs, _ = refinement_plan(self.source, self.result)
        if not jobs:
            return
        if not review and not all(
            (self.folder / "precision" / j.name / "fos.json").exists() for j in jobs
        ):
            if not self.app.exe or not Path(self.app.exe).is_file():
                self.announce("请先设置 FLAC3D 控制台。", ALERT)
                return
        self.lock(True)
        self.halt = threading.Event()
        self.messages = queue.Queue()
        self.active = None
        self.progress.configure(maximum=len(jobs), value=0)

        def task():
            try:
                result = refine_study(
                    self.folder,
                    self.app.exe,
                    self.result,
                    lambda *args: self.messages.put(args),
                    self.halt.is_set,
                    review=review,
                )
                self.messages.put(("refined", "", result))
            except Exception as exc:
                self.messages.put(("error", "", str(exc)))

        threading.Thread(target=task, daemon=True).start()
        self.poll()

    def present_precision(self, data):
        if data is None:
            self.announce("已暂停加精，点击“加精复核”继续。")
            return
        self.extra.delete(*self.extra.get_children())

        def interval(s):
            return f"{s['lo']:.3f}% – {s['hi']:.3f}%"

        for old in self.result["steps"]:
            new = data["changes"].get(old["name"])
            if new:
                self.extra.insert(
                    "",
                    "end",
                    values=(
                        f"M{old['mesh'] - 1} → M{old['mesh']}",
                        old["label"],
                        interval(old),
                        interval(new),
                        new["state"],
                    ),
                    tags=("ok" if new["state"] == "通过" else "bad",),
                )
        self.progress.configure(value=len(data["records"]))
        self.tabs.select(5)
        self.start_button.configure(text="重新汇总并出图")
        self.foot.configure(
            text=f"加精复核后的网格判据    {data['status']}    /    搜索分辨率 {data['resolution']:g}    /    {len(data['records'])} 个工况\n主试验图表和敏感系数保留原分辨率。"
        )
        self.precision_text = self.foot["text"]
        self.announce("加精复核完成    |    详见结果目录下的 precision/comparison.csv", ACCENT)

    def start(self, review=False):
        if self.running or not self.jobs:
            return
        if not self.folder or not all((self.folder / j.name / "fos.json").is_file() for j in self.jobs):
            if not self.app.exe or not Path(self.app.exe).is_file():
                self.announce("请先在主窗口的计算菜单设置 FLAC3D 控制台。", ALERT)
                return
        try:
            if not self.folder:
                self.folder = make_study(
                    self.app.base / "studies" / datetime.now().strftime("study-%Y%m%d-%H%M%S-%f"),
                    self.design(),
                    joint=self.joint,
                )
            self.configure(load_design(self.folder, joint=self.joint), self.folder, joint=self.joint)
        except Exception as exc:
            self.announce(str(exc), ALERT)
            return
        self.lock(True)
        self.halt = threading.Event()
        self.messages = queue.Queue()
        self.done = 0
        self.active = None
        self.review = review
        joint = self.joint

        def task():
            def put(*args):
                self.messages.put(args)

            try:
                result = run_study(
                    self.folder, self.app.exe, put, self.halt.is_set, review=review, joint=joint
                )
                put("finish", "", result)
            except Exception as exc:
                put("error", "", str(exc))

        threading.Thread(target=task, daemon=True).start()
        self.poll()

    def request_stop(self):
        self.halt.set()
        self.pause.configure(state="disabled")
        self.announce("已请求暂停，正在等待当前工况结束。")

    def poll(self):
        while not self.messages.empty():
            action, name, row = self.messages.get_nowait()
            if action == "precision":
                self.progress.configure(value=row[0] - 1)
                self.announce(f"加精复核  {row[0]} / {row[1]}    |    {name}")
            elif action == "refined":
                self.lock(False)
                self.present_precision(row)
                return
            elif action == "start":
                self.active = name
                self.cases.set(name, "状态", "核算中")
                self.cases.item(name, tags=("run",))
                self.cases.see(name)
                phase = "复核输入和原始日志" if (self.folder / name).exists() else "重力平衡与强度折减"
                self.announce(f"进度 {self.done} / {len(self.jobs)}    |    {name}    |    {phase}")
            elif action in ("done", "verified"):
                self.done += 1
                self.progress.configure(value=self.done)
                for col, k in (("Fs", "fs"), ("稳定端", "lo"), ("失稳端", "hi")):
                    self.cases.set(name, col, f"{row[k]:.5f}")
                self.cases.set(name, "状态", "已复核" if action == "verified" else "已计算")
                self.cases.item(name, tags=("ok",))
                self.active = None
            elif action == "report":
                self.announce("生成对照图、CSV 与报告…")
            else:
                self.lock(False)
                if action == "error":
                    if self.active:
                        self.cases.set(self.active, "状态", "失败")
                        self.cases.item(self.active, tags=("bad",))
                    self.announce(str(row)[:190], ALERT)
                elif row is None:
                    self.announce(f"已暂停    |    已保存 {self.done} 个工况，稍后可打开研究继续。")
                else:
                    try:
                        self.present(row)
                    except (ValueError, OSError) as exc:
                        self.announce("无法显示图件，可点击复核并继续以重新生成 · " + str(exc), ALERT)
                return
        self.win.after(150, self.poll)

    def present(self, result):
        from PIL import Image

        self.result = result
        if self.joint:
            for name, cell in result["cells"].items():
                for e in cell["effects"]:
                    self.show_effect(name, e)
            for sweep in result["sweeps"]:
                for e in sweep["steps"]:
                    self.show_step(f"{e['start']} → {e['end']}", e)
            self.tabs.tab(self.matrix.frame, state="normal")
            self.matrix.show(result)
            self.tabs.select(self.matrix.frame)
            self.matrix.canvas.focus_set()
            self.start_button.configure(text="重新汇总并出图")
            steps = [e for sweep in result["sweeps"] for e in sweep["steps"]]
            counts = "  ·  ".join(
                f"{state} {sum(e['state'] == state for e in steps)}"
                for state in ("通过", "待辨别", "超限")
            )
            self.foot.configure(
                text=f"全部 {len(steps)} 项相邻对照    {counts}      /      九组敏感性{result['order']}\n"
                f"仅看加密到 X3Z3 的最后两步    {result['corner_status']}      /      变化上界最大 {result['worst_corner']:.3f}%"
            )
            self.announce(
                ("已复核" if self.review else "已完成")
                + "    |    结果目录含联合网格对比图、报告和明细表。",
                ACCENT,
            )
            return
        fine, jobs, _ = refinement_plan(self.source, result)
        self.refinable = bool(jobs)
        if jobs:
            self.refine_button.configure(state="normal")
            self.note.configure(
                text=f"{len(self.jobs)} 个主试验工况\n加精复核涉及 {len(jobs)} 个工况\n搜索分辨率 {fine.resolution:g}"
            )
        for e in result["effects"]:
            self.show_effect(f"M{e['mesh']}", e)
        for e in result["drift"]:
            self.drift.insert(
                "",
                "end",
                values=(
                    PARAMETERS[e["key"]][0],
                    f"{e['spread']:.4f}",
                    f"{e['lo']:.4f}",
                    f"{e['hi']:.4f}",
                    "差异可辨" if e["lo"] > 0 else "区间有重叠",
                ),
            )
        for e in result["steps"]:
            self.show_step(f"M{e['mesh'] - 1} → M{e['mesh']}", e)
        with Image.open(self.folder / "comparison.png") as im:
            self.graph = im.convert("RGB")
        self.tabs.select(4)
        self.start_button.configure(text="重新汇总并出图")
        self.foot.configure(text="\n".join(interpretation(result)))
        self.announce(
            ("复核通过" if self.review else "已完成")
            + "    |    结果目录含报告、图件、CSV、工程参数和求解日志。",
            ACCENT,
        )

        if jobs and (self.folder / "precision/refined.json").is_file():
            self.refine(review=True)

    def show_effect(self, name, e):
        self.effects.insert(
            "",
            "end",
            values=(
                name,
                PARAMETERS[e["key"]][0],
                f"{e['value']:.4f}",
                f"{e['lo']:.4f}",
                f"{e['hi']:.4f}",
                e["direction"],
                e["rank"],
            ),
        )

    def show_step(self, name, e):
        self.steps.insert(
            "",
            "end",
            values=(
                name,
                e["label"],
                f"{e['change']:.3f}%",
                f"{e['lo']:.3f}%",
                f"{e['hi']:.3f}%",
                e["state"],
            ),
            tags=("ok" if e["state"] == "通过" else "bad",),
        )

    def redraw(self, event=None):
        if getattr(self, "precision_text", None) and self.result:
            self.foot.configure(
                text=self.precision_text
                if self.tabs.index("current") == 5
                else "\n".join(interpretation(self.result)) + "    ·    另见加精复核"
            )
        if getattr(self, "graph", None) is None or self.tabs.index("current") != 4:
            return
        from PIL import ImageTk, Image

        w, h = self.image.winfo_width(), self.image.winfo_height()
        if min(w, h) < 50:
            return
        copy = self.graph.copy()
        copy.thumbnail((w, h), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(copy)
        self.image.delete("all")
        self.image.create_image(w // 2, h // 2, image=self.photo)

    def close(self):
        if self.running:
            self.announce("正在计算。请点击“本工况结束后暂停”，等待保存后再关闭。", ALERT)
            return
        self.win.destroy()
