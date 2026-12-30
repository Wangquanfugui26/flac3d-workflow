"""Native thickness clipping controls for verified result meshes."""

import math
import tkinter as tk
from tkinter import ttk

from .core.section import cut_y


class CutView:
    def setup_cut(self, parent):
        self.cut_source = None
        self.cut_pending = None
        self.cut_bar = bar = tk.Frame(parent, bg="#dfe7ed")

        def label(text, width):
            b = tk.Label(
                bar,
                text=text,
                width=width,
                bg=bar["bg"],
                fg="#19394d",
                font=("Microsoft YaHei UI", -13),
            )
            b.pack(side="left", padx=3)
            return b

        label("Y 向剖切", 8)
        self.cut_side = ttk.Combobox(
            bar, state="readonly", width=14, values=("保留后侧 +Y", "保留前侧 −Y")
        )
        self.cut_side.current(0)
        self.cut_side.pack(side="left", padx=4, pady=4)
        self.cut_side.bind("<<ComboboxSelected>>", lambda e: self.apply_cut(orient=True))
        self.cut_position = label("", 17)
        self.cut_slider = tk.Scale(
            bar,
            from_=1,
            to=99,
            resolution=1,
            orient="horizontal",
            showvalue=False,
            highlightthickness=0,
            bg=bar["bg"],
            bd=0,
            command=self.queue_cut,
        )
        self.cut_slider.set(50)
        self.cut_slider.pack(side="left", fill="x", expand=True, padx=5)
        ttk.Button(bar, text="中面", width=6, command=self.center_cut).pack(side="left", padx=3)
        ttk.Button(bar, text="完整模型", width=10, command=self.toggle_cut).pack(side="left", padx=5)

    def center_cut(self):
        self.cut_slider.set(50)
        self.apply_cut()

    def queue_cut(self, *_):
        if self.cut_source is not None and self.cut_pending is None:
            self.cut_pending = self.win.after(24, self.apply_cut)

    def cancel_cut_tick(self):
        if self.cut_pending is not None:
            self.win.after_cancel(self.cut_pending)
            self.cut_pending = None

    def reset_cut(self):
        self.cancel_cut_tick()
        if self.cut_source is None:
            return
        self.volume = self.cut_source
        self.cut_source = None
        self.pin = self.pin_item = None
        self.cut_bar.pack_forget()
        self.cut_label.set("三维剖切  F7")

    def toggle_cut(self):
        if self.busy:
            return
        if self.cut_source is not None:
            self.reset_cut()
            self.draw()
            self.status.configure(text="已恢复完整模型")
            return
        if self.data is None:
            self.status.configure(text="请先计算或打开计算结果")
            return
        if self.motion is None or "bricks" not in self.motion:
            self.status.configure(text="旧结果缺少体单元记录。重新计算后可使用三维剖切。")
            return
        if self.picking:
            self.toggle_points()
        if not self.mode:
            self.show(1)
        if self.angle is None:
            self.change_view("轴测")
        self.open_cut(50, True, orient=True)
        self.status.configure(
            text="原坐标剖切    ·    单元量取保留侧，位移沿厚度插值    ·    Ctrl+B 保存视角    ·    F7 恢复"
        )

    def open_cut(self, percent, high, *, orient=False):
        """Restore a plane using the current result, never cached faces or cell IDs."""
        self.cancel_cut_tick()
        if self.cut_source is None:
            self.cut_source = self.volume
            self.cut_label.set("关闭剖切  F7")
            self.cut_bar.pack(side="top", fill="x", before=self.canvas)
        self.cut_side.current(0 if high else 1)
        self.cut_slider.set(percent)
        self.apply_cut(orient=orient)

    def apply_cut(self, orient=False):
        self.cancel_cut_tick()
        if self.cut_source is None:
            return
        if not self.mode or self.angle is None:
            self.reset_cut()
            return
        high = self.cut_side.current() == 0
        lo, mid, hi = self.motion["levels"]
        percent = self.cut_slider.get()
        y = mid if percent == 50 else lo + (hi - lo) * (percent / 100)
        yaw, pitch = map(math.radians, self.angle)
        turn = orient and math.cos(yaw) * math.cos(pitch) * (1 if high else -1) < 0.05
        if turn:
            self.angle = (30 if high else 150, 24)
            self.view.set("轴测" if high else "自由旋转")
        if self.volume.get("cut_y") == y and self.volume.get("keep_high") == high:
            if turn:
                self.draw()
            return
        self.pin = self.pin_item = None
        self.volume = cut_y(self.motion, y, high)
        self.cut_position.configure(text=f"{y:.3f} m   {percent}%")
        self.draw()
