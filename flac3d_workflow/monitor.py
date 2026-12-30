"""Sample archived mid-section cells without interpolating across a cavity."""

import csv
import tkinter as tk
from tkinter import filedialog, ttk

import numpy as np

from .core.grid import preview
from .core.probes import locate, sample, paired_samples, write_pair_csv

METRICS = {
    "总位移 (mm)": 0,
    "竖向位移 (mm)": 3,
    "剪应变增量": 1,
    "竖向应力 (MPa)": 4,
    "水平位移 (mm)": 5,
}
COLORS = ("#016c9d", "#d67424", "#01937a", "#8250a2", "#a82b58", "#447635")


PAIR_COLORS = ("#006ca6", "#b64f09")


class Monitor:
    @staticmethod
    def metric_names(motion):
        return list(METRICS) if motion else list(METRICS)[:3]

    def setup_plot(self, right, bottom):
        self.split = right
        self.bottom = bottom
        self.probes = []
        self.picking = False
        self.chart = ttk.Frame(bottom)
        line = ttk.Frame(self.chart)
        line.pack(fill="x")
        self.point = ttk.Combobox(line, width=23, state="readonly")
        self.point.pack(side="left", padx=6)
        self.metric = ttk.Combobox(line, width=14, state="readonly", values=list(METRICS))
        self.metric.current(0)
        self.metric.pack(side="left")
        self.compare = tk.BooleanVar(value=False)
        self.multiple = ttk.Checkbutton(line, text="多点对比", variable=self.compare, command=self.draw)
        self.multiple.pack(side="left", padx=6)
        self.pair_hint = ttk.Label(line, text="同坐标", foreground="#175776")
        for obj in (self.point, self.metric):
            obj.bind("<<ComboboxSelected>>", lambda _: self.draw())
        for title, action in [
            ("关闭", self.toggle_points),
            ("导出 CSV", self.export_history),
            ("移除", self.remove_point),
        ]:
            ttk.Button(line, text=title, width=7, command=action).pack(side="right", padx=2)
        self.plot = tk.Canvas(self.chart, bg="white", highlightthickness=0, height=128)
        self.plot.pack(fill="both", expand=True)
        self.plot.bind("<Configure>", lambda e: self.graph())
        self.plot.bind("<Motion>", self.cursor_value)
        self.plot.bind("<Button-1>", self.seek)
        self.plot.bind("<Leave>", lambda _: self.cursor_value())

    def toggle_points(self):
        self.draw_line = self.line_drag = None
        self.picking = not self.picking
        self.mark(self.probe_btn, self.picking)
        if self.picking:
            self.reset_visibility()
            self.stop()
            self.change_view("中剖面")
            self.log.pack_forget()
            self.chart.pack(fill="both", expand=True)
            self.sync_points(keep=True)
            self.status.configure(
                text="在中剖面单击布点   |   在 A、B 各自的原始网格查找同一坐标，结束对比时清除临时测点"
                if self.pair
                else "在中剖面单击布点   |   位移取单元面四节点平均，剪应变增量取相邻单元"
            )
        else:
            self.chart.pack_forget()
            self.log.pack(fill="both", expand=True)
            self.status.configure(text="就绪")
        h = self.split.winfo_height()
        self.split.sash_place(0, 0, h - (224 if self.picking else 121))
        self.draw()

    @property
    def view_points(self):
        return self.pair.probes if self.pair else self.probes

    def sync_points(self, *, keep=False):
        previous = self.point.current() if keep else -1
        if self.pair:
            self.multiple.pack_forget()
            self.pair_hint.pack(side="left", padx=6)
        else:
            self.pair_hint.pack_forget()
            self.multiple.pack(side="left", padx=6)
        self.point.configure(
            values=[f"M{i + 1}   X {x:.3f}  Z {z:.3f} m" for i, (x, z) in enumerate(self.view_points)]
        )
        if self.view_points:
            self.point.current(
                previous if 0 <= previous < len(self.view_points) else len(self.view_points) - 1
            )
        else:
            self.point.set("单击剖面布点")
        self.graph()

    def remove_point(self):
        if self.point.current() >= 0:
            self.view_points.pop(self.point.current())
            self.sync_points()
            self.draw()

    def press(self, e):
        self.drag = e.x, e.y
        self.dragging = False
        self.geology_press(e)
        if self.busy or not self.picking or self.angle is not None or not self.param:
            return
        x, z = (e.x - self.ox) / self.scale, (self.oy - e.y) / self.scale
        quads = self.data["xy"] if self.data else preview(self.param, self.plan)
        idx = locate(self.display_xy if self.mode else quads, x, z)
        if idx is None:
            self.status.configure(text="该位置没有实体单元，请点击岩土区域")
            return
        self.add_point(quads[idx].mean(axis=0).tolist())

    def add_point(self, center):
        if center not in self.view_points:
            self.view_points.append(center)
            self.sync_points()
        else:
            self.point.current(self.view_points.index(center))
        self.draw()

    def markers(self):
        c = self.canvas
        for i, (x, z) in enumerate(self.view_points):
            if self.mode:
                index = locate(self.data["xy"], x, z)
                if index is None:
                    if self.pair and i == self.point.current() and not self.magnification:
                        a, b = x * self.scale + self.ox, self.oy - z * self.scale
                        for slope in (-1, 1):
                            c.create_line(
                                a - 5, b - 5 * slope, a + 5, b + 5 * slope, fill="#f36d54", width=2
                            )
                        c.create_rectangle(a + 7, b - 19, a + 87, b, fill="#7e332c", outline="")
                        c.create_text(a + 47, b - 10, text=f"M{i + 1} 无单元", fill="white")
                    continue
                x, z = self.display_xy[index].mean(axis=0)
            a, b = x * self.scale + self.ox, self.oy - z * self.scale
            fill = (
                COLORS[i % len(COLORS)]
                if self.compare.get() and not self.pair
                else "#ffbc33"
                if i == self.point.current()
                else "white"
            )
            c.create_oval(a - 5, b - 5, a + 5, b + 5, fill=fill, outline="#1d2934", width=2)
            c.create_rectangle(a + 6, b - 18, a + 38, b, fill="#192b39", outline="")
            c.create_text(
                a + 22,
                b - 9,
                text=f"M{i + 1}",
                fill="white" if self.compare.get() and not self.pair else fill,
            )

    def series(self):
        i = self.point.current()
        if self.data and 0 <= i < len(self.view_points):
            idx = locate(self.data["xy"], *self.view_points[i])
            if idx is not None:
                return self.data["values"][:, idx]

    def histories(self, all_points=None):
        if not self.data:
            return []
        multiple = (self.compare.get() and not self.pair) if all_points is None else all_points
        result = []
        for i, point in enumerate(self.view_points):
            if not multiple and i != self.point.current():
                continue
            record = sample(self.data, self.motion, point)
            if record is not None:
                result.append((i, *record))
        return result

    def export_history(self):
        if self.pair:
            i = self.point.current()
            if i < 0 or not any(paired_samples(self.pair, i)):
                self.status.configure(text="请在任一工况的实体区域选择测点")
                return
            name = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=f"AB-M{i + 1}.csv")
            if name:
                try:
                    with open(name, "w", newline="", encoding="utf-8-sig") as out:
                        write_pair_csv(out, self.pair, i)
                    self.status.configure(text=f"已导出 M{i + 1} 的 A / B 回放记录，缺测处留空")
                except OSError as exc:
                    self.status.configure(text=str(exc))
            return
        records = self.histories()
        if not records:
            self.status.configure(text="请先完成计算并选择有效测点")
            return
        name = filedialog.asksaveasfilename(
            defaultextension=".csv",
            initialfile="监测对比.csv" if self.compare.get() else f"M{self.point.current() + 1}.csv",
        )
        if name:
            try:
                with open(name, "w", newline="", encoding="utf-8-sig") as out:
                    writer = csv.writer(out)
                    cols = ["step", "x_m", "z_m", "disp_mm", "disp_z_mm", "shear_increment"]
                    if self.motion:
                        cols += ["stress_zz_MPa", "disp_x_mm", "zone_id"]
                    writer.writerow(cols + ["point"])
                    for i, idx, values in records:
                        for t, v in zip(self.data["steps"], values):
                            row = [t, *self.data["xy"][idx].mean(axis=0), v[0], v[3], v[1]]
                            if self.motion:
                                row += [v[4], v[5], self.data["ids"][idx]]
                            writer.writerow(row + [f"M{i + 1}"])
                self.status.configure(text=f"已导出 {len(records)} 个测点，每点 31 帧")
            except OSError as exc:
                self.status.configure(text=str(exc))

    def graph(self):
        if not self.picking:
            return
        c = self.plot
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        self.trace = self.samples = None
        self.trace_values = {}
        paired = self.pair is not None
        k = METRICS[self.metric.get()]
        selected = self.point.current()
        if paired and self.data is not None and selected >= 0:
            self.samples = paired_samples(self.pair, selected)
            series = {i: r[1][:, k] for i, r in enumerate(self.samples) if r is not None}
            selected = self.active_case
        else:
            series = {i: v[:, k] for i, _, v in self.histories()}
        if not series:
            message = (
                "在中剖面单击布点，查看 A、B 同坐标曲线。结束对比后清除临时测点。"
                if paired
                else "单击中剖面添加测点，计算完成后可回看曲线"
            )
            if self.view_points:
                message = (
                    "A、B 在该坐标均无对应单元"
                    if paired
                    else "该位置暂无数据，请检查测点位置或完成计算"
                )
            c.create_text(w / 2, h / 2, text=message, fill="#546881")
            return
        if h < (92 if paired else 60) or w < (420 if paired else 320):
            c.create_text(w / 2, h / 2, text="请拖动分隔条扩大曲线窗口", fill="#546881")
            return
        lo = min(v.min() for v in series.values())
        hi = max(v.max() for v in series.values())
        if hi == lo:
            lo, hi = lo - 1, hi + 1
        self.trace_range = lo, hi
        left, right = 86, w - (213 if paired else 130)
        steps = self.data["steps"]
        x = left + steps / steps[-1] * (right - left)
        for t in np.linspace(0, 1, 3):
            a = 12 + t * (h - 38)
            c.create_text(left - 7, a, anchor="e", text=f"{hi - (hi - lo) * t:.5g}")
            c.create_line(left, a, right, a, fill="#dbe3ea")
        for j in range(0, len(x), 5):
            c.create_text(x[j], h - 13, text=str(steps[j]))
        c.create_text(right + 25, h - 13, text="计算步", anchor="w")
        self.trace_values = series
        order = sorted(series) if paired else sorted(series, key=lambda i: i == selected)
        for i in order:
            v = series[i]
            y = 12 + (hi - v) / (hi - lo) * (h - 38)
            color = PAIR_COLORS[i] if paired else COLORS[i % len(COLORS)]
            c.create_line(
                np.stack((x, y), axis=-1).ravel().tolist(),
                fill=color,
                width=2 if paired or i == selected else 1.5,
                dash=(7, 4) if paired and i == 1 else (),
            )
            if i == selected or self.trace is None:
                self.trace = x, y, v, i
        if not paired:
            c.create_text(
                right + 15, 12, anchor="w", text="开挖回放" if self.kind == "road" else "固定折减回放"
            )
        self.cursor_value()

    def seek(self, event):
        if not self.trace or self.busy:
            return
        j = int(np.argmin(abs(self.trace[0] - event.x)))
        self.stop()
        if self.mode != 2:
            self.show(2)
        self.slider.set(j)
        self.draw()

    def cursor_value(self, event=None):
        if not getattr(self, "trace", None):
            return
        x, y, v, i = self.trace
        j = int(np.argmin(abs(x - event.x))) if event else self.slider.get() if self.mode == 2 else -1
        c = self.plot
        c.delete("cursor")
        c.create_line(x[j], 9, x[j], c.winfo_height() - 26, dash=(3, 3), fill="#ce620b", tags="cursor")
        if self.pair:
            self.pair_readout(j)
            return
        c.create_oval(
            x[j] - 4, y[j] - 4, x[j] + 4, y[j] + 4, fill="#d87012", outline="white", tags="cursor"
        )
        c.create_text(x[-1] + 15, 30, anchor="w", text=f"步 {self.data['steps'][j]}", tags="cursor")
        available = max(1, (c.winfo_height() - 58) // 16)
        order = [i] + [n for n in self.trace_values if n != i]
        for line, number in enumerate(order[:available]):
            val = self.trace_values[number][j]
            c.create_text(
                x[-1] + 15,
                48 + 16 * line,
                anchor="w",
                text=f"M{number + 1}   {val:.5g}",
                fill=COLORS[number % len(COLORS)],
                tags="cursor",
            )

    def pair_readout(self, j):
        c = self.plot
        x = self.trace[0]
        left = x[-1] + 12
        pitch = max(14, min(23, (c.winfo_height() - 18) // 4))
        common = dict(anchor="w", font=("Microsoft YaHei UI", -13), tags="cursor")
        a, b = self.pair.cases
        title = "开挖回放" if a.road else "固定折减回放"
        c.create_text(left, 12, text=f"{title}   第 {self.data['steps'][j]} 步", **common)
        for i, (case, rec) in enumerate(zip(self.pair.cases, self.samples)):
            y = 12 + (i + 1) * pitch
            color = PAIR_COLORS[i]
            c.create_line(
                left, y, left + 21, y, fill=color, width=2, dash=(6, 3) if i else (), tags="cursor"
            )
            label = "AB"[i]
            if rec is None:
                text = f"{label}   无对应单元"
            else:
                v = self.trace_values[i]
                value = v[j]
                zone = case.data["ids"][rec[0]]
                text = f"{label}   {value:.5g}    #{zone}"
                lo, hi = self.trace_range
                pos = 12 + (hi - value) / (hi - lo) * (c.winfo_height() - 38)
                c.create_oval(
                    x[j] - 4, pos - 4, x[j] + 4, pos + 4, fill=color, outline="white", tags="cursor"
                )
            c.create_text(left + 26, y, text=text, fill=color, **common)
        if not a.road and a.stats["factor"] != b.stats["factor"]:
            note = f"折减不同   A {a.stats['factor']:g} / B {b.stats['factor']:g}"
        elif len(self.trace_values) == 2:
            diff = self.trace_values[1][j] - self.trace_values[0][j]
            note = f"B − A    {diff:+.5g}"
        else:
            note = "仅显示有数据的工况"
        c.create_text(left, 12 + 3 * pitch, text=note, fill="#354962", **common)
