"""Local one-at-a-time derivatives crossed with a three-level mesh sweep."""

from copy import deepcopy
from dataclasses import asdict, dataclass
import math
from itertools import combinations

from ..cases import OPTIONS, prepare
from .grid import mesh_size
from .strata import plan_for

PARAMETERS = {
    "cohesion": ("黏聚力", "kPa", "c"),
    "friction": ("内摩擦角", "°", "φ"),
    "young": ("弹性模量", "MPa", "E"),
    "density": ("密度", "kg/m³", "ρ"),
    "poisson": ("泊松比", "", "ν"),
}


@dataclass(frozen=True)
class Design:
    kind: str
    params: dict
    layer: int = 0
    keys: tuple = ("cohesion", "friction")
    percent: float = 10
    tolerance: float = 2
    resolution: float = 0.01
    rows: tuple = ()

    @property
    def target(self):
        return self.params["strata"][self.layer]["name"] if self.params.get("strata") else "均质材料"

    @property
    def axis(self):
        if self.rows:
            return "目标层竖向加密"
        return "水平加密" if self.params.get("fit_layers") else "剖面 XZ 加密"

    def material(self, raw):
        return raw["strata"][self.layer] if raw.get("strata") else raw

    def jobs(self):
        if self.kind not in ("slope", "profile"):
            raise ValueError("研究功能适用于台阶式边坡和导入的边坡剖面")
        if not isinstance(self.params, dict):
            raise ValueError("缺少工程参数")
        prepare(self.kind, self.params)
        if type(self.layer) is not int or not 0 <= self.layer < max(
            1, len(self.params.get("strata", []))
        ):
            raise ValueError("请选择有效的目标层")
        if (
            not isinstance(self.keys, (tuple, list))
            or not self.keys
            or any(not isinstance(k, str) or k not in PARAMETERS for k in self.keys)
            or len(set(self.keys)) != len(self.keys)
        ):
            raise ValueError("请至少选择一个参数，且不能重复")
        for value, lo, hi, label in [
            (self.percent, 0.1, 50, "扰动幅度 (%)"),
            (self.tolerance, 0.01, 20, "网格容差 (%)"),
            (self.resolution, 0.001, 0.05, "折减分辨率"),
        ]:
            if type(value) not in (float, int) or not lo <= value <= hi:
                raise ValueError(f"{label} 范围为 {lo}–{hi}")
        if not isinstance(self.rows, (list, tuple)) or (
            self.rows
            and (
                not self.params.get("fit_layers")
                or len(self.rows) != 3
                or not all(type(n) is int and 1 <= n <= 24 for n in self.rows)
                or not self.rows[0] < self.rows[1] < self.rows[2]
            )
        ):
            raise ValueError("竖向加密需要贴层网格和三个递增的行数（1–24）")
        jobs = []
        for key, sign in [("base", 0)] + [(k, s) for k in self.keys for s in (-1, 1)]:
            previous = 0
            for m, level in enumerate(OPTIONS["density_level"], 1):
                raw = deepcopy(self.params)
                rock = self.material(raw)
                if self.rows:
                    rock["rows"] = self.rows[m - 1]
                else:
                    raw["density_level"] = level
                value = None
                if sign:
                    value = float(rock[key]) * (1 + sign * self.percent / 100)
                    rock[key] = value = float(f"{value:.14g}")
                label = "基准" if not sign else f"{PARAMETERS[key][0]} {sign * self.percent:+g}%"
                try:
                    p = prepare(self.kind, raw)
                    shape = mesh_size(p, plan_for(p, raw))
                except ValueError as exc:
                    raise ValueError(f"M{m} · {label} · {exc}") from None
                if math.prod(shape) <= previous:
                    raise ValueError("相邻网格单元数未增加，请检查划分")
                previous = math.prod(shape)
                name = f"m{m}-{key}" + {-1: "-low", 1: "-high", 0: ""}[sign]
                jobs.append(Job(name, m, key, sign, label, value, shape, raw))
        return jobs


