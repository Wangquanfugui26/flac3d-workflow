"""Native jobs for slopes and excavations. Never execute user-supplied commands."""

from dataclasses import asdict
import json
import math
from pathlib import Path
import re
import shutil

import numpy as np

from ...core.grid import roadway_grid
from ...core.comparison import RESULT_UNITS
from ...cases import prepare
from ...core.strata import plan_for
from .strata import audit, commands, rock
from ...fields import FACES, surfaces
from .fields import EXPORT, export_case, parse_records
from .fos import run_fos
from .runner import FLAC3DRunner, SolverConfig

COUNT = 31
INTERVAL = 40
DUMP = EXPORT[EXPORT.index("fish define") : EXPORT.index("[export_fields]")]
DUMP = DUMP.replace(
    "        io.out(row)",
    """        io.out(row)
        io.out(string.build('S,%1,%2',zone.id(z),zone.stress.zz(z)))""",
)
SAMPLE = """[io.out('FRAME,' + string(global.step))]
[export_fields]
"""


def opening(p):
    nx, nz, ix, iz = roadway_grid(p)
    w, h = p["width"] // 2, p["height"] // 2
    if p["shape"] == "矩形" and p["density_level"] == 1:
        return ""
    # Map the perimeter of the inner square onto a circle. Blend back to
    # the Cartesian mesh outside twice the opening radius.
    circular = (
        f"""
        local rr = math.max(math.abs(xx),math.abs(zz))
        if rr > 0.0
            local gain = rr/math.sqrt(xx*xx+zz*zz)
            local wt = math.min(1.0,math.max(0.0,2.0-rr/{w}.0))
            xx = xx*(1.0+wt*(gain-1.0))
            zz = zz*(1.0+wt*(gain-1.0))
        endif"""
        if p["shape"] == "圆形"
        else ""
    )
    return f"""fish define map_opening
    loop foreach local g gp.list
        local xx = gp.pos.x(g)-{nx}.0
        local zz = gp.pos.z(g)-{nz}.0
        local ax = math.max(-{ix}.0,math.min({ix}.0,xx))
        local az = math.max(-{iz}.0,math.min({iz}.0,zz))
        xx = ax*{w / ix}+(xx-ax)*{(20 - w) / (nx - ix)}
        zz = az*{h / iz}+(zz-az)*{(20 - h) / (nz - iz)}{circular}
        gp.pos.x(g) = 20.0+xx
        gp.pos.z(g) = 20.0+zz
    endloop
end
[map_opening]
"""


