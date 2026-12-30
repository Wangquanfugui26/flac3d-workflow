"""Compatibility and shared rendering scales for two workbench results."""

from dataclasses import dataclass
import math
from pathlib import Path

import numpy as np

# Format 1 archives prior to 0.17 use the same fixed units without a manifest.
RESULT_UNITS = {
    "coordinates": "m",
    "displacement": "mm",
    "nodal_displacement": "m",
    "shear_increment": "1",
    "stress_zz": "MPa",
    "factor_of_safety": "1",
}


@dataclass
class Result:
    path: Path
    kind: str
    raw: dict
    data: dict
    stats: dict
    volume: dict
    motion: dict
    project: Path = None

    @property
    def road(self):
        return self.kind == "road"

    def value(self):
        return self.stats["closure" if self.road else "factor_of_safety"]

    def bounds(self):
        xyz = self.volume["faces"].reshape(-1, 3)
        return np.array([xyz.min(axis=0), xyz.max(axis=0)])

    def check(self):
        if self.kind not in ("profile", "slope", "road"):
            raise ValueError("工况类型不支持")
        if (
            self.stats.get("brick_format") != 1
            or not self.motion
            or "bricks" not in self.motion
            or not self.volume
        ):
            raise ValueError("旧结果缺少体单元记录，请用 0.14 或更高版本重新计算")
        if self.stats.get("result_units", RESULT_UNITS) != RESULT_UNITS:
            raise ValueError("结果单位不一致，要求坐标 m、位移 mm、竖向应力 MPa")
        steps = self.data["steps"]
        if steps.dtype.kind not in "iu" or not np.array_equal(steps, np.arange(0, 1201, 40)):
            raise ValueError("回放计算步不匹配，要求从 0 到 1200 步，每 40 步一个采样")
        keys = (
            ("closure", "roof", "floor")
            if self.road
            else ("stable", "unstable", "factor", "factor_of_safety")
        )
        for key in keys:
            v = self.stats.get(key)
            if type(v) not in (float, int) or not math.isfinite(v):
                raise ValueError("结果指标缺失或无效")
        if not self.road:
            contact = self.stats.get("contact")
            if not isinstance(contact, list) or any(
                c not in ("left", "right", "base") for c in contact
            ):
                raise ValueError("边界检查记录缺失或无效")
        for point in self.raw.get("probes", []):
            if len(point) != 2 or not all(math.isfinite(float(x)) for x in point):
                raise ValueError("测点坐标无效")


def case_labels(cases):
    """Choose a short, verifiable distinction between two result buttons."""
    a, b = cases
    if a.road:

        def opening(case):
            raw = case.raw
            if raw.get("shape") == "圆形":
                return f"Ø{float(raw['width']):g} m"
            return f"{float(raw['width']):g}×{float(raw['height']):g} m"

        if all("width" in c.raw and "height" in c.raw for c in cases):
            shapes = tuple(opening(c) for c in cases)
            if shapes[0] != shapes[1]:
                return shapes
        for field, label, unit in (("pressure", "顶压", " MPa"), ("ratio", "侧压系数", "")):
            if all(field in c.raw for c in cases):
                values = tuple(float(c.raw[field]) for c in cases)
                if values[0] != values[1]:
                    return tuple(f"{label} {v:g}{unit}" for v in values)
    first, second = (c.raw.get("strata") or [] for c in cases)
    if len(first) == len(second):
        for left, right in zip(first, second):
            if left.get("name") != right.get("name") or left.get("law") != right.get("law"):
                continue
            name = left.get("name", "")
            if not 1 <= len(name) <= 6:
                continue
            for field, label, unit in (
                ("cohesion", "c", " kPa"),
                ("friction", "φ", "°"),
                ("young", "E", " MPa"),
            ):
                if field not in left or field not in right:
                    continue
                if left.get("law") == "弹性" and field != "young":
                    continue
                if float(left[field]) != float(right[field]):
                    return tuple(f"{name} {label}={float(s[field]):g}{unit}" for s in (left, right))
    return tuple(f"{c.stats['zones']:,} 单元" for c in cases)


class Pair:
    """Compare cases in a common local box, never by matching cell numbers."""

    def __init__(self, first, second, *, points=None):
        if first.path.resolve() == second.path.resolve():
            raise ValueError("请选择另一个计算结果目录")
        for case in (first, second):
            case.check()
        if first.road != second.road:
            raise ValueError("结果类型不同，边坡强度折减与巷道开挖不能配对")
        self.bounds = first.bounds()
        if not np.allclose(self.bounds, second.bounds(), atol=1e-7, rtol=0):
            raise ValueError("两个模型的局部坐标范围不一致，无法共用视角与剖切")
        self.cases = [first, second]
        self.labels = case_labels(self.cases)
        # Scratch points belong to this comparison only. Never alter the original project lists.
        self.probes = []
        initial = first.raw.get("probes", []) if points is None else points
        for group in (initial, second.raw.get("probes", [])):
            for x, z in group:
                point = [float(x), float(z)]
                if point not in self.probes:
                    self.probes.append(point)
        self.auto = tuple(min(a, b) for a, b in zip(first.motion["auto"], second.motion["auto"]))
        self.ranges = {}
        for final in (False, True):
            a, b = (c.motion["cut_ranges"][final] for c in self.cases)
            self.ranges[final] = {k: (min(a[k][0], b[k][0]), max(a[k][1], b[k][1])) for k in a}

    def summary(self, replay):
        a, b = self.cases
        if replay and not a.road and a.stats["factor"] != b.stats["factor"]:
            return f"回放折减不同   {a.stats['factor']:g} / {b.stats['factor']:g}"
        delta = b.value() - a.value()
        if a.road:
            return f"终态移近 B−A  {delta:+.3f} mm"
        return f"Fs B−A  {delta:+.5f}"
