"""Compare effective input fields and archive samples without invoking a solver."""

from base64 import b64encode
import csv
from dataclasses import dataclass
from html import escape
from io import StringIO
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np

from . import __version__
from .cases import CASES, normalize
from .core.probes import paired_samples, write_pair_csv
from .core.strata import BOUNDS, checked_line
from .profiles import points


KINDS = {"road": "巷道", "profile": "自由剖面", "slope": "台阶式边坡"}
UNITS = {
    "density": "kg/m³",
    "young": "MPa",
    "cohesion": "kPa",
    "friction": "°",
    "dilation": "°",
    "tension": "MPa",
}
COLUMNS = ("类别", "项目", "单位", "工况 A", "工况 B")
FIELDS = (
    ("总位移", "mm", 0),
    ("竖向位移", "mm", 3),
    ("水平位移", "mm", 5),
    ("剪应变增量", "", 1),
    ("竖向应力", "MPa", 4),
)


def display(value):
    if value is None:
        return "—"
    if isinstance(value, (int, float, np.number)):
        return format(value, ".12g")
    return str(value)


@dataclass(frozen=True)
class Row:
    group: str
    field: str
    unit: str
    a: object
    b: object

    @property
    def changed(self):
        return self.a != self.b

    def cells(self):
        a, b = display(self.a), display(self.b)
        if self.changed and a == b:
            a, b = str(self.a), str(self.b)
        return self.group, self.field, self.unit, a, b


def join(left, right):
    return [Row(*key, left.get(key), right.get(key)) for key in dict.fromkeys((*left, *right))]


def origin(case, raw):
    """Original X,Z at local zero, whenever the source profile supplies a datum."""
    if case.kind == "profile":
        vertices = points(raw["points"])
        low, high = min(z for _, z in vertices), max(z for _, z in vertices)
        return vertices[0][0] - float(raw["margin"]), low - (high - low) / 2


def inputs(case, raw):
    result = {("几何", "模型", ""): KINDS[case.kind]}
    if case.road:
        result["几何", "断面", ""] = raw["shape"]
        result["几何", "净宽 / 直径", "m"] = float(raw["width"])
        result["几何", "净高", "m"] = float(raw["width"] if raw["shape"] == "圆形" else raw["height"])
        result["荷载", "顶部压力", "MPa"] = float(raw["pressure"])
        result["荷载", "侧压系数", ""] = float(raw["ratio"])
    elif case.kind == "profile":
        result["几何", "两侧各延伸", "m"] = float(raw["margin"])
        x0, z0 = origin(case, raw)
        result["坐标基准", "局部原点对应的原 X", "m"] = x0
        result["坐标基准", "局部原点对应的原 Z", "m"] = z0
        for i, (x, z) in enumerate(points(raw["points"]), 1):
            result["地表", f"折点 {i} 原 X", "m"] = x
            result["地表", f"折点 {i} 原 Z", "m"] = z
    else:
        result["几何", "坡脚延伸", "m"] = float(raw["margin"])
        result["几何", "坡顶长度", "m"] = float(raw["crest"])
        for i, bench in enumerate(raw["benches"], 1):
            group = f"台阶 {i}"
            result[group, "高度", "m"] = float(bench["height"])
            result[group, "坡面角", "°"] = float(bench["angle"])
            if i < len(raw["benches"]):
                result[group, "平台宽度", "m"] = float(bench["width"])
    result["网格", "密度档位", ""] = raw["density_level"]
    layers = raw.get("strata", [])
    fitted = layers and raw.get("fit_layers", False)
    result["网格", "地层划分", ""] = ("贴层" if fitted else "单元中心") if layers else "均质"
    for i, layer in enumerate(layers or [raw], 1):
        group = f"第 {i} 层" if layers else "均质材料"
        if layers:
            result[group, "名称", ""] = layer["name"]
            if fitted:
                result["网格", group + " 行数", ""] = int(layer.get("rows", 4))
            if layer.get("roof"):
                for j, (x, z) in enumerate(checked_line(layer["roof"]), 1):
                    result[group, f"顶界 {j} 局部 X", "m"] = x
                    result[group, f"顶界 {j} 局部 Z", "m"] = z
        law = layer.get("law", "Mohr-Coulomb") if case.road else "Mohr-Coulomb"
        result[group, "本构模型", ""] = law
        for key, (label, *_) in BOUNDS.items():
            if law == "弹性" and key not in ("young", "density", "poisson"):
                continue
            result[group, label, UNITS.get(key, "")] = float(layer[key])
    if not case.road:
        result["独立回放", "固定折减倍数", ""] = float(raw["factor"])
    return result


