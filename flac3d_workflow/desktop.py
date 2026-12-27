"""Tk desktop workbench. Solver calls never run on the Tk event thread."""
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import shutil
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

import numpy as np

from .cases import CASES, defaults, prepare
from .solvers import resolve

NAVY, INK, MUTED = "#132c42", "#203953", "#516b82"
BG, LINE, TEAL = "#edf2f6", "#dbe5ed", "#00796e"
FONT = "Microsoft YaHei UI"
LAYERS = ("总位移", "剪应变增量", "塑性状态", "竖向位移")
FLAGS = ("#dce6ed", "#95a5b6", "#008d85", "#efa936", "#993a65")
PALETTES = (("#e5f6f1", "#61c4bd", "#147592", "#1c3061"),
            ("#fcf3dc", "#fbbe58", "#e8583e", "#741a4b"), FLAGS,
            ("#a32831", "#f2a67c", "#f7f7f5", "#8abed6", "#245782"))


def palette(colors):
    rgb = np.array([list(bytes.fromhex(c[1:])) for c in colors])
    v = np.linspace(0, len(rgb)-1, 129)
    table = np.stack([np.interp(v, np.arange(len(rgb)), channel) for channel in rgb.T], axis=1)
    return ["#%02x%02x%02x" % tuple(row) for row in table.astype(int)]


RAMPS = [palette(c) for c in PALETTES]


def label(parent, text, size=14, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, font=(FONT, -size, "bold" if bold else "normal"),
                    bg=parent["bg"], fg=color, **kw)


def button(parent, text, command, bg=BG, fg=INK):
    return tk.Button(parent, text=text, command=command, bg=bg, fg=fg, bd=0,
                     activebackground="#b9e7df", activeforeground=NAVY, cursor="hand2",
                     font=(FONT, -14, "bold"), padx=12, pady=7, relief="flat")


def row(parent, color="white", **pack):
    frame = tk.Frame(parent, bg=color)
    frame.pack(fill="x", **pack)
    return frame


