"""Desktop rendering and field scales. All coordinates are local model metres."""

import json
from functools import lru_cache
import math
from .motion import displaced, projected, STATE
import re
import tkinter as tk
from tkinter import colorchooser, ttk

import numpy as np

from .core.grid import extrude
from .mesh_frame import MeshFrame, MIN_FACES, DEFAULT_EDGE

VIEWS = {
    "中剖面": None,
    "轴测": (30, 24),
    "正视 −Y": (0, 0),
    "背视 +Y": (180, 0),
    "左视 −X": (-90, 0),
    "右视 +X": (90, 0),
    "俯视 +Z": (0, 90),
    "仰视 −Z": (0, -90),
}
LAYERS = ("总位移", "剪应变增量", "塑性状态", "竖向位移", "竖向应力")
UNITS = ("mm", "", "", "mm", "MPa")
FLAGS = ("#dce6ed", "#95a5b6", "#008d85", "#efa936", "#993a65")
RAMPS = {
    "彩虹": ("#0000cd", "#0099ff", "#00ffff", "#00cc66", "#ffff00", "#ff8800", "#df0000"),
    "蓝白红": ("#163b97", "#64bfff", "#f9faf9", "#ff9854", "#ac1325"),
    "热度": ("#fcf3dc", "#fbbe58", "#e8583e", "#741a4b"),
    "青蓝": ("#e5f6f1", "#61c4bd", "#147592", "#1c3061"),
}
DASH = {"实线": (), "虚线": (5, 4), "点线": (1, 4)}
THEMES = {"深色": ("#192634", "#497e95", "#334858"), "白色": ("#ffffff", "#6596ae", "#dce4eb")}
FONT = "Microsoft YaHei UI"


def rgb(code):
    return np.array(tuple(bytes.fromhex(code[1:])))


def hex_color(vals):
    return "#%02x%02x%02x" % tuple(np.clip(vals, 0, 255).astype(int))


def palette(colors, count):
    v = np.linspace(0, 1, count)
    stops = np.linspace(0, 1, len(colors))
    return [
        hex_color(row)
        for row in np.stack(
            [np.interp(v, stops, channel) for channel in np.array([rgb(c) for c in colors]).T], axis=1
        )
    ]


def rotate(angles):
    a, b = map(math.radians, angles)
    x, y, u, v = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    return np.array([[x, y, 0], [-y * v, x * v, u], [y * u, -x * u, v]])


@lru_cache(maxsize=128)
def shaded_colors(color):
    base = rgb(color)
    return tuple(hex_color(base * (0.68 + 0.48 * t / 32)) for t in range(-32, 33))


def visible_section(quads, plan, hidden, edges):
    """Preserve every interface and X break in the unmeshed fitted preview.

    A fitted column within a layer has straight vertical sides. Its exact
    boundary is the bottom pair of the first quad plus the top pair of the
    last. Never combine cells on a result field or across an excavation.
    """
    if not plan:
        return quads, None
    if plan.fitted and not edges:
        heights = [layer.rows for layer in plan.layers]
        rows = quads.reshape(sum(heights), -1, 4, 2)
        ends = np.cumsum(heights)
        starts = ends - heights
        strips = np.concatenate([rows[starts, :, :2], rows[ends - 1, :, 2:]], axis=2)
        labels = np.repeat(np.arange(len(heights)), rows.shape[1])
        quads = strips.reshape(-1, 4, 2)
    else:
        labels = plan.cells(quads)
    if hidden:
        keep = ~np.isin(labels, list(hidden))
        return quads[keep], labels[keep]
    return quads, labels


def ridges(faces):
    """Return per-face edges at sharp bends so the unshaded legend stays accurate."""
    n = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1)[:, None], 1e-12)
    pending = {}
    out = {}
    for i, quad in enumerate(faces.tolist()):
        for j in range(len(quad)):
            a, b = tuple(quad[j - 1]), tuple(quad[j])
            if a == b:
                continue  # Repeated terminal vertex in a clipped polygon.
            other = pending.pop((b, a), None)
            if other is None:
                pending[a, b] = i, j
            else:
                u, v = other
                if n[i] @ n[u] < 0.94:
                    out.setdefault(i, []).append(j)
                    out.setdefault(u, []).append(v)
    return out