def recorded_ratio(stats, key):
    value = stats.get(key)
    if value is not None and (type(value) not in (float, int) or not math.isfinite(value) or value < 0):
        raise ValueError("不平衡比记录无效，请检查结果目录")
    return value


def results(case):
    s = case.stats
    low, high = case.bounds()
    out = {("网格", "单元数", ""): s["zones"]}
    for i, axis in enumerate("XYZ"):
        out["局部坐标", axis + " 范围", "m"] = f"{low[i]:g} 至 {high[i]:g}"
    if case.road:
        out["开挖前", "平均不平衡比", ""] = recorded_ratio(s, "initial_ratio")
        for field, key in (("顶板下沉", "roof"), ("底板隆起", "floor"), ("顶底板移近量", "closure")):
            out["开挖后平衡", field, "mm"] = s[key]
        out["开挖后平衡", "平均不平衡比", ""] = recorded_ratio(s, "final_ratio")
    else:
        out["初始平衡", "平均不平衡比", ""] = recorded_ratio(s, "gravity_ratio")
        for field, key in (
            ("安全系数 Fs", "factor_of_safety"),
            ("稳定端", "stable"),
            ("失稳端", "unstable"),
        ):
            out["强度折减", field, ""] = s[key]
        sides = {"left": "左侧", "right": "右侧", "base": "底部"}
        out["失稳端", "候选带触及边界", ""] = "、".join(sides[x] for x in s["contact"]) or "未检出"
        out["独立回放", "记录的折减倍数", ""] = s["factor"]
    out["回放", "采样范围", "步"] = "0 至 1200，间隔 40"
    return out


def probe(case, record, number, target, frame):
    label = f"M{number}"
    out = {
        (label, "查找 X", "m"): target[0],
        (label, "查找 Z", "m"): target[1],
        (label, "定位", ""): "无对应单元" if record is None else "已定位",
    }
    if record is None:
        return out
    idx, values = record
    data = case.data
    center = data["centers"][idx]
    out[label, "单元号", ""] = int(data["ids"][idx])
    layers = case.raw.get("strata")
    if layers:
        layer = int(data["material"][idx])
        material = layers[layer]
        name = f"第 {layer + 1} 层 · " + material["name"]
    else:
        material = case.raw
        name = "均质材料"
    out[label, "取样材料", ""] = name
    out[label, "本构模型", ""] = material.get("law", "Mohr-Coulomb") if case.road else "Mohr-Coulomb"
    for axis, value in zip("XYZ", center):
        out[label, "面中心 " + axis, "m"] = float(value)
    dx, dz = center[0] - target[0], center[2] - target[1]
    distance = math.hypot(dx, dz)
    out[label, "面中心至查找点距离", "m"] = 0.0 if distance < 1e-10 else distance
    for field, unit, col in FIELDS:
        out[label + f" · {case.data['steps'][frame]} 步", field, unit] = float(values[frame, col])
    return out


def project(case, raw, letter, probes):
    """Only include workbench project fields. Keep unknown metadata out of the package."""
    params = {}
    for k, _, _, default, *_ in CASES[case.kind]:
        # A disabled control can contain an old, invalid string.
        inactive = case.road and (
            (raw["shape"] == "圆形" and k == "height")
            or (raw["law"] == "弹性" and k in ("cohesion", "tension", "friction", "dilation"))
        )
        params[k] = default if inactive else float(raw[k])
    params.update(
        name="对比工况 " + letter,
        density_level=raw["density_level"],
        probes=probes,
        fit_layers=raw.get("fit_layers", False),
        strata=[],
    )
    if case.road:
        params.update(shape=raw["shape"], law=raw["law"])
        if raw["shape"] == "圆形":
            params["height"] = params["width"]
    elif case.kind == "slope":
        params["benches"] = [
            {k: row.get(k) for k in ("height", "angle", "width")} for row in raw["benches"]
        ]
    else:
        params["points"] = "\n".join(f"{x}, {z}" for x, z in points(raw["points"]))
    for layer in raw.get("strata", []):
        fields = ("name", "law", "color", "rows", "roof", *BOUNDS)
        params["strata"].append({k: layer[k] for k in fields if k in layer})
    return dict(kind=case.kind, params=params)