def initial(p, plan=None):
    nx, nz, ix, iz = roadway_grid(p)
    model, props = rock(p)
    assignment = (
        commands(plan)
        if plan
        else f"""zone cmodel assign {model}
zone property young {p["young"]} poisson {p["poisson"]}{props}
zone initialize density {p["density"]}"""
    )
    return f"""model new
model large-strain off
zone create brick size {2 * nx} 2 {2 * nz} point 1 ({2 * nx},0,0) point 2 (0,2,0) point 3 (0,0,{2 * nz})
zone group 'opening' range position-x {nx - ix} {nx + ix} position-z {nz - iz} {nz + iz}
{opening(p)}{assignment}
zone gridpoint fix velocity-x range position-x 0
zone gridpoint fix velocity-x range position-x 40
zone gridpoint fix velocity-y range position-y 0
zone gridpoint fix velocity-y range position-y 2
zone gridpoint fix velocity-z range position-z 0
model gravity 9.81
zone face apply stress-normal {-p["pressure"]} range position-z 40
zone initialize-stresses ratio {p["ratio"]} overburden {-p["pressure"]}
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


def section(block, expected, mid, volume=None):
    nodes, zones, _ = parse_records(block)
    if len(zones) != expected:
        raise ValueError("网格单元记录不完整")
    if volume is not None:
        if not volume:
            outer, _ = surfaces(zones)
            volume["faces"] = np.asarray([[nodes[j][:3] for j in quad] for _, quad in outer])
            volume["ids"] = [i for i, _ in outer]
            volume["quads"] = [q for _, q in outer]
            volume["frames"] = []
            # Topology is invariant for all 31 samples and the separate end state.
            node_order = sorted(nodes)
            zone_order = sorted(zones)
            lookup = {n: i for i, n in enumerate(node_order)}
            cells = {z: i for i, z in enumerate(zone_order)}
            middle = [(i, tuple(zones[i][2][j] for j in FACES[0])) for i in zone_order]
            middle = [(i, q) for i, q in middle if all(nodes[j][1] == mid for j in q)]
            volume["node_order"] = node_order
            volume["cell_order"] = zone_order
            volume["xyz"] = np.array([nodes[i][:3] for i in node_order])
            volume["connectivity"] = {i: zones[i][2] for i in zone_order}
            volume["motion"] = {
                "zone_ids": np.array(zone_order),
                "point_ids": np.array(node_order),
                # Each XZ ring uses the same winding and starts at the paired vertex.
                "bricks": np.array(
                    [
                        [[lookup[zones[i][2][j]] for j in side] for side in (FACES[0], (2, 4, 7, 5))]
                        for i in zone_order
                    ],
                    dtype=np.int32,
                ),
                "shear": [],
                "state_bits": [],
                "disp": [],
                "szz": [],
            }
            for prefix, items in (("section", middle), ("surface", outer)):
                volume["motion"][prefix + "_faces"] = np.array(
                    [[lookup[j] for j in q] for _, q in items], dtype=np.int32
                )
                volume["motion"][prefix + "_zones"] = np.array(
                    [cells[i] for i, _ in items], dtype=np.int32
                )
        if (
            nodes.keys() != set(volume["node_order"])
            or zones.keys() != volume["connectivity"].keys()
            or any(zones[i][2] != q for i, q in volume["connectivity"].items())
        ):
            raise ValueError("单元连接关系发生变化")
        pts = np.asarray([nodes[i] for i in volume["node_order"]])
        if not np.array_equal(pts[:, :3], volume["xyz"]):
            raise ValueError("小应变模型节点坐标不一致")
        stress = {}
        for line in block.splitlines():
            if line.startswith("S,"):
                _, sid, value = line.split(",")
                if int(sid) in stress:
                    raise ValueError("重复的应力记录")
                stress[int(sid)] = float(value) / 1e6
        if stress.keys() != zones.keys() or not np.isfinite(list(stress.values())).all():
            raise ValueError("竖向应力记录不完整")
        volume["motion"]["disp"].append(pts[:, 3:])
        volume["motion"]["szz"].append([stress[i] for i in volume["cell_order"]])
        volume["motion"]["shear"].append([zones[i][0] for i in volume["cell_order"]])
        volume["motion"]["state_bits"].append([zones[i][1] for i in volume["cell_order"]])
        records = []
        for zid, quad in zip(volume["ids"], volume["quads"]):
            strain, state, _ = zones[zid]
            active = state & 3
            records.append(
                (
                    250 * sum(math.hypot(*nodes[j][3:]) for j in quad),
                    strain,
                    active + 1 if active else int(bool(state & 12)),
                    250 * sum(nodes[j][5] for j in quad),
                )
            )
        volume["frames"].append(records)
    polys, values = [], []
    for idx in sorted(zones):
        strain, state, ids = zones[idx]
        q = [nodes[ids[j]] for j in FACES[0]]
        if not all(pt[1] == mid for pt in q):
            continue
        polys.append([(pt[0], pt[2]) for pt in q])
        active = state & 3
        flag = active + 1 if active else int(bool(state & 12))
        values.append(
            (sum(math.hypot(*pt[3:]) for pt in q) * 250, strain, flag, sum(pt[5] for pt in q) * 250)
        )
    if len(polys) * 2 != expected:
        raise ValueError("厚度中剖面不完整")
    return np.array(polys), np.array(values), nodes


def frames(log, expected, mid, road, volume=None):
    chunks = re.split(r"^FRAME,(\d+)\s*$", log, flags=re.M)
    steps = np.array([int(i) for i in chunks[1::2]])
    if len(steps) != COUNT + int(road) or not np.all(np.diff(steps[:COUNT]) == INTERVAL):
        raise ValueError("回放计算步不连续")
    data = []
    for i, block in enumerate(chunks[2::2]):
        polys, values, nodes = section(block, expected, mid, volume)
        if i == 0:
            xy = polys
        elif not np.array_equal(xy, polys):
            raise ValueError("回放网格发生变化")
        data.append(values)
    return xy, np.stack(data), steps - steps[0], nodes


def run(kind, raw, root, executable, progress):
    p = prepare(kind, raw)
    plan = plan_for(p, raw)
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    (root / "inputs.json").write_text(
        json.dumps(dict(kind=kind, params=raw), indent=2), encoding="utf8"
    )
    runner = FLAC3DRunner(SolverConfig(str(executable), timeout_seconds=1200))
    volume = {}
    road = kind == "road"
    sampling = DUMP + SAMPLE + (f"model cycle {INTERVAL}\n" + SAMPLE) * (COUNT - 1)
    if road:
        progress("初始地应力平衡")
        base = execute(runner, root, "initial", initial(p, plan), True)
        if not (root / "intact.sav").is_file():
            raise RuntimeError("缺少开挖前存档")
        h = p["height"] // 2
        nx, nz, ix, iz = roadway_grid(p)
        expected = 8 * (nx * nz - ix * iz)
        records = audit(base.log_content, plan, 8 * nx * nz)
        start = """model restore 'intact'