def read_volume(path):
    if not path.is_file():
        return None
    with np.load(path, allow_pickle=False) as src:
        vol = {k: src[k] for k in ("faces", "values", "final")}
    n = len(vol["faces"])
    if not n or any(
        vol[k].shape != shape or not np.isfinite(vol[k]).all()
        for k, shape in (("faces", (n, 4, 3)), ("values", (31, n, 4)), ("final", (n, 4)))
    ):
        raise ValueError("三维外表面记录不完整")
    for field in (vol["values"], vol["final"]):
        flags = field[..., 2]
        if (
            np.any(field[..., :2] < 0)
            or np.any(flags < 0)
            or np.any(flags > 4)
            or np.any(flags != flags.astype(int))
        ):
            raise ValueError("无效的三维单元值")
    return vol


def field_colors(data, layer, frame, limits, stops, divisions):
    if layer == 4:
        series = data["stress"][:-1] if frame >= 0 else data["stress"][-1:]
    else:
        series = data["values"][:, :, layer] if frame >= 0 else data["final"][None, :, layer]
    values = series[frame]
    if layer == 2:
        return np.array(FLAGS)[values.astype(int)], None
    limit = float(np.abs(series).max())
    automatic = (
        (float(series.min()), float(series.max()))
        if layer == 4
        else (-limit if layer == 3 else 0, limit)
    )
    automatic = data.get("cut_ranges", {}).get(frame < 0, {}).get(layer, automatic)
    lo, hi = limits.get(layer, automatic)
    ramp = palette(stops, divisions)
    indices = (
        ((values.astype(float).clip(lo, hi) - lo) / max(hi - lo, 1e-30) * len(ramp))
        .clip(0, len(ramp) - 1)
        .astype(int)
    )
    return np.array(ramp)[indices], (ramp, lo, hi)


