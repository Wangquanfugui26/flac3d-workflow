"""Solver-independent layer geometry in local metres, ordered bottom to top."""

from dataclasses import dataclass
import math
import re

import numpy as np

COLORS = ("#647b92", "#739b9b", "#c89d65", "#b88053", "#ce7060", "#a993bd", "#789953", "#968477")
LAWS = ("Mohr-Coulomb", "弹性", "Drucker-Prager")
BOUNDS = {
    "density": ("密度", 500, 5000),
    "young": ("弹性模量", 10, 150000),
    "poisson": ("泊松比", 0.05, 0.45),
    "cohesion": ("黏聚力", 1, 50000),
    "friction": ("内摩擦角", 1, 60),
    "tension": ("抗拉强度", 0, 10),
    "dilation": ("剪胀角", 0, 60),
}


def material(raw, road):
    law = raw.get("law", LAWS[0])
    if law not in LAWS or (not road and law != LAWS[0]):
        raise ValueError("边坡强度折减仅支持 Mohr-Coulomb 各层材料")
    result = {"law": law}
    for key, (label, low, high) in BOUNDS.items():
        if law == "弹性" and key not in ("density", "young", "poisson"):
            continue
        try:
            v = float(raw[key])
            if not low <= v <= high:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{label}范围为 {low}–{high}") from None
        result[key] = v
    if law != "弹性" and result["dilation"] > result["friction"]:
        raise ValueError("剪胀角不能大于内摩擦角")
    result["young"] *= 1e6
    if law != "弹性":
        result["cohesion"] *= 1e3
        result["tensile"] = result.pop("tension") * 1e6
        if law == "Mohr-Coulomb" and result["tensile"] > result["cohesion"] / math.tan(
            math.radians(result["friction"])
        ):
            raise ValueError("抗拉强度超过黏聚力与内摩擦角确定的上限")
    return result


def checked_line(points):
    if not isinstance(points, (list, tuple)) or not 2 <= len(points) <= 60:
        raise ValueError("分界线需要 2–60 个 X,Z 坐标")
    try:
        pts = tuple((float(x), float(z)) for x, z in points)
    except (TypeError, ValueError):
        raise ValueError("分界线坐标格式错误") from None
    if not np.isfinite(pts).all() or np.max(np.abs(pts)) > 1e6:
        raise ValueError("请检查分界线坐标与单位")
    if pts[0][0] > pts[-1][0]:
        pts = pts[::-1]
    if any(b[0] - a[0] < 1e-5 for a, b in zip(pts, pts[1:])):
        raise ValueError("分界线横坐标必须单向递增，不能竖直或回折")
    return pts


def elevation(line, x):
    return np.interp(x, *np.array(line).T)


@dataclass(frozen=True)
class Layer:
    name: str
    color: str
    roof: tuple
    rock: dict
    rows: int


@dataclass(frozen=True)
class Strata:
    layers: tuple
    fitted: bool

    def classify(self, x, z):
        ids = np.zeros_like(x, dtype=int)
        for layer in self.layers[:-1]:
            ids += z >= elevation(layer.roof, x) - 1e-7
        return ids

    def cells(self, quads):
        return self.classify(*quads.mean(axis=1).T)

    def vertical_grid(self, x, top):
        z0 = np.zeros_like(top)
        segments = [z0[None, :]]
        for layer in self.layers:
            z1 = elevation(layer.roof, x) if layer.roof else top
            segments.append(np.linspace(z0, z1, layer.rows + 1)[1:])
            z0 = z1
        return np.concatenate(segments)


def plan_for(p, raw):
    items = raw.get("strata", [])
    if not isinstance(items, (list, tuple)) or len(items) > 12:
        raise ValueError("地层数量最多 12 层")
    if not items:
        return None
    road = isinstance(p, dict)
    fitted = raw.get("fit_layers", False)
    if type(fitted) is not bool or (road and fitted):
        raise ValueError("贴层网格仅用于地表边坡")
    surface = ((0, 40), (40, 40)) if road else p.profile
    width = surface[-1][0]
    knots = {x for x, _ in surface}
    layers = []
    for n, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError("无效的地层记录")
        name = str(item.get("name", "")).strip()
        color = item.get("color", "")
        if (
            not 1 <= len(name) <= 24
            or not name.isprintable()
            or name[0] in "=+-@"
            or any(l.name == name for l in layers)
        ):
            raise ValueError("请填写不重复的地层名称（1–24 字）")
        if not isinstance(color, str) or not re.fullmatch("#[a-fA-F0-9]{6}", color):
            raise ValueError("地层颜色格式为 #RRGGBB")
        try:
            rows = int(str(item.get("rows", 4)))
            if not 1 <= rows <= 24:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"{name} 的网格行数范围为 1–24") from None
        if n == len(items) - 1:
            if item.get("roof"):
                raise ValueError("最上层顶面应为地表")
            line = ()
        else:
            line = checked_line(item.get("roof"))
            if line[0][0] > width or line[-1][0] < 0:
                raise ValueError(f"{name} 顶界超出模型")
            knots.update(x for x, _ in line if 0 < x < width)
        try:
            props = material(item, road)
        except ValueError as exc:
            raise ValueError(f"{name} · {exc}") from None
        layers.append(Layer(name, color, line, props, rows))
    x = np.array(sorted(knots))
    last = None
    for layer in layers[:-1]:
        z = elevation(layer.roof, x)
        if last is not None and np.any(z - last < 1e-4):
            raise ValueError(f"{layer.name} 顶界与下方分界线交叉或重合")
        if fitted and np.any((z < 0.05) | (elevation(surface, x) - z < 0.05)):
            raise ValueError("贴层模式要求所有分界线均位于模型内部，出露请改用单元中心划分")
        last = z
    plan = Strata(tuple(layers), fitted)
    from .grid import preview, mesh_size

    if fitted and math.prod(mesh_size(p, plan)) > 24000:
        raise ValueError("贴层网格超过 24000 个单元，请减少网格行数")
    cells = preview(p, plan)
    ids = plan.cells(cells)
    if fitted:
        nx = mesh_size(p, plan)[0]
        expected = np.repeat(np.arange(len(layers)), [nx * l.rows for l in layers])
        if not np.array_equal(ids, expected):
            raise ValueError("分界折点在当前网格中跨层，请加密水平网格或调整折点")
    for i, layer in enumerate(layers):
        if not np.any(ids == i):
            raise ValueError(f"{layer.name} 未分到实体单元，请调整分界线或加密网格")
    return plan
