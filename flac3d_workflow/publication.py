"""Capture the current view once, then render independently of the Tk event loop."""

import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog

from .figures import FigureSpec, PairChart, export_figure
from .viewport import RAMPS
from .monitor import METRICS


class Publication:
    def capture(self):
        name = self.name.get().strip() or "工程"
        if self.pair:
            name = f"{self.pair_letter()} · {name}"
        return FigureSpec(
            name,
            self.data,
            self.motion,
            self.volume,
            self.stats,
            self.angle,
            self.layer,
            dict(self.display_limits()),
            RAMPS.get(self.ramp, self.custom),
            self.divisions,
            self.magnification,
            self.outline.get(),
            self.vectors.get() and self.motion is not None,
            self.mesh.get(),
            self.histories(True),
            self.metric.get(),
            METRICS[self.metric.get()],
            self.frame,
            self.kind,
            grid=self.grid.get(),
            mesh_color=self.mesh_color,
            pair_chart=PairChart.capture(self.pair, self.point.current(), METRICS[self.metric.get()]),
        )

    def export_dialog(self):
        if not self.mode or self.busy:
            return
        self.stop()
        spec = self.capture()
        box = tk.Toplevel(self.win)
        box.title("科研出图")
        box.transient(self.win)
        box.resizable(False, False)
        box.grab_set()
        body = ttk.Frame(box, padding=14)
        body.pack()

        def combo(i, title, options):
            ttk.Label(body, text=title).grid(row=i, column=0, sticky="w", pady=5)
            b = ttk.Combobox(body, state="readonly", values=options, width=25)
            b.current(0)
            b.grid(row=i, column=1, columnspan=2, sticky="ew", padx=(16, 0))
            return b

        formats = ["PNG", "TIFF", "SVG", "PDF"]
        types = ["当前云图"]
        chart_option = "A、B 测点曲线" if self.pair else "测点曲线"
        if spec.pair_chart or (not self.pair and spec.points):
            types.append(chart_option)
        if self.mode == 2:
            types.append("完整回放")
        source = combo(0, "内容", types)
        fmt = combo(1, "格式", formats)
        dpi = combo(2, "分辨率 (DPI)", ["300", "600"])
        font = combo(3, "中文字体", ["微软雅黑", "宋体"])
        side = combo(4, "色阶位置", ["右侧", "底部"])
        fps = combo(5, "帧率 (帧/秒)", ["5", "10", "15"])
        transparent = tk.BooleanVar(value=False)
        alpha = ttk.Checkbutton(body, text="透明背景", variable=transparent)
        alpha.grid(row=6, column=0, sticky="w", pady=5)
        state = ttk.Label(body, wraplength=320, foreground="#255473")
        state.grid(row=7, column=0, columnspan=3, sticky="w", pady=8)

        def configure(*_):
            movie = source.get() == "完整回放"
            chart = source.get() == chart_option
            fmt.configure(values=["MP4", "GIF", "ZIP"] if movie else formats)
            fmt.current(0)
            alpha.configure(state="disabled" if movie else "normal")
            fps.configure(state="readonly" if movie else "disabled")
            side.configure(state="disabled" if chart or spec.layer == 2 else "readonly")
            state.configure(
                text="31 帧，计算步 0–1200。ZIP 内为连续 PNG。"
                if movie
                else f"导出 M{spec.pair_chart.number} 的双工况{spec.metric}回放曲线，缺测工况只做标注。"
                if chart and spec.pair_chart
                else f"导出全部有效测点的{spec.metric}曲线。"
                if chart
                else "自动适配全图，保留视角、色阶与变形倍数。"
            )
            options()

        def options(*_):
            dpi.configure(state="readonly" if fmt.get() in ("PNG", "TIFF") else "disabled")

        source.bind("<<ComboboxSelected>>", configure)
        fmt.bind("<<ComboboxSelected>>", options)
        configure()
        events = queue.Queue()

        def poll():
            while not events.empty():
                kind, value = events.get()
                if kind == "progress":
                    state.configure(text=value)
                else:
                    self.exporting = False
                    box.protocol("WM_DELETE_WINDOW", box.destroy)
                    if kind == "done":
                        self.status.configure(text="已导出  " + str(value))
                        self.note("已导出 " + str(value))
                        box.destroy()
                    else:
                        state.configure(text=value[:190], foreground="#ac441d")
                        run.configure(state="normal")
                        close.configure(state="normal")
                    return
            box.after(120, poll)

        def save():
            ext = "." + fmt.get().lower()
            filename = filedialog.asksaveasfilename(
                parent=box,
                title="导出",
                defaultextension=ext,
                filetypes=[(fmt.get(), "*" + ext)],
                initialfile=f"AB-M{spec.pair_chart.number}-测点曲线{ext}"
                if spec.pair_chart and source.get() == chart_option
                else spec.name + "-" + source.get() + ext,
            )
            if not filename:
                return
            if not filename.lower().endswith(ext):
                state.configure(text="文件名需以 " + ext + " 结尾")
                return
            spec.font = "SimSun" if font.current() else "Microsoft YaHei"
            spec.transparent = transparent.get()
            spec.side = side.get()
            params = (spec, filename, int(dpi.get()), source.get() == chart_option, int(fps.get()))
            for b in (run, close):
                b.configure(state="disabled")
            self.exporting = True
            box.protocol("WM_DELETE_WINDOW", lambda: None)
            state.configure(text="正在绘图…", foreground="#255473")

            def render():
                try:
                    export_figure(*params, progress=lambda s: events.put(("progress", s)))
                    events.put(("done", filename))
                except Exception as exc:
                    events.put(("error", str(exc)))

            threading.Thread(target=render, daemon=True).start()
            poll()

        run = ttk.Button(body, text="导出…", command=save)
        run.grid(row=8, column=1, sticky="e")
        close = ttk.Button(body, text="关闭", command=box.destroy)
        close.grid(row=8, column=2, sticky="e")