class PairReport:
    def __init__(self, pair, frame=-1):
        if frame < -1 or frame >= len(pair.cases[0].data["steps"]):
            raise ValueError("无效的回放帧")
        self.pair = pair
        self.frame = frame if frame >= 0 else len(pair.cases[0].data["steps"]) - 1
        self.step = int(pair.cases[0].data["steps"][self.frame])
        a, b = pair.cases
        raw = [normalize(c.kind, c.raw) for c in pair.cases]
        self.inputs = join(*(inputs(c, r) for c, r in zip(pair.cases, raw)))
        self.changes = [r for r in self.inputs if r.changed]
        self.results = join(results(a), results(b))
        self.projects = [
            project(c, r, letter, pair.probes) for c, r, letter in zip(pair.cases, raw, "AB")
        ]
        self.notes = []
        self.probes = []
        if len(self.changes) > 1:
            self.notes.append("多项输入记录不同，请分别控制变量后再判断单项影响。")
        if origin(a, raw[0]) != origin(b, raw[1]):
            self.notes.append("坐标基准不同。相同局部坐标可能对应不同现场位置。")
        if not np.array_equal(a.data["xy"], b.data["xy"]):
            self.notes.append("两份中剖面网格的坐标或排列不同，请核对取样面中心。")
        if not a.road:
            if a.stats["factor"] != b.stats["factor"]:
                self.notes.append("回放折减倍数不同，曲线不能用作同一折减水平下的对照。")
            if any(float(r["factor"]) != c.stats["factor"] for r, c in zip(raw, pair.cases)):
                raise ValueError("输入与回放记录的折减倍数不符，请核对结果目录")
        for i, target in enumerate(pair.probes):
            records = paired_samples(pair, i)
            rows = join(*(probe(c, r, i + 1, target, self.frame) for c, r in zip(pair.cases, records)))
            if not all(records):
                self.notes.append(f"M{i + 1} 存在缺测，未替换为邻近单元。")
            elif any(r.changed and r.field in ("取样材料", "本构模型") for r in rows):
                self.notes.append(f"M{i + 1} 的取样层或本构不同，请核对材料。")
            self.probes.extend(rows)
        self.title = "巷道开挖" if a.road else "边坡强度折减"
        self.summary = pair.summary(False)
        self.info = f"{len(self.changes)} 项输入差异    ·    {len(pair.probes)} 个测点    ·    回放第 {self.step} 步"

    def save(self, path, chart=None):
        path = Path(path)
        if path.suffix.lower() not in (".html", ".zip"):
            raise ValueError("请选择 HTML 或 ZIP 文件")
        document = html_report(self, chart)
        with TemporaryDirectory(dir=path.parent) as work:
            tmp = Path(work) / "output"
            if path.suffix.lower() == ".html":
                tmp.write_bytes(document.encode("utf8"))
            else:
                with ZipFile(tmp, "w", compression=ZIP_DEFLATED) as archive:
                    archive.writestr("report.html", document)
                    for letter, params in zip("AB", self.projects):
                        archive.writestr(
                            letter + ".json",
                            json.dumps(params, ensure_ascii=False, indent=2, allow_nan=False),
                        )
                    for name, rows in (
                        ("inputs", self.inputs),
                        ("results", self.results),
                        ("probes", self.probes),
                    ):
                        buf = StringIO()
                        writer = csv.writer(buf)
                        writer.writerow([*COLUMNS, "差异"] if name == "inputs" else COLUMNS)
                        for row in rows:
                            values = [
                                "" if v is None else v
                                for v in (row.group, row.field, row.unit, row.a, row.b)
                            ]
                            if name == "inputs":
                                values.append("不同" if row.changed else "相同")
                            writer.writerow(values)
                        archive.writestr(name + ".csv", buf.getvalue().encode("utf-8-sig"))
                    for i in range(len(self.pair.probes)):
                        buf = StringIO()
                        write_pair_csv(buf, self.pair, i)
                        archive.writestr(f"M{i + 1}.csv", buf.getvalue().encode("utf-8-sig"))
            os.replace(tmp, path)


