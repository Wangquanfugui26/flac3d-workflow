"""Named local orthographic cameras, independent of solver and result field."""

import json
import math
import tkinter as tk
from tkinter import simpledialog, messagebox, ttk

from .study import save_json
from .viewport import VIEWS


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def _pair(value, extent):
    return (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(_number(v, -limit, limit) for v, limit in zip(value, extent))
    )


def valid_name(name):
    return isinstance(name, str) and bool(name.strip()) and len(name) <= 48 and name.isprintable()


def bounds(volume):
    points = volume["faces"].reshape(-1, 3)
    return [points.min(axis=0).tolist(), points.max(axis=0).tolist()]


def valid_cut(cut):
    if not isinstance(cut, dict) or set(cut) != {"axis", "percent", "keep_high", "bounds"}:
        return False
    box = cut["bounds"]
    return (
        cut["axis"] in ("X", "Y", "Z")
        and type(cut["percent"]) is int
        and 1 <= cut["percent"] <= 99
        and type(cut["keep_high"]) is bool
        and isinstance(box, list)
        and len(box) == 2
        and all(
            isinstance(row, list) and len(row) == 3 and all(_number(v, -1e9, 1e9) for v in row)
            for row in box
        )
        and all(a < b for a, b in zip(*box))
    )


def cut_description(cut):
    axis = cut["axis"]
    lo, hi = (corner["XYZ".index(axis)] for corner in cut["bounds"])
    position = lo + (hi - lo) * (cut["percent"] / 100)
    side = ("+" if cut["keep_high"] else "−") + axis
    return f"{axis} = {position:.3f} m   {cut['percent']}%   保留 {side}"


def same_bounds(box, other):
    return all(
        math.isclose(a, b, abs_tol=1e-7, rel_tol=0) for p, q in zip(box, other) for a, b in zip(p, q)
    )


class SaveCutDialog(simpledialog.Dialog):
    def __init__(self, parent, cut):
        self.description = cut_description(cut)
        super().__init__(parent, "保存当前视角")

    def body(self, master):
        panel = ttk.Frame(master, padding=(10, 8, 10, 0))
        panel.pack(fill="x")
        ttk.Label(panel, text="视角名称（最多 48 个字符）").pack(anchor="w")
        self.name = ttk.Entry(panel, width=45)
        self.name.pack(fill="x", pady=(4, 10))
        self.include = tk.BooleanVar(master, value=True)
        ttk.Checkbutton(
            panel, text="同时保存剖切位置和保留侧", variable=self.include, command=self.describe
        ).pack(anchor="w")
        self.position = ttk.Label(panel, foreground="#245578")
        self.position.pack(anchor="w", padx=20, pady=(1, 5))
        self.hint = ttk.Label(panel)
        self.hint.pack(anchor="w")
        self.describe()
        return self.name

    def describe(self):
        if self.include.get():
            self.position.configure(text=self.description)
            self.hint.configure(text="含剖切的视角仅适用于局部坐标范围相同的计算结果。")
        else:
            self.position.configure(text="仅保存朝向、缩放和平移")
            self.hint.configure(text="调回此视角时，将关闭剖切并显示完整模型。")

    def buttonbox(self):
        bar = ttk.Frame(self, padding=(12, 5, 12, 12))
        bar.pack(fill="x")
        ttk.Button(bar, text="取消", command=self.cancel).pack(side="right")
        ttk.Button(bar, text="保存", command=self.ok).pack(side="right", padx=6)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)

    def validate(self):
        name = self.name.get().strip()
        if not valid_name(name):
            messagebox.showerror("视角名称", "请输入 1 至 48 个可显示的字符。", parent=self)
            return False
        return True

    def apply(self):
        self.result = self.name.get().strip(), self.include.get()


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("视角库格式错误")
    for name, v in data.items():
        if (
            not valid_name(name)
            or not isinstance(v, dict)
            or "angle" not in v
            or (v["angle"] is not None and not _pair(v["angle"], (360, 90)))
            or not _number(v.get("zoom"), 0.25, 30)
            or not _pair(v.get("offset"), (1e7, 1e7))
            or ("cut" in v and (v["angle"] is None or not valid_cut(v["cut"])))
        ):
            raise ValueError("请检查视角名称、角度、缩放范围或剖切记录")
    return data


def read_views(path):
    if not path.exists():
        return {}
    return validate(json.loads(path.read_text(encoding="utf-8")))


def zoom_at(pan, old, new, center, point):
    """Keep projection of the model point under the cursor stationary."""
    return [
        p if v is None else p + (v - c - p) * (1 - new / old) for p, c, v in zip(pan, center, point)
    ]