zone gridpoint initialize displacement (0,0,0)
zone gridpoint initialize velocity (0,0,0)
zone delete range group 'opening'
"""
        progress("贯通开挖 · 采集过程并求解至平衡")
        result = execute(
            runner,
            root,
            "excavate",
            start
            + sampling
            + "model solve ratio-average 1e-5 cycles 20000\n"
            + SAMPLE
            + "model save 'excavated'\nprogram quit\n",
            True,
        )
        if not (root / "excavated.sav").is_file():
            raise RuntimeError("缺少开挖后存档")
        progress("校核顶底板位移")
        xy, values, steps, nodes = frames(result.log_content, expected, 1, True, volume)
        points = {pt[:3]: pt[5] * 1000 for pt in nodes.values()}
        roof, floor = -points[20, 1, 20 + h], points[20, 1, 20 - h]
        stats = dict(
            roof=roof,
            floor=floor,
            closure=roof + floor,
            zones=expected,
            initial_ratio=base.ratio,
            final_ratio=result.ratio,
        )
        final, values, steps = values[-1], values[:-1], steps[:-1]
    else:
        progress("重力平衡与安全系数搜索 · 通常需要数分钟")
        case = root / "case"
        stats = run_fos(asdict(p), case, executable, timeout=1200, plan=plan)
        expected = stats["zones"]
        progress("提取失稳端三维云图")
        field = export_case(case, root / "fields", executable)
        stats["contact"] = field["boundary_contact"]
        progress("独立回放 · 固定折减强度并采样")
        factor = float(raw["factor"])
        stats["factor"] = factor
        phi = math.degrees(math.atan(math.tan(math.radians(p.friction)) / factor))
        shutil.copyfile(case / "gravity/slope.sav", root / "base.sav")
        reduction = (
            commands(plan, factor)
            if plan
            else f"zone property cohesion {p.cohesion / factor} friction {phi} dilation {min(p.dilation, phi)}"
        )
        start = f"""model restore 'base'
zone gridpoint initialize displacement (0,0,0)
{reduction}
"""
        result = execute(runner, root, "replay", start + sampling + "program quit\n")
        records = audit(result.log_content, plan, expected, factor)
        xy, values, steps, _ = frames(result.log_content, expected, 2, False, volume)
        bound = execute(
            runner,
            root,
            "bound",
            "model restore 'case/sr-Unstable'\n" + DUMP + SAMPLE + "program quit\n",
        )
        mesh, final, _ = section(bound.log_content, expected, 2, volume)
        if not np.array_equal(mesh, xy):
            raise ValueError("失稳端与回放网格不匹配")
    if plan:
        motion = volume["motion"]
        labels = np.array([records[z] for z in motion["zone_ids"]])
        actual = labels[motion["section_zones"]]
        if not np.array_equal(plan.cells(xy), actual):
            raise ValueError("求解器分区与中剖面不符，请检查分界线及网格")
        stats["strata_counts"] = {l.name: int(np.sum(labels == i)) for i, l in enumerate(plan.layers)}
        np.savez_compressed(root / "strata.npz", zones=motion["zone_ids"], labels=labels)
    progress("保存剖面和计算指标")
    stats["brick_format"] = 1
    stats["result_units"] = RESULT_UNITS.copy()
    np.savez_compressed(root / "motion.npz", xyz=volume["xyz"], **volume["motion"])
    surface = np.asarray(volume["frames"], dtype=np.float32)
    np.savez_compressed(
        root / "surface.npz", faces=volume["faces"], values=surface[:-1], final=surface[-1]
    )
    np.savez_compressed(root / "section.npz", xy=xy, values=values, steps=steps, final=final)
    (root / "summary.json").write_text(json.dumps(stats, indent=2, allow_nan=False), encoding="utf8")
    return stats