class ViewTools:
    def setup_view(self, strip):
        self.colors = THEMES["深色"]
        self.mesh_color = DEFAULT_EDGE
        self.pattern = "实线"
        self.ramp = "彩虹"
        self.custom = RAMPS["彩虹"]
        self.divisions = 12
        self.limits = {}
        self.pref_path = self.base / "appearance.json"
        if self.pref_path.is_file():
            try:
                cfg = json.loads(self.pref_path.read_text(encoding="utf-8"))
                colors, custom = cfg["colors"], cfg["custom"]
                if (
                    len(colors) == 3
                    and 2 <= len(custom) <= 24
                    and all(re.fullmatch("#[0-9a-fA-F]{6}", c) for c in [*colors, *custom])
                    and cfg["pattern"] in DASH
                    and cfg["ramp"] in [*RAMPS, "自定义"]
                    and cfg["divisions"] in (6, 8, 10, 12, 16, 20, 32, 64, 128)
                    and type(cfg["grid"]) is bool
                ):
                    self.colors, self.custom = tuple(colors), tuple(custom)
                    self.pattern, self.ramp, self.divisions = (
                        cfg["pattern"],
                        cfg["ramp"],
                        int(cfg["divisions"]),
                    )
                    self.grid.set(cfg["grid"])
                    edge = cfg.get("mesh_color", DEFAULT_EDGE)
                    if isinstance(edge, str) and re.fullmatch("#[0-9a-fA-F]{6}", edge):
                        self.mesh_color = edge
            except (OSError, ValueError, KeyError, TypeError):
                pass
        self.view = tk.StringVar(value="中剖面")
        self.angle = self.volume = self.solid = None
        self.last_faces = None
        cb = ttk.Combobox(
            strip,
            textvariable=self.view,
            state="readonly",
            values=list(VIEWS),
            width=9,
            font=(FONT, -13),
        )
        cb.pack(side="right", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.change_view(self.view.get()))
        self.camera = cb
        shortcuts = tk.Frame(strip, bg=strip["bg"])
        for name, key in zip(("前", "后", "左", "右", "顶", "底"), list(VIEWS)[2:]):
            tk.Button(
                shortcuts,
                text=name,
                width=2,
                bd=0,
                relief="flat",
                bg="#f4f6f8",
                fg="#203953",
                font=(FONT, -12),
                command=lambda k=key: self.change_view(k),
            ).pack(side="left", padx=1, ipady=1)

        def resize(e):
            if e.width > 825:
                shortcuts.pack(side="right", padx=3)
            else:
                shortcuts.pack_forget()

        strip.bind("<Configure>", resize)
        self.box = None

    def change_view(self, key):
        if key != "中剖面" and self.mode and self.volume is None:
            self.status.configure(text="旧记录缺少三维外表面，请重新计算")
            key = "中剖面"
        self.draw_line = self.line_drag = None
        self.pin = None
        self.view.set(key)
        self.angle = VIEWS[key]
        self.fit()

    def open_3d(self):
        self.change_view("轴测" if self.angle is None else "中剖面")

    def appearance(self):
        if self.box is not None and self.box.winfo_exists():
            self.box.lift()
            return
        self.stop()
        box = self.box = tk.Toplevel(self.win)
        box.title("显示设置")
        box.transient(self.win)
        box.resizable(False, False)
        box.grab_set()
        body = ttk.Frame(box, padding=12)
        body.pack()

        def caption(i, text):
            ttk.Label(body, text=text).grid(row=i, column=0, sticky="w", padx=3, pady=4)

        def combo(i, text, options, value):
            caption(i, text)
            item = ttk.Combobox(body, values=list(options), state="readonly", width=19)
            item.set(value)
            item.grid(row=i, column=1, columnspan=2, sticky="ew")
            return item

        swatches = []

        def pick(b):
            value = colorchooser.askcolor(b["bg"], parent=box)[1]
            if value:
                b.configure(bg=value)

        def theme(name):
            for b, v in zip(swatches, (*THEMES[name], DEFAULT_EDGE)):
                b.configure(bg=v)

        caption(0, "视窗预设")
        for i, k in enumerate(THEMES, 1):
            ttk.Button(body, text=k, command=lambda k=k: theme(k)).grid(row=0, column=i, sticky="ew")
        for i, (k, color) in enumerate(
            zip(("背景", "几何模型", "坐标网格", "单元边线颜色"), (*self.colors, self.mesh_color)), 1
        ):
            caption(i, k)
            b = tk.Button(body, bg=color, height=1, bd=1, relief="solid")
            b.configure(command=lambda b=b: pick(b))
            b.grid(row=i, column=1, columnspan=2, sticky="ew", pady=2)
            swatches.append(b)
        lines = combo(5, "坐标线样式", [*DASH, "关闭"], self.pattern if self.grid.get() else "关闭")
        style = combo(6, "数值色阶", [*RAMPS, "自定义"], self.ramp)
        caption(7, "自定义色标   低 → 高")
        custom = ttk.Entry(body, width=37)
        custom.insert(0, " ".join(self.custom))
        custom.grid(row=8, column=0, columnspan=3, sticky="ew")
        steps = combo(9, "分级数", (6, 8, 10, 12, 16, 20, 32, 64, 128), self.divisions)
        layer = self.layer if self.layer != 2 else 0

        def bounds(*_):
            for entry, val in zip((low, high), self.limits.get(LAYERS.index(field.get()), ("", ""))):
                entry.delete(0, "end")
                entry.insert(0, val)

        field = combo(10, "范围所属变量", [LAYERS[i] for i in (0, 1, 3, 4)], LAYERS[layer])
        field.bind("<<ComboboxSelected>>", bounds)
        caption(11, "最小 / 最大")
        low, high = ttk.Entry(body, width=10), ttk.Entry(body, width=10)
        low.grid(row=11, column=1)
        high.grid(row=11, column=2)
        bounds()
        msg = ttk.Label(body, text="上下限同时留空为自动范围。位移 mm，应力 MPa。")
        msg.grid(row=12, column=0, columnspan=3, pady=8)

        def apply(close=False):
            k = LAYERS.index(field.get())
            vals = custom.get().split()
            if not 2 <= len(vals) <= 24 or any(not re.fullmatch("#[0-9a-fA-F]{6}", v) for v in vals):
                msg.configure(text="请输入 2–24 个 #RRGGBB 颜色，用空格隔开")
                return
            if low.get() or high.get():
                try:
                    a, b = float(low.get()), float(high.get())
                    if not a < b or not math.isfinite(b - a):
                        raise ValueError
                except ValueError:
                    msg.configure(text="请输入有效范围，最小值必须小于最大值")
                    return
                self.limits[k] = (a, b)
            else:
                self.limits.pop(k, None)
            self.colors = tuple(b["bg"] for b in swatches[:3])
            self.mesh_color = swatches[3]["bg"]
            self.grid.set(lines.get() != "关闭")
            if self.grid.get():
                self.pattern = lines.get()
            self.ramp, self.custom, self.divisions = style.get(), tuple(vals), int(steps.get())
            self.draw()
            try:
                self.save_preferences()
                msg.configure(text="已应用")
            except OSError:
                msg.configure(text="已应用，未能写入本地偏好")
            if close:
                box.destroy()

        for i, (name, cmd) in enumerate(
            [("应用", apply), ("确定", lambda: apply(True)), ("关闭", box.destroy)]
        ):
            ttk.Button(body, text=name, command=cmd).grid(row=13, column=i, sticky="ew")

    def save_preferences(self):
        self.base.mkdir(parents=True, exist_ok=True)
        self.pref_path.write_text(
            json.dumps(
                dict(
                    colors=self.colors,
                    mesh_color=self.mesh_color,
                    custom=self.custom,
                    pattern=self.pattern,
                    ramp=self.ramp,
                    divisions=self.divisions,
                    grid=self.grid.get(),
                )
            ),
            encoding="utf-8",
        )

    def display_limits(self):
        if getattr(self, "pair", None):
            return {**self.pair.ranges[self.frame < 0], **self.limits}
        return self.limits

    def field_scale(self, data):
        return field_colors(
            data,
            self.layer,
            self.frame,
            self.display_limits(),
            RAMPS.get(self.ramp, self.custom),
            self.divisions,
        )

    def legend(self, w, h, key):
        c = self.canvas
        if key is None:
            for i, name in enumerate(STATE):
                x = w / 2 - 192 + i * 81
                c.create_rectangle(x, h - 44, x + 14, h - 30, fill=FLAGS[i], outline="#6f818b")
                c.create_text(x + 20, h - 37, text=name, fill=self.ink, anchor="w")
            return
        ramp, lo, hi = key
        x = w - 110
        bottom = h - 82
        top = 157 if self.angle is not None and h >= 410 else 72
        length = bottom - top
        unit = f" ({UNITS[self.layer]})" if UNITS[self.layer] else ""
        c.create_text(
            x - 3, top - 23, text=LAYERS[self.layer] + unit, anchor="w", fill=self.ink, font=(FONT, -12)
        )
        if lo == hi:
            ramp = ramp[:1]
        for i, color in enumerate(ramp):
            y = bottom - i * length / len(ramp)
            c.create_rectangle(x, y, x + 17, y - length / len(ramp), fill=color, outline="")
        stride = max(1, math.ceil(19 * len(ramp) / max(length, 1)))
        ticks = range(0, len(ramp) + 1, stride) if lo != hi else [0]
        for i in sorted(set(ticks) | {len(ramp)}):
            if 0 < len(ramp) - i < stride and i:
                continue
            y = bottom - i * length / len(ramp)
            c.create_line(x + 17, y, x + 22, y, fill=self.ink)
            c.create_text(
                x + 26,
                y,
                text=f"{lo + (hi - lo) * i / len(ramp):.4g}",
                anchor="w",
                fill=self.ink,
                font=("Consolas", -12),
            )

    def render_solid(self, p, w, h, colors, polys=None):
        edges = self.mesh.get()
        if not self.mode and (self.solid is None or self.preview_edges != edges):
            self.preview_edges = edges
            depth = 2 if isinstance(p, dict) else p.depth
            # Frame the original solid, even while only a thin layer is visible.
            extent = polys
            if self.plan and self.plan.fitted:
                # All other points are vertically between the bottom and the surface.
                nx = len(polys) // sum(layer.rows for layer in self.plan.layers)
                extent = np.concatenate([polys[:nx], polys[-nx:]])
            front = np.insert(extent.reshape(-1, 2), 1, 0, axis=1)
            self.preview_extent = np.concatenate((front, front + [0, depth, 0]))
            polys, labels = visible_section(polys, self.plan, self.hidden_layers, edges)
            self.solid, owners = extrude(polys, depth, owners=True)
            self.face_layers = labels[owners] if labels is not None else None
        faces = self.volume["faces"] if self.mode else self.solid
        basis = rotate(self.angle)
        reference = self.cut_source["faces"] if self.mode and self.cut_source is not None else faces
        xyz = reference.reshape(-1, 3) if self.mode else self.preview_extent
        base = (xyz.min(0) + xyz.max(0)) / 2
        moved = (
            displaced(self.volume, self.motion, self.frame, self.magnification) if self.mode else faces
        )
        pts, normal, ids = projected(
            moved - base, basis, self.volume.get("counts") if self.mode else None
        )
        if self.mode and getattr(self, "pair", None):
            span = np.ptp(self.pair.bounds, axis=0) @ np.abs(basis.T)
        else:
            span = np.ptp(xyz @ basis.T, axis=0)
        rw = w - (115 if self.mode else 0)
        s = self.scale = min((rw - 95) / max(span[0], 0.01), (h - 138) / max(span[1], 0.01)) * self.zoom
        xy = pts[ids, :, :2] * [s, -s] + [rw / 2 + self.pan[0], h / 2 + self.pan[1]]
        if colors is None:
            n = normal[ids]
            light = (n / np.linalg.norm(n, axis=1)[:, None]) @ [-0.32, 0.56, 0.76]
            palette = self.preview_colors() if self.plan else [self.colors[1]]
            shades = np.asarray([shaded_colors(color) for color in palette])
            fills = shades[
                self.face_layers[ids] if self.plan else 0, 32 + np.rint(light * 32).astype(int)
            ]
        else:
            fills = colors[ids]
        if not edges and self.last_faces is not faces:
            self.ridges = ridges(faces)
            self.last_faces = faces
        self.paint(xy, fills, ids, None if self.mode or not self.plan else self.face_layers[ids])
        self.view_cube(w, h, basis)
        c = self.canvas
        for (dx, dy, _), k, col in zip(basis.T, "XYZ", ("#e46244", "#20a166", "#3890ea")):
            if dx * dx + dy * dy < 0.01:
                continue
            c.create_line(56, h - 56, 56 + dx * 31, h - 56 - dy * 31, width=2, arrow="last", fill=col)
            c.create_text(56 + dx * 42, h - 56 - dy * 42, text=k, fill=col)

    def face_coords(self, slot):
        if self.mesh_frame is not None:
            return self.mesh_frame.coords(slot)
        return self.canvas.coords(slot)

    def face_at(self, item, x, y):
        if self.mesh_frame is None:
            return item
        if item == self.mesh_frame.item:
            return self.mesh_frame.at(x, y)
        return None

    def paint_mesh(self, polys, colors, ids, materials):
        c = self.canvas
        frame = self.mesh_frame = MeshFrame((c.winfo_width(), c.winfo_height()), polys)
        frame.display(c, colors, self.mesh_color)
        if self.mode:
            values = ids.tolist() if ids is not None else range(frame.count)
            self.hits = dict(enumerate(values, 1))
            if self.pin is not None:
                self.pin_item = next((k for k, i in self.hits.items() if i == self.pin), None)
        elif materials is not None:
            self.preview_hits = dict(enumerate(materials.tolist(), 1))

    def paint(self, polys, colors, ids=None, materials=None):
        edge = self.mesh.get()
        if edge and len(polys) >= MIN_FACES:
            self.paint_mesh(polys, colors, ids, materials)
            return
        for i, (poly, color) in enumerate(zip(polys.reshape(-1, polys.shape[1] * 2).tolist(), colors)):
            item = self.canvas.create_polygon(
                poly, fill=color, outline=self.mesh_color if edge else color
            )
            if self.mode:
                idx = int(ids[i]) if ids is not None else i
                self.hits[item] = idx
                if self.pin == idx:
                    self.pin_item = item
            elif materials is not None:
                self.preview_hits[item] = int(materials[i])
            if ids is not None and not edge:
                for j in self.ridges.get(ids[i], ()):
                    self.canvas.create_line(
                        poly[2 * j - 2], poly[2 * j - 1], poly[2 * j], poly[2 * j + 1], fill="#354c61"
                    )

    def view_cube(self, w, h, basis):
        """Direct orthographic presets on a miniature of the current camera."""
        c = self.canvas
        center = np.array([w - 64 if h >= 410 else 59, 75])
        views = (("左视 −X", "右视 +X"), ("正视 −Y", "背视 +Y"), ("仰视 −Z", "俯视 +Z"))
        for axis, row in enumerate(views):
            depth = basis[2, axis]
            if abs(depth) < 0.005:
                continue
            face = np.eye(3)[axis] * (1 if depth > 0 else -1)
            i, j = np.delete(np.eye(3), axis, axis=0)
            corners = np.array([face - i - j, face + i - j, face + i + j, face - i + j])
            xy = (corners @ basis[:2].T) * [22, -22] + center
            view = row[int(depth > 0)]
            color = ("#5983a3", "#305c80", "#a7c5d8")[axis]
            item = c.create_polygon(
                xy.ravel().tolist(), fill=color, outline="#f6fbff", activefill="#0d8eb3", width=1
            )
            self.cube_hits[item] = view
            if abs(depth) > 0.30:
                label = c.create_text(
                    *xy.mean(axis=0),
                    text=view[0],
                    fill="#132c42" if axis == 2 else "white",
                    font=(FONT, -12, "bold"),
                )
                self.cube_hits[label] = view
        if np.max(abs(basis[2])) > 0.999:
            home = c.create_text(*center + [0, 34], text="轴测", fill=self.ink, font=(FONT, -11))
            self.cube_hits[home] = "轴测"