GUIDE = (
    "测点按局部 X、Z 坐标在两份原始网格中分别定位，位移取面上四节点平均，剪应变增量和应力取相邻单元值。"
    "回放按计算步对齐，不代表物理时间。终态与回放分别记录。"
)
DATUM = (
    "巷道和台阶式边坡的原点在模型左下角。自由剖面用原始坐标减去表中局部原点坐标，得到模型坐标。"
    "报告未执行现场坐标配准。地层从下往上按序号对照。"
)


def html_report(report, chart=None):
    image = ""
    if chart:
        payload = b64encode(chart).decode("ascii")
        image = f'<img alt="所选测点的双工况回放曲线" src="data:image/png;base64,{payload}">'

    def table(rows, highlight=False):
        if not rows:
            return "<p>无记录</p>"
        headers = "".join(f"<th>{c}</th>" for c in COLUMNS)
        lines = []
        for row in rows:
            style = ' class="diff"' if highlight and row.changed else ""
            cells = "".join("<td>" + escape(item) + "</td>" for item in row.cells())
            lines.append("<tr" + style + ">" + cells + "</tr>")
        return f"<table><thead><tr>{headers}</tr></thead><tbody>{''.join(lines)}</tbody></table>"

    warnings = "".join(f"<li>{escape(s)}</li>" for s in report.notes)
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>岩土工作台 · {report.title}对比报告</title>
<style>
body{{font:15px/1.55 "Microsoft YaHei",sans-serif;color:#18334b;max-width:1080px;margin:3% auto;padding:0 20px}}
header{{border-bottom:3px solid #14618b;padding-bottom:14px}} h1{{font-size:25px;margin:8px 0}}
h2{{font-size:18px;margin:24px 0 8px;break-after:avoid}}p,small{{color:#475e71}}
b{{color:#075c80}} ul{{padding-left:20px;color:#883e06}} table{{border-collapse:collapse;width:100%;table-layout:fixed;font-variant-numeric:tabular-nums}}
th,td{{padding:6px 10px;border-bottom:1px solid #cad5de;text-align:left;overflow-wrap:anywhere}}
th{{background:#e5eef5}} th:nth-child(3){{width:8%}} th:nth-child(n+4),td:nth-child(n+4){{text-align:right}}
tr:nth-child(even){{background:#f5f8fa}}tr.diff td:nth-child(n+4){{color:#994100;font-weight:bold;background:#fff4df}}
img{{width:100%;max-width:880px;display:block;break-inside:avoid}}tr{{break-inside:avoid}}@media print{{body{{margin:0;padding:0;font-size:10pt}}th,td{{padding:4px}}}}
</style><body>
<header><small>岩土工作台 {__version__}　 /　工况对比</small>
<h1>{report.title}　 /　{escape(report.summary)}</h1><b>{escape(report.info)}</b></header>
<ul>{warnings}</ul>
<h2>输入差异</h2>{table(report.changes, True) if report.changes else "<p>列出的有效输入相同。</p>"}
<h2>计算结果</h2>{table(report.results)}
<h2>测点与回放　 /　第 {report.step} 步</h2><p>{GUIDE}</p>{image}
{table(report.probes) if report.probes else "<p>本次对比未布设测点。</p>"}
<h2>全部输入</h2><p>{DATUM}</p>{table(report.inputs, True)}
<p>复算包中的 A.json 和 B.json 可从“文件 → 打开工程”分别加载，重新计算需单独安装求解器。请复核现场参数及边界条件。</p>
</body></html>"""