class Workbench:
    def __init__(self, win, base=None, executable=None):
        self.win = win
        win.title("岩土工作台   /   FLAC3D Workflow")
        win.configure(bg=BG)
        win.geometry(f"{min(1400, win.winfo_screenwidth()-50)}x{min(930, win.winfo_screenheight()-90)}")
        win.minsize(1020, 650)
        self.base = Path(base or Path.home() / "FLAC3D-Workflow")
        self.exe = executable or os.getenv("FLAC3D_CONSOLE") or shutil.which("flac3d700_console.exe")
        self.settings = self.base / "console.txt"
        if not self.exe and self.settings.is_file():
            self.exe = self.settings.read_text(encoding="utf8").strip()
        self.events = queue.Queue()
        self.busy = self.playing = False
        self.folder = self.data = self.timer = None
        self.mode, self.kind, self.layer = 0, "slope", 0
        self.last = {}
        self.entries = {}
        bar = row(win, NAVY)
        label(bar, "◩   岩土工作台", 21, "white", True).pack(side="left", padx=20, pady=14)
        label(bar, "FLAC3D   /   数值分析", 14, "#a4c4d6").pack(side="left")
        self.choose = button(bar, "选择求解器", self.select, "#284961", "white")
        self.choose.pack(side="right", padx=16)
        self.console = label(bar, "", 13, "#ace7d5")
        self.console.pack(side="right")
        self.refresh_console()
        outer = tk.Frame(win, bg=BG)
        outer.pack(fill="both", expand=True, padx=15, pady=15)
        side = tk.Frame(outer, width=311, bg="white")
        side.pack(side="left", fill="y", padx=(0, 14))
        side.pack_propagate(False)
        self.switch = []
        tabs = row(side, padx=14, pady=14)
        for key, title in [("slope", "四级边坡"), ("road", "地下巷道")]:
            b = button(tabs, title, lambda k=key: self.form(k))
            b.pack(side="left", expand=True, fill="x", padx=2)
            self.switch.append(b)
        self.go = button(side, "▶   一键计算", self.start, TEAL, "white")
        self.go.pack(side="bottom", fill="x", padx=16, pady=(10, 14), ipady=4)
        actions = row(side, side="bottom", padx=16)
        self.recent = button(actions, "最近结果", self.latest)
        self.recent.pack(side="left", padx=(0, 4))
        self.recent.configure(padx=6)
        self.reset = button(actions, "恢复默认", lambda: self.form(self.kind, True))
        self.reset.pack(side="left")
        self.reset.configure(padx=6)
        self.history = button(actions, "打开历史结果", self.open_case)
        self.history.pack(side="right")
        self.history.configure(padx=6)
        scroll = ttk.Scrollbar(side)
        scroll.pack(side="right", fill="y")
        self.sc = tk.Canvas(side, bg="white", highlightthickness=0, yscrollcommand=scroll.set)
        self.sc.pack(fill="both", expand=True)
        scroll.configure(command=self.sc.yview)
        self.params = tk.Frame(self.sc, bg="white")
        self.sc.create_window(0, 0, window=self.params, anchor="nw", width=290)
        self.params.bind("<Configure>", lambda e: self.sc.configure(scrollregion=self.sc.bbox("all")))
        win.bind("<MouseWheel>", self.wheel)
        main = tk.Frame(outer, bg="white")
        main.pack(fill="both", expand=True)
        top = row(main, padx=16, pady=14)
        self.tabs = []
        for i, name in enumerate(["几何预览", "计算云图", "过程回放"]):
            b = button(top, name, lambda m=i: self.show(m))
            b.pack(side="left", padx=2)
            self.tabs.append(b)
        self.open_btn = button(top, "结果目录 ↗", self.open_dir)
        self.open_btn.pack(side="right")
        self.web = button(top, "三维模型 ↗", self.open_3d)
        self.web.pack(side="right", padx=4)
        self.metrics = []
        cards = row(main, padx=16)
        for i in range(3):
            box = tk.Frame(cards, bg="#f1f6f9")
            box.pack(side="left", fill="x", expand=True, padx=3)
            name = label(box, "", 13, MUTED)
            name.pack(anchor="w", padx=14, pady=(10, 1))
            value = label(box, "", 22, NAVY, True)
            value.pack(anchor="w", padx=14, pady=(0, 10))
            self.metrics.append((name, value))
        self.caption = label(main, "", 14, TEAL, True, anchor="w")
        self.caption.pack(fill="x", padx=22, pady=(14, 3))
        foot = row(main, BG, side="bottom")
        self.status = label(foot, "", 14, INK, anchor="w", justify="left", wraplength=670)
        self.status.pack(side="left", padx=5, pady=(10, 0))
        self.progress = ttk.Progressbar(foot, mode="indeterminate", length=110)
        self.alert = label(main, "", 13, "#994713", anchor="w")
        self.alert.pack(side="bottom", fill="x", padx=20, pady=6)
        tools = row(main, side="bottom", padx=16, pady=6)
        self.play = button(tools, "▶ 播放", self.toggle, TEAL, "white")
        self.play.pack(side="left")
        self.step = label(tools, "", 13, MUTED, width=15)
        self.step.pack(side="right")
        self.slider = tk.Scale(tools, from_=0, to=30, orient="horizontal", showvalue=False,
                               bg="white", troughcolor=LINE, highlightthickness=0, bd=0,
                               sliderlength=17, command=lambda _: self.draw())
        self.slider.pack(side="left", fill="x", expand=True, padx=12)
        self.layers = []
        group = row(main, side="bottom", padx=18, pady=6)
        for i, name in enumerate(LAYERS):
            b = button(group, name, lambda j=i: self.set_layer(j))
            b.pack(side="left", padx=2)
            self.layers.append(b)
        self.canvas = tk.Canvas(main, bg="white", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=14, pady=3)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.form("slope")
        win.protocol("WM_DELETE_WINDOW", self.close)

    def wheel(self, event):
        if str(event.widget).startswith(str(self.sc)):
            self.sc.yview_scroll(-int(event.delta/120), "units")

    def refresh_console(self):
        self.console.configure(text=Path(self.exe).name if self.exe else "未配置控制台")

    def select(self):
        exe = filedialog.askopenfilename(title="选择 FLAC3D 7 Console", filetypes=[("FLAC3D Console", "*console*.exe")])
        if exe:
            self.exe = exe
            self.refresh_console()
            self.base.mkdir(parents=True, exist_ok=True)
            self.settings.write_text(exe, encoding="utf8")

    def raw(self):
        return {k: v.get() for k, v in self.entries.items()}

    def form(self, kind, reset=False, raw=None):
        if self.busy:
            return
        if self.entries:
            self.last[self.kind] = self.raw()
        self.kind = kind
        values = raw or (defaults(kind) if reset else self.last.get(kind, defaults(kind)))
        self.entries = {}
        for child in self.params.winfo_children():
            child.destroy()
        for key, name, unit, *_ in CASES[kind]:
            if key in ("rise", "width", "density"):
                title = "材料参数" if key == "density" else ("几何与回放 · 自坡脚向上" if kind == "slope" else "开挖与初始应力 · 偶数米断面")
                label(self.params, title, 13, TEAL, True).pack(anchor="w", padx=18, pady=(9, 6))
            line = row(self.params, padx=16, pady=4)
            label(line, name, 14, anchor="w", width=12).pack(side="left")
            v = tk.StringVar(value=str(values[key]))
            self.entries[key] = v
            box = tk.Entry(line, textvariable=v, width=8, justify="right", font=(FONT, -15),
                           relief="flat", bg=BG, fg=INK, highlightthickness=1,
                           highlightbackground=LINE, highlightcolor=TEAL)
            box.pack(side="left", ipady=3)
            label(line, unit, 13, MUTED).pack(side="left", padx=6)
            v.trace_add("write", self.changed)
        for i, b in enumerate(self.switch):
            self.mark(b, i == int(kind == "road"))
        self.sc.yview_moveto(0)
        self.changed()

    @staticmethod
    def mark(widget, active):
        widget.configure(bg=TEAL if active else BG, fg="white" if active else INK)

    def changed(self, *_):
        self.data = self.folder = None
        self.status.configure(text="参数预览  ·  点击一键计算启动本机求解器", fg=MUTED)
        self.show(0)

    def set_busy(self, running):
        self.busy = running
        for b in [*self.switch, self.reset, self.go, self.history, self.recent, self.choose]:
            b.configure(state="disabled" if running else "normal")
        for line in self.params.winfo_children():
            for field in line.winfo_children():
                if isinstance(field, tk.Entry):
                    field.configure(state="disabled" if running else "normal")
        if running:
            self.progress.pack(side="right", pady=(12, 0))
            self.progress.start(18)
        else:
            self.progress.stop()
            self.progress.pack_forget()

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
        self.changed()
        self.set_busy(True)
        self.started = time.monotonic()
        self.stage = "启动求解器"

        def work():
            try:
                backend = resolve()
                backend.require("workstation")
                backend.workstation(kind, raw, folder, self.exe,
                                    lambda msg: self.events.put(("stage", msg)))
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
                self.status.configure(text="计算未通过  ·  " + value[:160], fg="#a52c1d")
            return
        self.status.configure(text=f"{self.stage}     {int(time.monotonic()-self.started)} s")
        self.win.after(180, self.poll)

    def latest(self):
        for path in sorted(self.base.glob(self.kind + "-*/summary.json"), reverse=True):
            if (path.parent / "section.npz").is_file():
                self.load(path.parent)
                return
        self.status.configure(text="暂无当前样板的计算结果", fg=MUTED)

    def open_case(self):
        path = filedialog.askdirectory(title="选择含 summary.json 的计算目录", initialdir=self.base)
        if path:
            self.load(Path(path))

    def load(self, path):
        try:
            info = json.loads((path/"inputs.json").read_text(encoding="utf8"))
            stats = json.loads((path/"summary.json").read_text(encoding="utf8"))
            kind, raw = info["kind"], info["params"]
            prepare(kind, raw)
            with np.load(path/"section.npz", allow_pickle=False) as src:
                data = {key: src[key] for key in ("xy", "steps", "values", "final")}
            n = stats["zones"] // 2
            if (data["xy"].shape != (n, 4, 2) or data["final"].shape != (n, 4)
                    or data["values"].shape != (31, n, 4) or data["steps"].shape != (31,)
                    or not all(np.isfinite(v).all() for v in data.values())):
                raise ValueError("剖面记录不完整")
            for v in (data["final"], data["values"]):
                if np.any((v[..., 2] < 0) | (v[..., 2] > 4)) or np.any(v[..., :2] < 0):
                    raise ValueError("Invalid field data")
            if np.any(data["xy"].max(axis=(0, 1)) <= 0):
                raise ValueError("Invalid geometry")
            self.form(kind, raw=raw)
            self.data, self.folder, self.stats = data, path, stats
            self.layer = 1 if kind == "slope" else 3
            self.slider.set(0)
            self.show(1)
            self.status.configure(text="计算结果  ·  " + path.name, fg=TEAL)
        except Exception as exc:
            self.data = self.folder = None
            self.show(0)
            self.status.configure(text="无法读取结果  ·  " + str(exc)[:120], fg="#a52c1d")

    def open_dir(self):
        if self.folder:
            if os.name == "nt":
                os.startfile(self.folder)
            else:
                webbrowser.open(self.folder.as_uri())

    def open_3d(self):
        if self.folder:
            webbrowser.open((self.folder/"fields/model.html").as_uri())

    def close(self):
        if self.busy:
            messagebox.showinfo("正在计算", "请等待当前求解完成后关闭，以保留完整结果。")
            return
        self.stop()
        self.win.destroy()

    def show(self, mode):
        self.stop()
        self.mode = mode if self.data is not None else 0
        road = self.kind == "road"
        for i, tab in enumerate(self.tabs):
            tab.configure(state="normal" if not i or self.data is not None else "disabled")
            self.mark(tab, i == self.mode)
        for i, b in enumerate(self.layers):
            b.configure(state="normal" if self.mode else "disabled")
            self.mark(b, self.mode and i == self.layer)
        self.open_btn.configure(state="normal" if self.folder else "disabled")
        self.web.configure(state="normal" if not road and self.folder else "disabled")
        for b in (self.slider, self.play):
            b.configure(state="normal" if self.mode == 2 else "disabled")
        self.step.configure(text="")
        self.draw()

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
        self.slider.set(self.slider.get()+1)
        self.timer = self.win.after(200, self.tick)

    def cards(self, rows):
        for (a, b), (title, value) in zip(self.metrics, rows):
            a.configure(text=title)
            b.configure(text=value)

    def draw(self):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < 40:
            return
        road = self.kind == "road"
        if self.mode:
            self.draw_field(c, w, h, road)
            return
        c.delete("all")
        self.alert.configure(text="教学样板   ·   均质岩土   ·   小应变   ·   请使用实际勘察参数另行校核")
        self.caption.configure(text="矩形巷道  /  无支护贯通开挖" if road else "四级边坡  /  平台宽度从坡脚向上依次标注")
        try:
            p = prepare(self.kind, self.raw())
        except ValueError as exc:
            self.cards([("等待有效输入", "—")]*3)
            c.create_text(w/2, h/2, text=str(exc), fill="#a52c1d", font=(FONT, -16))
            return
        if road:
            self.cards([("断面宽度", f"{p['width']} m"), ("断面高度", f"{p['height']} m"),
                        ("开挖面积", f"{p['width']*p['height']} m²")])
            u = min((h-50)/40, (w-110)/40)
            x, y = w/2, h/2
            a, b = p["width"]*u/2, p["height"]*u/2
            c.create_rectangle(x-20*u, y-20*u, x+20*u, y+20*u, fill="#d3e9e8", outline=TEAL)
            for i in range(-19, 20):
                c.create_line(x+i*u, y-20*u, x+i*u, y+20*u, fill="#bfd9dc")
                c.create_line(x-20*u, y+i*u, x+20*u, y+i*u, fill="#bfd9dc")
            c.create_rectangle(x-a, y-b, x+a, y+b, fill="white", outline=NAVY, width=2)
            c.create_text(x, y-b-16, text=f"宽 {p['width']} m", font=(FONT,-14,"bold"), fill=NAVY)
            c.create_text(x+a+32, y, text=f"高 {p['height']} m", font=(FONT,-14,"bold"), fill=NAVY)
            c.create_text(x, h-12, text="计算域 40 × 2 × 40 m     /     网格 1 m", fill=MUTED, font=(FONT,-13))
        else:
            self.cards([("总坡高", f"{p.height:g} m"), ("各级坡角", f"{p.angle:g}°"),
                        ("水平投影（含平台）", f"{p.width-2*p.bench:.2f} m")])
            u = min((w-72)/p.width, (h-80)/(1.5*p.height))
            x, y = (w-p.width*u)/2, (h+1.5*p.height*u)/2+4
            pts = [(x+i*u, y-j*u) for i,j in p.profile]
            c.create_polygon([(x,y), *pts, (w-x,y)], fill="#d3e9e8", outline="#9dbec3")
            c.create_line(pts, width=3, fill=NAVY)
            for i, width in enumerate(p.platforms):
                (a,b),(d,_) = pts[2*i+2:2*i+4]
                c.create_line(a,b,d,b,width=4,fill="#db773b")
                c.create_text((a+d)/2,b-14,text=f"{width:g} m",fill="#aa4f20",font=(FONT,-14,"bold"))
            for a,b in (pts[1],pts[-2]):
                c.create_line(a,b,a,y,fill=TEAL,dash=(4,4))
            c.create_text(w/2,y+18,text=f"两侧各延伸 {p.bench:g} m     /     总宽 {p.width:.2f} m     /     厚度 4 m",
                          font=(FONT,-13),fill=MUTED)

    def draw_field(self, c, w, h, road):
        data, stats = self.data, self.stats
        idx = self.slider.get()
        replay = self.mode == 2
        layer = self.layer
        if road:
            self.cards([(name, f"{stats[key]:.3f} mm") for name, key in
                        zip(("最终顶板下沉", "最终底板隆起", "顶底板移近量"), ("roof","floor","closure"))])
            title = "开挖卸荷过程" if replay else "开挖后平衡状态"
            warning = "塑性区按实算状态显示，未屈服时保持弹性颜色"
        else:
            self.cards([(name, f"{stats[key]:.5f}") for name, key in
                        zip(("安全系数 Fs", "稳定端", "失稳端"), ("factor_of_safety","stable","unstable"))])
            title = f"独立回放  /  固定折减 {stats['factor']:g}" if replay else "强度折减  /  失稳端"
            warning = "安全系数仅作教学演示"
            if stats["contact"]:
                sides = {"left":"左侧","right":"右侧","base":"底部"}
                warning = "候选带接触" + "、".join(sides[k] for k in stats["contact"]) + "边界，需扩大计算域复核"
        self.alert.configure(text=warning + ("   ·   计算步不代表物理时间" if replay else ""))
        self.caption.configure(text=f"{title}    /    {LAYERS[layer]}    ·    中剖面    ·    {stats['zones']:,} 单元")
        if replay:
            self.step.configure(text=f"第 {data['steps'][idx]} 步")
        series = (data["values"] if replay else data["final"][None])[:, :, layer]
        values = series[idx if replay else 0]
        limit = float(np.max(np.abs(series)))
        c.delete("all")
        xy = data["xy"]
        xmax,zmax = xy.max(axis=(0,1))
        scale = min((w-50)/xmax,(h-76)/zmax)
        pts = xy * [scale,-scale] + [(w-xmax*scale)/2, (h-52+zmax*scale)/2]
        if layer == 2:
            colors = [FLAGS[int(v)] for v in values]
            for i, name in enumerate(("弹性","曾屈服","剪切","拉伸","剪拉")):
                x = w/2-220+i*94
                c.create_rectangle(x,h-35,x+16,h-19,fill=FLAGS[i],outline="")
                c.create_text(x+22,h-27,text=name,anchor="w",font=(FONT,-14),fill=INK)
        else:
            ramp = RAMPS[layer]
            lo = -limit if layer == 3 else 0
            ids = np.rint((values-lo)/max(limit-lo,1e-24)*128).astype(int)
            colors = [ramp[i] for i in ids]
            for i, color in enumerate(ramp):
                c.create_rectangle(w/2-193+3*i,h-35,w/2-190+3*i,h-24,fill=color,outline="")
            for x, v in [(w/2-201,lo), (w/2+201,limit)]:
                c.create_text(x,h-30,text=f"{v:.4g}",anchor="e" if x<w/2 else "w",fill=INK,font=(FONT,-13))
            c.create_text(w/2,h-11,text=("无量纲" if layer == 1 else "mm") + ("   /   全过程统一色标" if replay else ""),
                          fill=MUTED,font=(FONT,-12))
        for poly, color in zip(pts, colors):
            c.create_polygon(poly.flatten().tolist(), fill=color, outline=color)


def main():
    root = tk.Tk()
    Workbench(root)
    root.mainloop()


if __name__ == "__main__":
    main()