class Bookmarks:
    def bookmark_menu(self, view):
        self.views_path = self.base / "views.json"
        view.add_separator()
        view.add_command(label="保存当前视角…", accelerator="Ctrl+B", command=self.save_camera)
        self.saved_menu = tk.Menu(view, tearoff=False, postcommand=self.list_views)
        self.remove_menu = tk.Menu(self.saved_menu, tearoff=False)
        view.add_cascade(label="已保存的视角", menu=self.saved_menu)

    def camera_state(self, include_cut=True):
        cut = None
        if self.cut_source is not None and include_cut:
            # A slider event may still be waiting for its coalesced redraw.
            self.apply_cut()
            if self.cut_source is None:
                return None
            cut = dict(
                axis=self.volume["cut_axis"],
                percent=self.cut_slider.get(),
                keep_high=self.volume["keep_high"],
                bounds=bounds(self.cut_source),
            )
        view = dict(angle=self.angle, zoom=self.zoom, offset=[float(v / self.scale) for v in self.pan])
        if cut:
            view["cut"] = cut
        return view

    def save_camera(self, name=None, *, include_cut=True):
        if not getattr(self, "param", None) or not math.isfinite(self.scale) or self.scale <= 0:
            self.status.configure(text="请先打开有效的模型")
            return
        view = self.camera_state(include_cut)
        if view is None:
            return
        cut = view.get("cut")
        if name is None and cut:
            answer = SaveCutDialog(self.win, cut).result
            if answer is None:
                return
            name, include_cut = answer
        elif name is None:
            name = simpledialog.askstring("保存当前视角", "视角名称（最多 48 个字符）", parent=self.win)
        if name is None:
            return
        name = name.strip()
        try:
            views = read_views(self.views_path)
            if name in views and not messagebox.askyesno(
                "保存视角", f"替换已有视角“{name}”？", parent=self.win
            ):
                return
            if not include_cut:
                view.pop("cut", None)
            views[name] = view
            self.views_path.parent.mkdir(parents=True, exist_ok=True)
            save_json(self.views_path, validate(views))
            self.status.configure(text=f"已保存视角    /    {name}")
        except (OSError, ValueError) as exc:
            self.status.configure(text="无法保存视角    /    " + str(exc)[:100])

    def list_views(self):
        menu = self.saved_menu
        menu.delete(0, "end")
        try:
            views = read_views(self.views_path)
        except (ValueError, OSError):
            menu.add_command(label="无法打开 views.json", state="disabled")
            return
        if not views:
            menu.add_command(label="暂无视角，按 Ctrl+B 保存", state="disabled")
            return
        for name, v in views.items():
            mode = "剖面" if v["angle"] is None else "三维"
            detail = cut_description(v["cut"]) if "cut" in v else f"{mode}  {v['zoom']:.2f}×"
            menu.add_command(
                label=name,
                accelerator=detail,
                command=lambda n=name: self.restore_camera(n),
            )
        menu.add_separator()
        remove = self.remove_menu
        remove.delete(0, "end")
        for name in views:
            remove.add_command(label=name, command=lambda n=name: self.remove_camera(n))
        menu.add_cascade(label="删除视角", menu=remove)

    def remove_camera(self, name):
        if not messagebox.askyesno("删除视角", f"删除本机视角“{name}”？", parent=self.win):
            return
        try:
            views = read_views(self.views_path)
            views.pop(name, None)
            save_json(self.views_path, views)
            self.status.configure(text=f"已删除视角    /    {name}")
        except (OSError, ValueError) as exc:
            self.status.configure(text="无法删除视角    /    " + str(exc)[:100])

    def restore_camera(self, name):
        try:
            saved = read_views(self.views_path)[name]
        except (ValueError, OSError, KeyError) as exc:
            self.status.configure(text="无法恢复视角    /    " + str(exc)[:100])
            return
        if not getattr(self, "param", None):
            self.status.configure(text="请先打开有效的模型")
            return
        cut = saved.get("cut")
        if cut:
            if self.data is None:
                self.status.configure(text="剖切视角需要计算结果，请先计算或打开结果")
                return
            if self.motion is None or "bricks" not in self.motion or self.volume is None:
                self.status.configure(text="无法恢复剖切，旧结果缺少体单元记录，请重新计算")
                return
            full = self.cut_source if self.cut_source is not None else self.volume
            if not same_bounds(cut["bounds"], bounds(full)):
                self.status.configure(text="模型局部坐标范围不一致，未切换视角或剖切位置")
                return
        if saved["angle"] is not None and self.mode and self.volume is None:
            self.status.configure(text="旧记录缺少三维外表面，请重新计算")
            return
        if self.picking and saved["angle"] is not None:
            self.toggle_points()
        if cut and not self.mode:
            self.show(1)
        if not cut:
            self.reset_cut()
        if not self.apply_camera(saved):
            return
        info = "    ·    " + cut_description(cut) if cut else ""
        self.status.configure(text=f"已恢复视角    /    {name}{info}")

    def apply_camera(self, saved):
        cut = saved.get("cut")
        self.draw_line = self.line_drag = self.pin = self.pin_item = None
        self.angle = tuple(saved["angle"]) if saved["angle"] is not None else None
        self.view.set(next((key for key, value in VIEWS.items() if value == self.angle), "自由旋转"))
        self.zoom = saved["zoom"]
        self.pan = [0, 0]
        if cut:
            self.open_cut(cut["percent"], cut["keep_high"], axis=cut["axis"])
        # Packing the controls changes the canvas height and therefore scale.
        if cut and self.cut_source is None:
            return False
        self.win.update_idletasks()
        self.draw()
        self.pan = [v * self.scale for v in saved["offset"]]
        self.draw()
        return True
