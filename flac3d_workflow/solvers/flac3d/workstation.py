"""Native jobs for the two desktop examples. Never execute user-supplied commands."""
from dataclasses import asdict
import json
import math
from pathlib import Path
import re
import shutil

import numpy as np

from ...cases import prepare
from ...fields import FACES
from .fields import EXPORT, export_case, parse_records
from .fos import run_fos
from .runner import FLAC3DRunner, SolverConfig

COUNT = 31
INTERVAL = 40
DUMP = EXPORT[EXPORT.index("fish define"):EXPORT.index("[export_fields]")]
SAMPLE = """[io.out('FRAME,' + string(global.step))]
[export_fields]
"""


def initial(p):
    return f"""model new
model large-strain off
zone create brick size 40 2 40 point 1 (40,0,0) point 2 (0,2,0) point 3 (0,0,40)
zone cmodel assign mohr-coulomb
zone property young {p['young']} poisson {p['poisson']} cohesion {p['cohesion']} friction {p['friction']} dilation 0 tension {p['tensile']}
zone initialize density {p['density']}
zone gridpoint fix velocity-x range position-x 0
zone gridpoint fix velocity-x range position-x 40
zone gridpoint fix velocity-y range position-y 0
zone gridpoint fix velocity-y range position-y 2
zone gridpoint fix velocity-z range position-z 0
model gravity 9.81
zone face apply stress-normal {-p['pressure']} range position-z 40
zone initialize-stresses ratio {p['ratio']} overburden {-p['pressure']}
model solve ratio-average 1e-5 cycles 20000
model save 'intact'
program quit
"""


def execute(runner, root, name, script, solve=False):
    path = root / (name + ".dat")
    path.write_text(script, encoding="ascii")
    result = runner.run_script(str(path))
    log = root / "solver.log"
    if log.exists():
        log.rename(root / (name + ".log"))
    if not result.success or (solve and result.status != "converged"):
        raise RuntimeError(f"{name} / {result.status}，请检查输出目录中的日志")
    if not result.log_content.rstrip().endswith("flac3d>program quit"):
        raise RuntimeError("控制台输出不完整")
    return result


def section(block, expected, mid):
    nodes, zones, _ = parse_records(block)
    if len(zones) != expected:
        raise ValueError("网格单元记录不完整")
    polys, values = [], []
    for idx in sorted(zones):
        strain, state, ids = zones[idx]
        q = [nodes[ids[j]] for j in FACES[0]]
        if not all(pt[1] == mid for pt in q):
            continue
        polys.append([(pt[0], pt[2]) for pt in q])
        active = state & 3
        flag = active + 1 if active else int(bool(state & 12))
        values.append((sum(math.hypot(*pt[3:]) for pt in q)*250,
                       strain, flag, sum(pt[5] for pt in q)*250))
    if len(polys) * 2 != expected:
        raise ValueError("厚度中剖面不完整")
    return np.array(polys), np.array(values), nodes


def frames(log, expected, mid, road):
    chunks = re.split(r"^FRAME,(\d+)\s*$", log, flags=re.M)
    steps = np.array([int(i) for i in chunks[1::2]])
    if len(steps) != COUNT + int(road) or not np.all(np.diff(steps[:COUNT]) == INTERVAL):
        raise ValueError("回放计算步不连续")
    data = []
    for i, block in enumerate(chunks[2::2]):
        polys, values, nodes = section(block, expected, mid)
        if i == 0:
            xy = polys
        elif not np.array_equal(xy, polys):
            raise ValueError("回放网格发生变化")
        data.append(values)
    return xy, np.stack(data), steps - steps[0], nodes


def run(kind, raw, root, executable, progress):
    p = prepare(kind, raw)
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    (root / "inputs.json").write_text(json.dumps(dict(kind=kind, params=raw), indent=2), encoding="utf8")
    runner = FLAC3DRunner(SolverConfig(str(executable), timeout_seconds=600))
    road = kind == "road"
    sampling = DUMP + SAMPLE + (f"model cycle {INTERVAL}\n" + SAMPLE) * (COUNT - 1)
    if road:
        progress("初始地应力平衡")
        base = execute(runner, root, "initial", initial(p), True)
        if not (root / "intact.sav").is_file():
            raise RuntimeError("缺少开挖前存档")
        w, h = p["width"] // 2, p["height"] // 2
        expected = 3200 - 8*w*h
        start = f"""model restore 'intact'
zone gridpoint initialize displacement (0,0,0)
zone gridpoint initialize velocity (0,0,0)
zone delete range position-x {20-w} {20+w} position-z {20-h} {20+h}
"""
        progress("贯通开挖 · 采集过程并求解至平衡")
        result = execute(runner, root, "excavate", start + sampling +
                         "model solve ratio-average 1e-5 cycles 20000\n" + SAMPLE +
                         "model save 'excavated'\nprogram quit\n", True)
        if not (root / "excavated.sav").is_file():
            raise RuntimeError("缺少开挖后存档")
        progress("校核顶底板位移")
        xy, values, steps, nodes = frames(result.log_content, expected, 1, True)
        points = {pt[:3]: pt[5]*1000 for pt in nodes.values()}
        roof, floor = -points[20, 1, 20+h], points[20, 1, 20-h]
        stats = dict(roof=roof, floor=floor, closure=roof+floor, zones=expected,
                     initial_ratio=base.ratio, final_ratio=result.ratio)
        final, values, steps = values[-1], values[:-1], steps[:-1]
    else:
        progress("重力平衡与安全系数搜索 · 通常需要数分钟")
        case = root / "case"
        stats = run_fos(asdict(p), case, executable)
        expected = stats["zones"]
        progress("提取失稳端三维云图")
        field = export_case(case, root / "fields", executable)
        stats["contact"] = field["boundary_contact"]
        progress("独立回放 · 固定折减强度并采样")
        factor = float(raw["factor"])
        stats["factor"] = factor
        phi = math.degrees(math.atan(math.tan(math.radians(p.friction))/factor))
        shutil.copyfile(case / "gravity/slope.sav", root / "base.sav")
        start = f"""model restore 'base'
zone gridpoint initialize displacement (0,0,0)
zone property cohesion {p.cohesion/factor} friction {phi}
"""
        result = execute(runner, root, "replay", start + sampling + "program quit\n")
        xy, values, steps, _ = frames(result.log_content, expected, 2, False)
        bound = execute(runner, root, "bound", "model restore 'case/sr-Unstable'\n" +
                        DUMP + SAMPLE + "program quit\n")
        mesh, final, _ = section(bound.log_content, expected, 2)
        if not np.array_equal(mesh, xy):
            raise ValueError("失稳端与回放网格不匹配")
    progress("保存剖面和计算指标")
    np.savez_compressed(root / "section.npz", xy=xy, values=values, steps=steps, final=final)
    (root / "summary.json").write_text(json.dumps(stats, indent=2, allow_nan=False), encoding="utf8")
    return stats
