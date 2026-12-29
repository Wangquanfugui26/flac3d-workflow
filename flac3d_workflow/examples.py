"""Editable demonstration inputs in metres, degrees, kPa (c) and MPa (E, tension)."""

from .cases import defaults
from .core.strata import COLORS, BOUNDS


def stratum(raw, name, index, roof=None, **kwargs):
    return (
        dict(
            {k: raw[k] for k in BOUNDS},
            name=name,
            color=COLORS[index % len(COLORS)],
            roof=roof or [],
            **{"law": raw.get("law", "Mohr-Coulomb"), "rows": 4},
        )
        | kwargs
    )


def layered_case(key):
    if key not in {"road", "fitted", "weathered", "weak", "equal", "refined"}:
        raise ValueError("Unknown layered example")
    kind = "road" if key == "road" else "slope"
    raw = defaults(kind)

    def layer(*args, **kwargs):
        return stratum(raw, *args, **kwargs)

    if kind == "slope":
        raw["density_level"] = "粗"
    if key == "road":
        raw.update(
            name="层状围岩巷道",
            strata=[
                layer("底板砂岩", 0, [[0, 16], [40, 16]], young=7000),
                layer("泥岩", 1, [[0, 23], [40, 23]], cohesion=1500, young=3600),
                layer("顶板砂岩", 2, [[0, 30], [40, 30]], young=8000, law="弹性"),
                layer("上覆岩层", 3, law="Drucker-Prager"),
            ],
        )
    elif key == "weathered":
        raw.update(
            name="台阶式边坡 · 风化分层",
            strata=[
                layer(
                    "完整基岩",
                    0,
                    [[0, 7], [20, 7], [80, 44], [140, 44]],
                    cohesion=260,
                    young=240,
                    friction=35,
                ),
                layer(
                    "中风化岩",
                    1,
                    [[0, 12], [20, 12], [80, 50], [140, 50]],
                    cohesion=185,
                    young=160,
                    friction=32,
                ),
                layer(
                    "强风化岩",
                    2,
                    [[0, 16], [20, 16], [80, 55], [140, 55]],
                    cohesion=135,
                    young=95,
                    friction=28,
                ),
                layer("表土", 3, cohesion=85, young=60, friction=25, density=2000),
            ],
        )
    else:
        raw.update(
            name="台阶式边坡 · 倾斜软弱夹层",
            strata=[
                layer("下盘岩体", 0, [[0, 7], [140, 46]], rows=6),
                layer("软弱夹层", 4, [[0, 10], [140, 49]], rows=3, young=65, cohesion=75, friction=22),
                layer("上盘岩体", 2, rows=7),
            ],
        )
        if key == "equal":
            raw["name"] = "台阶式边坡 · 同材料分区对照"
            raw["strata"][1].update(young=100, cohesion=150, friction=30)
        if key in ("fitted", "refined"):
            raw["fit_layers"] = True
        if key == "refined":
            raw["name"] = "贴层加密 · 倾斜软弱夹层"
            raw["strata"][1]["rows"] = 5
    return kind, raw


def study_example():
    """Same 140 m benched cross-section expressed as surface vertices."""
    _, original = layered_case("fitted")
    raw = dict(
        defaults("profile"),
        density_level="粗",
        fit_layers=True,
        strata=original["strata"],
        name="台阶式边坡 · 软弱夹层网格对照",
        points="0,0\n10,10\n18,10\n28,20\n34,20\n44,30\n50,30\n60,40\n100,40",
    )
    for layer, rows in zip(raw["strata"], (3, 2, 4)):
        layer["rows"] = rows
    return "profile", raw
