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
        ("margin", "坡脚水平延伸长度", "m", 20, 12, 100),
        ("crest", "坡顶水平延伸长度", "m", 60, 3, 120),
        ("factor", "回放折减系数", "", 3.2, 1, 10),
        *ROCK,
    ],
    "road": [
        ("width", "巷道净宽", "m", 6, 2, 14),
        ("height", "巷道净高", "m", 4, 2, 14),
        ("pressure", "顶部压力", "MPa", 2, 0.1, 15),
        ("ratio", "侧压系数", "", 0.6, 0.2, 2),
        ("tension", "抗拉强度", "MPa", 0.5, 0, 10),
        *[
            (k, label, unit, {"young": 5000, "cohesion": 2000, "friction": 35}.get(k, default), lo, hi)
            for k, label, unit, default, lo, hi in ROCK
        ],
    ],
}


CASES["profile"] = [("margin", "两侧各延伸", "m", 20, 12, 100), *CASES["slope"][2:]]
for kind in CASES:
    CASES[kind].append(("dilation", "剪胀角", "°", 0, 0, 60))
    if kind != "road":
        CASES[kind].append(("tension", "抗拉强度", "MPa", 0, 0, 10))
OPTIONS = {
    "density_level": ("粗", "标准", "细"),
    "shape": ("矩形", "圆形"),
    "law": ("Mohr-Coulomb", "弹性", "Drucker-Prager"),
}


def legacy_benches(raw):
    return [
        dict(
            height=raw.get("rise", 10),
            angle=raw.get("angle", 45),
            width=raw.get(f"w{i}", w) if i < 4 else None,
        )
        for i, w in enumerate((8, 6, 6, None), 1)
    ]


def slope_name(count):
    return f"台阶式边坡（{count} 个台阶）"


def normalize(kind, raw):
    values = dict(raw)
    if kind == "slope":
        # Pre-0.8.1 projects used one rise/angle, three widths and a top length.
        if "w4" in raw:
            values["crest"] = raw["w4"]
            if "density_level" not in raw:
                values["crest"] = float(raw["w4"]) + float(raw["margin"])
        if "benches" not in raw or any(k in raw for k in ("rise", "angle", "w1", "w2", "w3")):
            values["benches"] = legacy_benches(raw)
        for k in ("rise", "angle", "w1", "w2", "w3", "w4"):
            values.pop(k, None)
        if isinstance(values["benches"], (list, tuple)) and values.get("name") in (
            "四级边坡",
            "四级台阶边坡",
        ):
            values["name"] = slope_name(len(values["benches"]))
    return {**defaults(kind), **values}


def bench_geometry(rows):
    if not isinstance(rows, (tuple, list)) or not 1 <= len(rows) <= 32:
        raise ValueError("台阶数量应为 1 至 32")
    faces = []
    widths = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"请检查台阶 {i} 的参数")

        def read_value(key, name, lo, hi, unit):
            try:
                v = float(row[key])
            except (ValueError, KeyError, TypeError):
                raise ValueError(f"台阶 {i} 的{name}需要填写数字") from None
            if not lo <= v <= hi:
                raise ValueError(f"台阶 {i} 的{name}范围为 {lo} – {hi} {unit}")
            return v

        faces.append(
            (read_value("height", "高度", 4, 20, "m"), read_value("angle", "坡面角", 25, 65, "°"))
        )
        if i < len(rows):
            widths.append(read_value("width", "平台宽度", 3, 18, "m"))
        elif row.get("width") not in (None, ""):
            raise ValueError("最后一个台阶不设平台宽度，请在计算域中设置坡顶水平延伸长度")
    return tuple(faces), tuple(widths)


def defaults(kind):
    p = {row[0]: row[3] for row in CASES[kind]}
    p["density_level"] = "标准"
    if kind == "slope":
        p["benches"] = legacy_benches({})
    if kind == "road":
        p.update(shape="矩形", law="Mohr-Coulomb")
    return p


def prepare(kind, raw):
    from .core.strata import plan_for

    spec = geometry(kind, raw)
    plan_for(spec, raw)
    return spec


def geometry(kind, raw):
    raw = normalize(kind, raw)
    level = OPTIONS["density_level"].index(raw["density_level"])
    if kind == "road":
        if raw["shape"] not in OPTIONS["shape"] or raw["law"] not in OPTIONS["law"]:
            raise ValueError("无效断面或本构")
        if raw["shape"] == "圆形":
            raw["height"] = raw["width"]
        if raw["law"] == "弹性":
            raw.update(cohesion=1, friction=1, dilation=0, tension=0)
    p = {}
    for key, label, unit, _, lo, hi in CASES[kind]:
        try:
            value = float(raw[key])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{label} 需要填写数字") from None
        if not lo <= value <= hi:
            raise ValueError(f"{label} 范围为 {lo} – {hi} {unit}")
        p[key] = value
    if p["dilation"] > p["friction"]:
        raise ValueError("剪胀角不能超过内摩擦角")
    material = dict(
        density_level=level,
        dilation=p["dilation"],
        tensile=p["tension"] * 1e6,
        density=p["density"],
        young=p["young"] * 1e6,
        poisson=p["poisson"],
        cohesion=p["cohesion"] * 1000,
        friction=p["friction"],
    )
    if kind == "road":
        if p["width"] % 2 or p["height"] % 2:
            raise ValueError("巷道净宽、净高或直径需为偶数米")
        return dict(
            material,
            width=int(p["width"]),
            height=int(p["height"]),
            pressure=p["pressure"] * 1e6,
            ratio=p["ratio"],
            law=raw["law"],
            shape=raw["shape"],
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
    faces, intermediate = bench_geometry(raw["benches"])
    widths = intermediate + (p["crest"],)
    h = sum(rise for rise, _ in faces)
    width = p["margin"] + sum(widths) + sum(rise / math.tan(math.radians(a)) for rise, a in faces)
    return SlopeSpec(
        **material,
        height=h,
        top_inclusive=True,
        angle=faces[0][1],
        bench_faces=faces,
        width=width,
        depth=4,
        platforms=widths,
        max_steps=30000,
    )