@dataclass(frozen=True)
class Job:
    name: str
    mesh: int
    key: str
    sign: int
    label: str
    value: object
    shape: tuple
    params: dict

    def record(self, report):
        f, lo, hi, ratio = [
            report[k] for k in ("factor_of_safety", "stable", "unstable", "gravity_ratio")
        ]
        if (
            not all(math.isfinite(x) for x in (f, lo, hi, ratio))
            or not (0 < lo <= f <= hi and lo < hi and 0 <= ratio <= 1e-5)
            or report["zones"] != math.prod(self.shape)
        ):
            raise ValueError(f"{self.name} 的安全系数区间、网格或重力平衡校验失败")
        return dict(
            name=self.name,
            mesh=self.mesh,
            key=self.key,
            sign=self.sign,
            label=self.label,
            value=self.value,
            shape=list(self.shape),
            zones=report["zones"],
            fs=f,
            lo=lo,
            hi=hi,
            gravity_ratio=ratio,
        )


def abs_bounds(low, high):
    return (0 if low <= 0 <= high else min(abs(low), abs(high)), max(abs(low), abs(high)))


def step_change(a, b, limit):
    """Percent change relative to the preceding level, with bracket extremes."""
    value = abs(b["fs"] / a["fs"] - 1) * 100
    lo, hi = abs_bounds(100 * (b["lo"] / a["hi"] - 1), 100 * (b["hi"] / a["lo"] - 1))
    state = "通过" if hi <= limit else "超限" if lo > limit else "待辨别"
    return dict(change=value, lo=lo, hi=hi, state=state)


def central(base, minus, plus, percent):
    scale = 2 * percent / 100
    value = (plus["fs"] - minus["fs"]) / (scale * base["fs"])
    bounds = [
        delta / (scale * den)
        for delta in (plus["lo"] - minus["hi"], plus["hi"] - minus["lo"])
        for den in (base["lo"], base["hi"])
    ]
    lo, hi = min(bounds), max(bounds)
    return dict(value=value, lo=lo, hi=hi, direction="正" if lo > 0 else "负" if hi < 0 else "待辨别")


def summarize(design, records):
    jobs = design.jobs()
    if len(records) != len(jobs) or any(row["name"] != job.name for job, row in zip(jobs, records)):
        raise ValueError("工况尚未齐全或顺序不符，不能发布汇总")
    table = {(row["mesh"], row["key"], row["sign"]): row for row in records}
    steps = []
    for row in records:
        m = row["mesh"]
        if m == 1:
            continue
        prev = table[m - 1, row["key"], row["sign"]]
        steps.append(
            dict(
                name=row["name"], mesh=m, label=row["label"], **step_change(prev, row, design.tolerance)
            )
        )
    effects = []
    ranks = []
    for m in (1, 2, 3):
        group = []
        for key in design.keys:
            result = central(table[m, "base", 0], table[m, key, -1], table[m, key, 1], design.percent)
            group.append(dict(mesh=m, key=key, **result))
        group.sort(key=lambda e: -abs(e["value"]))
        for index, e in enumerate(group):
            e["rank"] = index + 1
            e["abs_lo"], e["abs_hi"] = abs_bounds(e["lo"], e["hi"])
        distinct = all(a["abs_lo"] > b["abs_hi"] for a, b in combinations(group, 2))
        ranks.append(dict(mesh=m, order=[e["key"] for e in group], distinct=distinct))
        effects.extend(group)
    order = (
        "单参数"
        if len(design.keys) == 1
        else "排序未分清"
        if not all(r["distinct"] for r in ranks)
        else "排序一致"
        if len({tuple(r["order"]) for r in ranks}) == 1
        else "排序变化"
    )
    drift = []
    for key in design.keys:
        rows = [e for e in effects if e["key"] == key]
        lower = max(0, max(e["lo"] for e in rows) - min(e["hi"] for e in rows))
        upper = max(a["hi"] - b["lo"] for a in rows for b in rows if a is not b)
        spread = max(e["value"] for e in rows) - min(e["value"] for e in rows)
        drift.append(dict(key=key, spread=spread, lo=lower, hi=upper))
    state = mesh_status(steps)
    return dict(
        design=asdict(design),
        target=design.target,
        axis=design.axis,
        cases=records,
        steps=steps,
        effects=effects,
        ranks=ranks,
        drift=drift,
        status=state,
        order=order,
        worst=max(steps, key=lambda s: s["hi"]),
    )


def mesh_status(steps):
    return (
        "超限"
        if any(s["state"] == "超限" for s in steps)
        else "待辨别"
        if any(s["state"] == "待辨别" for s in steps)
        else "通过"
    )
