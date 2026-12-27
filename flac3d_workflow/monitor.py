"""Sample archived mid-section cells without interpolating across a cavity."""

import csv
import tkinter as tk
from tkinter import filedialog, ttk

import numpy as np

from .core.grid import preview

METRICS = {"总位移 (mm)": 0, "竖向位移 (mm)": 3, "剪应变增量": 1}


def locate(quads, x, z):
    delta = np.roll(quads, -1, axis=1) - quads
    offset = np.array([x, z]) - quads
    cross = delta[:, :, 0] * offset[:, :, 1] - delta[:, :, 1] * offset[:, :, 0]
    found = np.flatnonzero((cross.min(axis=1) >= -1e-8) | (cross.max(axis=1) <= 1e-8))
    if len(found):
        return int(found[0])


class Monitor:
    def setup_plot(self, right, bottom):
        self.split = right
        self.bottom = bottom
        self.probes = []
        self.picking = False
        self.chart = ttk.Frame(bottom)
        line = ttk.Frame(self.chart)
        line.pack(fill="x")
        self.point = ttk.Combobox(line, width=26, state="readonly")
        self.point.pack(side="left", padx=6)
        self.metric = ttk.Combobox(line, width=15, state="readonly", values=list(METRICS))
        self.metric.current(0)
        self.metric.pack(side="left")
        for obj in (self.point, self.metric):
            obj.bind("<<ComboboxSelected>>", lambda _: self.draw())
        for title, action in [
            ("关闭", self.toggle_points),
            ("导出 CSV", self.export_history),
            ("移除", self.remove_point),
        ]:
            ttk.Button(line, text=title, width=9, command=action).pack(side="right", padx=2)
        self.plot = tk.Canvas(self.chart, bg="white", highlightthickness=0, height=128)
        self.plot.pack(fill="both", expand=True)
        self.plot.bind("<Configure>", lambda e: self.graph())
        self.plot.bind("<Motion>", self.cursor_value)

    def toggle_points(self):
        self.picking = not self.picking
        self.mark(self.probe_btn, self.picking)
        if self.picking:
            self.stop()
            self.change_view("中剖面")
            self.log.pack_forget()
            self.chart.pack(fill="both", expand=True)
            self.sync_points()
            self.status.configure(
                text="在中剖面单击布点   |   位移取单元面四节点平均，剪应变增量取相邻单元"
            )
        else:
            self.chart.pack_forget()
            self.log.pack(fill="both", expand=True)
            self.status.configure(text="就绪")
        h = self.split.winfo_height()
        self.split.sash_place(0, 0, h - (224 if self.picking else 121))
        self.draw()

    def sync_points(self):
        self.point.configure(
            values=[f"M{i + 1}   X {x:.3f}  Z {z:.3f}" for i, (x, z) in enumerate(self.probes)]
        )
        if self.probes:
            self.point.current(len(self.probes) - 1)
        else:
            self.point.set("单击剖面布点")
        self.graph()

    def remove_point(self):
        if self.point.current() >= 0:
            self.probes.pop(self.point.current())
            self.sync_points()
            self.draw()

    def press(self, e):
        self.drag = e.x, e.y
        if self.busy or not self.picking or self.angle is not None or not self.param:
            return
        x, z = (e.x - self.ox) / self.scale, (self.oy - e.y) / self.scale
        quads = self.data["xy"] if self.data else preview(self.param)
        idx = locate(quads, x, z)
        if idx is None:
            self.status.configure(text="该位置没有实体单元，请点击岩土区域")
            return
        center = quads[idx].mean(axis=0).tolist()
        if center not in self.probes:
            self.probes.append(center)
            self.sync_points()
        else:
            self.point.current(self.probes.index(center))
        self.draw()

    def markers(self):
        c = self.canvas
        for i, (x, z) in enumerate(self.probes):
            a, b = x * self.scale + self.ox, self.oy - z * self.scale
            fill = "#ffbc33" if i == self.point.current() else "white"
            c.create_oval(a - 5, b - 5, a + 5, b + 5, fill=fill, outline="#1d2934", width=2)
            c.create_rectangle(a + 6, b - 18, a + 38, b, fill="#192b39", outline="")
            c.create_text(a + 22, b - 9, text=f"M{i + 1}", fill=fill)

    def series(self):
        i = self.point.current()
        if self.data and 0 <= i < len(self.probes):
            idx = locate(self.data["xy"], *self.probes[i])
            if idx is not None:
                return self.data["values"][:, idx]

    def export_history(self):
        values = self.series()
        if values is None:
            self.status.configure(text="请先完成计算并选择有效测点")
            return
        name = filedialog.asksaveasfilename(
            defaultextension=".csv", initialfile=f"M{self.point.current() + 1}.csv"
        )
        if name:
            try:
                with open(name, "w", newline="", encoding="utf-8-sig") as out:
                    writer = csv.writer(out)
                    writer.writerow(["step", "x_m", "z_m", "disp_mm", "disp_z_mm", "shear_increment"])
                    for t, v in zip(self.data["steps"], values):
                        writer.writerow([t, *self.probes[self.point.current()], v[0], v[3], v[1]])
            except OSError as exc:
                self.status.configure(text=str(exc))

    def graph(self):
        if not self.picking:
            return
        c = self.plot
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        values = self.series()
        self.trace = None
        if values is None:
            c.create_text(
                w / 2,
                h / 2,
                text="计算后单击中剖面，可回看测点曲线"
                if not self.probes
                else "该位置暂无数据，请检查测点位置或完成计算",
                fill="#546881",
            )
            return
        if h < 60:
            return
        v = values[:, METRICS[self.metric.get()]]
        lo, hi = v.min(), v.max()
        if hi == lo:
            lo, hi = lo - 1, hi + 1
        left, right = 96, w - 116
        steps = self.data["steps"]
        x = left + steps / steps[-1] * (right - left)
        y = 12 + (hi - v) / (hi - lo) * (h - 38)
        self.trace = x, y, v
        for t in np.linspace(0, 1, 3):
            a = 12 + t * (h - 38)
            c.create_text(left - 7, a, anchor="e", text=f"{hi - (hi - lo) * t:.5g}")
            c.create_line(left, a, right, a, fill="#dbe3ea")
        for j in range(0, len(v), 5):
            c.create_text(x[j], h - 13, text=str(steps[j]))
        c.create_text(right + 25, h - 13, text="计算步", anchor="w")
        c.create_line(np.stack((x, y), axis=-1).ravel().tolist(), fill="#006ba0", width=2)
        c.create_text(
            right + 8, 14, anchor="w", text="开挖回放" if self.kind == "road" else "固定折减回放"
        )
        self.cursor_value()

    def cursor_value(self, event=None):
        if not getattr(self, "trace", None):
            return
        x, y, v = self.trace
        j = int(np.argmin(abs(x - event.x))) if event else self.slider.get() if self.mode == 2 else -1
        c = self.plot
        c.delete("cursor")
        c.create_line(x[j], 9, x[j], c.winfo_height() - 26, dash=(3, 3), fill="#ce620b", tags="cursor")
        c.create_oval(
            x[j] - 4, y[j] - 4, x[j] + 4, y[j] + 4, fill="#d87012", outline="white", tags="cursor"
        )
        c.create_text(
            x[-1] + 8,
            46,
            anchor="w",
            text=f"步 {self.data['steps'][j]}\n{v[j]:.6g}",
            fill="#ad4900",
            tags="cursor",
        )
