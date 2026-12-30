"""Named local orthographic cameras, independent of solver and result field."""

import json
import math
import tkinter as tk
from tkinter import simpledialog, messagebox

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


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("视角库格式错误")
    for name, v in data.items():
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 48
            or not name.isprintable()
            or not isinstance(v, dict)
            or "angle" not in v
            or (v["angle"] is not None and not _pair(v["angle"], (360, 90)))
            or not _number(v.get("zoom"), 0.25, 30)
            or not _pair(v.get("offset"), (1e7, 1e7))
        ):
            raise ValueError("请检查视角名称、角度或缩放范围")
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

    def save_camera(self, name=None):
        if not getattr(self, "param", None) or not math.isfinite(self.scale) or self.scale <= 0:
            self.status.configure(text="请先打开有效的模型")
            return
        if name is None:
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
            views[name] = dict(
                angle=self.angle, zoom=self.zoom, offset=[float(v / self.scale) for v in self.pan]
            )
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
            menu.add_command(
                label=name,
                accelerator=f"{mode}  {v['zoom']:.2f}×",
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
        if saved["angle"] is not None and self.mode and self.volume is None:
            self.status.configure(text="旧记录缺少三维外表面，请重新计算")
            return
        self.draw_line = self.line_drag = self.pin = None
        self.angle = tuple(saved["angle"]) if saved["angle"] is not None else None
        self.view.set(next((key for key, value in VIEWS.items() if value == self.angle), "自由旋转"))
        self.zoom = saved["zoom"]
        self.pan = [0, 0]
        self.draw()
        self.pan = [v * self.scale for v in saved["offset"]]
        self.draw()
        self.status.configure(text=f"已恢复视角    /    {name}")
