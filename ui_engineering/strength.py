"""A single-layer slope variant and portable A/B result. No solver-specific commands."""

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import math
import re

import numpy as np

from flac3d_workflow.core.strata import BOUNDS, material
from flac3d_workflow.workspace import save_workspace
from solve_worker import validate_input

KEYS = ("cohesion", "friction")
UNITS = ("kPa", "°")
COMPARISON = "comparison.fwz"


def layer(raw, index):
    layers = raw.get("strata") or [raw]
    if not 0 <= index < len(layers):
        raise ValueError("请重新选择有效岩层")
    return layers[index]


def layer_name(raw, index):
    return layer(raw, index)["name"] if raw.get("strata") else "均质材料"


def display(value):
    return str(float(value)).removesuffix(".0")


def strengths(raw, index):
    obj = layer(raw, index)
    return tuple(float(obj[k]) for k in KEYS)


def parse(key, text):
    label, low, high = BOUNDS[key]
    if not re.fullmatch(r"[+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text.strip()):
        raise ValueError(f"{label}需要填写数字")
    value = float(text)
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label}范围为 {low}–{high}")
    return value


@dataclass(frozen=True)
class Variant:
    index: int
    raw: dict
    name: str
    before: tuple
    after: tuple

    @property
    def description(self):
        c, phi = map(display, self.after)
        return f"{self.name}   c = {c} kPa   φ = {phi}°"


def duplicate(kind, source, index, cohesion, friction):
    if kind not in ("slope", "profile"):
        raise ValueError("仅适用于边坡强度折减")
    name = layer_name(source, index)
    before = strengths(source, index)
    after = tuple(parse(k, v) for k, v in zip(KEYS, (cohesion, friction)))
    if before == after:
        raise ValueError("请先修改至少一个参数")
    raw = deepcopy(source)
    target = layer(raw, index)
    for key, old, new in zip(KEYS, before, after):
        if new != old:
            target[key] = new
    # Also enforce the Mohr-Coulomb tensile cap for a homogeneous slope.
    material(target, False)
    raw["name"] = f"边坡 · {name} · c={display(after[0])} kPa · φ={display(after[1])}°"
    validate_input(kind, raw)
    return Variant(index, raw, name, before, after)


def changed_layer(first, second):
    """Recognize a strength-only pair even when it is reopened via Ctrl+O."""
    if first.road or first.kind != second.kind:
        return None
    a, b = first.raw, second.raw
    n = len(a.get("strata") or [])
    if n != len(b.get("strata") or []):
        return None
    # Older archives can omit a strength input. Do not invent a value for one.
    if not n and any(k not in raw for raw in (a, b) for k in KEYS):
        return None
    diff = [i for i in range(n or 1) if strengths(a, i) != strengths(b, i)]
    if len(diff) != 1:
        return None
    i = diff[0]
    expected = deepcopy(a)
    for key in KEYS:
        layer(expected, i)[key] = layer(b, i)[key]
    expected.pop("name", None)
    if expected != {k: v for k, v in b.items() if k != "name"}:
        return None
    return i


def save_cases(path, cases, points):
    """Save a real 0.20 workspace, including A even when A was read from another .fwz."""
    state = dict(
        format="flac3d-workflow/1",
        count=len(cases),
        active=len(cases) - 1,
        mode=1,
        frame=30,
        layer=1,
        divisions=32,
        factor="原形",
        grid=False,
        mesh=False,
        vectors=False,
        outline=True,
        picking=True,
        compare=len(cases) == 2,
        metric="剪应变增量",
        ramp="青蓝",
        pattern="实线",
        colors=["#ffffff", "#4c6371", "#b8c6cd"],
        custom=["#00224e", "#fee838"],
        mesh_color="#384653",
        limits={},
        probes=[list(map(float, p)) for p in points],
        point=0 if points else -1,
        camera=dict(angle=[26, 19], zoom=1, offset=[0, 0]),
    )
    if len(cases) == 2:
        state["qt_strength_compare"] = True
    save_workspace(Path(path), state, cases)


def save_comparison(folder, original, updated, variant, points):
    if updated.raw != variant.raw or changed_layer(original, updated) != variant.index:
        raise ValueError("工况输入与提交的岩层修改不一致")
    for key in ("zone_ids", "point_ids", "bricks", "xyz", "material"):
        if not np.array_equal(original.motion.get(key), updated.motion.get(key)):
            raise ValueError("原工况与新工况的网格或岩层归属不一致，未自动配对")
    path = folder / COMPARISON
    save_cases(path, [original, updated], points)
    return path
