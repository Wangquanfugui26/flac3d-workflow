"""Workstation inputs in display units. Convert once before solver dispatch."""

import math

from .core import SlopeSpec

# key, label, unit, default, lower bound, upper bound
ROCK = [
    ("density", "密度", "kg/m³", 2500, 500, 5000),
    ("young", "弹性模量", "MPa", 100, 10, 150000),
    ("poisson", "泊松比", "", 0.25, 0.05, 0.45),
    ("cohesion", "黏聚力", "kPa", 150, 1, 50000),
    ("friction", "内摩擦角", "°", 30, 1, 60),
]
CASES = {
    "slope": [
        ("rise", "单级高度", "m", 10, 4, 20),
        ("angle", "单级坡角", "°", 45, 25, 65),
        *[(f"w{i}", f"平台 {i} 宽度", "m", width, 3, 18) for i, width in enumerate((8, 6, 6, 6), 1)],
        ("margin", "两侧各延伸", "m", 20, 12, 50),
        ("factor", "回放折减系数", "", 3.2, 1, 10),
        *ROCK,
    ],
    "road": [
        ("width", "巷道净宽", "m", 6, 2, 14),
        ("height", "巷道净高", "m", 4, 2, 12),
        ("pressure", "顶部压力", "MPa", 2, 0.1, 15),
        ("ratio", "侧压系数", "", 0.6, 0.2, 2),
        ("tension", "抗拉强度", "MPa", 0.5, 0, 10),
        *[
            (k, label, unit, {"young": 5000, "cohesion": 2000, "friction": 35}.get(k, default), lo, hi)
            for k, label, unit, default, lo, hi in ROCK
        ],
    ],
}


CASES["profile"] = [*CASES["slope"][6:]]


def defaults(kind):
    return {row[0]: row[3] for row in CASES[kind]}


def prepare(kind, raw):
    p = {}
    for key, label, unit, _, lo, hi in CASES[kind]:
        try:
            value = float(raw[key])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{label} 需要填写数字") from None
        if not lo <= value <= hi:
            raise ValueError(f"{label} 范围为 {lo} – {hi} {unit}")
        p[key] = value
    material = dict(
        density=p["density"],
        young=p["young"] * 1e6,
        poisson=p["poisson"],
        cohesion=p["cohesion"] * 1000,
        friction=p["friction"],
    )
    if kind == "road":
        if p["width"] % 2 or p["height"] % 2:
            raise ValueError("1 m 网格下，巷道净宽与净高需为偶数米")
        return dict(
            material,
            width=int(p["width"]),
            height=int(p["height"]),
            pressure=p["pressure"] * 1e6,
            ratio=p["ratio"],
            tensile=p["tension"] * 1e6,
        )
    if kind == "profile":
        from .profiles import points

        rows = points(raw.get("points", ""))
        low = min(z for _, z in rows)
        terrain = tuple((x - rows[0][0], z - low) for x, z in rows)
        return SlopeSpec(
            **material,
            height=max(z for _, z in terrain),
            width=terrain[-1][0] + 2 * p["margin"],
            depth=4,
            terrain=terrain,
            max_steps=30000,
        )
    widths = tuple(p[f"w{i}"] for i in range(1, 5))
    h = 4 * p["rise"]
    width = 2 * p["margin"] + sum(widths) + h / math.tan(math.radians(p["angle"]))
    return SlopeSpec(
        **material, height=h, angle=p["angle"], width=width, depth=4, platforms=widths, max_steps=30000
    )
