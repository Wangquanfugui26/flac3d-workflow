"""Native axis-aligned clipping controls for verified result meshes."""

import math
import tkinter as tk
from tkinter import ttk

from .core.section import cut_axis

SIDES = {
    "X": ("保留右侧 +X", "保留左侧 −X"),
    "Y": ("保留后侧 +Y", "保留前侧 −Y"),
    "Z": ("保留上方 +Z", "保留下方 −Z"),
}
ANGLES = {"X": ((-65, 17), (65, 17)), "Y": ((30, 24), (150, 24)), "Z": ((25, -57), (25, 57))}


def plane_coordinate(volume, motion, axis, percent):
    if axis == "Y" and percent == 50:
        return float(motion["levels"][1])
    coords = volume["faces"][:, :, "XYZ".index(axis)]
    lo, hi = coords.min(), coords.max()
    return float(lo + (hi - lo) * (percent / 100))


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

        self.cut_axis = ttk.Combobox(
            bar, state="readonly", width=9, values=tuple(f"{axis} 向剖切" for axis in SIDES)
        )
        self.cut_axis.current(1)
        self.cut_axis.pack(side="left", padx=4)
        self.cut_axis.bind("<<ComboboxSelected>>", self.switch_axis)
        self.cut_side = ttk.Combobox(bar, state="readonly", width=13, values=SIDES["Y"])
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
        ttk.Button(bar, text="正对切面", width=9, command=self.face_cut).pack(side="left", padx=3)
        ttk.Button(bar, text="中面", width=6, command=self.center_cut).pack(side="left", padx=3)
        ttk.Button(bar, text="完整模型", width=10, command=self.toggle_cut).pack(side="left", padx=5)

    def switch_axis(self, event=None):
        side = self.cut_side.current()
        self.cut_side.configure(values=SIDES[self.cut_axis.get()[0]])
        self.cut_side.current(side)
        self.apply_cut(orient=True)

    def face_cut(self):
        self.apply_cut()
        if self.cut_source is None:
            return
        views = {"X": ("左视 −X", "右视 +X"), "Y": ("正视 −Y", "背视 +Y"), "Z": ("仰视 −Z", "俯视 +Z")}
        self.change_view(views[self.volume["cut_axis"]][self.cut_side.current()])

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

    def open_cut(self, percent, high, *, axis="Y", orient=False):
        """Restore a plane using the current result, never cached faces or cell IDs."""
        self.cancel_cut_tick()
        if self.cut_source is None:
            self.cut_source = self.volume
            self.cut_label.set("关闭剖切  F7")
            self.cut_bar.pack(side="top", fill="x", before=self.canvas)
        self.cut_axis.current("XYZ".index(axis))
        self.cut_side.configure(values=SIDES[axis])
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
        axis = self.cut_axis.get()[0]
        dim = "XYZ".index(axis)
        percent = self.cut_slider.get()
        value = plane_coordinate(self.cut_source, self.motion, axis, percent)
        yaw, pitch = map(math.radians, self.angle)
        look = (math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch), math.sin(pitch))
        turn = orient and look[dim] * (-1 if high else 1) < 0.35
        if turn:
            self.angle = ANGLES[axis][0 if high else 1]
            self.view.set("轴测" if self.angle == (30, 24) else "自由旋转")
        if (
            self.volume.get("cut_axis") == axis
            and self.volume.get("cut_at") == value
            and self.volume.get("keep_high") == high
        ):
            if turn:
                self.draw()
            return
        self.pin = self.pin_item = None
        try:
            self.volume = cut_axis(self.motion, axis, value, high)
        except ValueError as exc:
            self.reset_cut()
            self.draw()
            self.status.configure(text=f"无法剖切，已恢复完整模型    ·    {exc}")
            return
        self.cut_position.configure(text=f"{value:.3f} m   {percent}%")
        self.status.configure(
            text="原坐标剖切    ·    单元量取保留侧，位移沿单元边插值    ·    Ctrl+B 保存视角    ·    F7 恢复"
        )
        self.draw()
