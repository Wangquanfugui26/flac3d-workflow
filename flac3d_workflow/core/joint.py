"""Cross three horizontal grids with three row counts of one fitted layer."""

from copy import deepcopy
from dataclasses import asdict, replace

from .study import mesh_status, summarize
from ..cases import OPTIONS


def horizontal(design, z):
    """Single-direction study at a fixed target layer row count."""
    raw = deepcopy(design.params)
    design.material(raw)["rows"] = design.rows[z - 1]
    return replace(design, params=raw, rows=())


def joint_jobs(design):
    if not design.rows or not isinstance(design.params, dict) or not design.params.get("fit_layers"):
        raise ValueError("联合网格需要贴层网格和三个目标层行数")
    design.jobs()
    sweeps = [horizontal(design, z).jobs() for z in (1, 2, 3)]
    jobs = []
    for block in range(0, len(sweeps[0]), 3):
        for z, sweep in enumerate(sweeps, 1):
            for j in sweep[block : block + 3]:
                x = j.mesh
                jobs.append(replace(j, name=f"x{x}z{z}-" + j.name[3:], mesh=3 * (z - 1) + x))
    return jobs


def analyze_joint(design, records):
    jobs = joint_jobs(design)
    if len(jobs) != len(records) or any(j.name != r["name"] for j, r in zip(jobs, records)):
        raise ValueError("联合试验尚未完成，无法给出总判定")
    index = {(r["mesh"], r["key"], r["sign"]): r for r in records}
    cells = {}
    sweeps = []
    for axis in ("X", "Z"):
        for fixed in (1, 2, 3):
            part = (
                horizontal(design, fixed)
                if axis == "X"
                else replace(
                    design,
                    params=dict(design.params, density_level=OPTIONS["density_level"][fixed - 1]),
                )
            )
            items = []
            for j in part.jobs():
                x, z = (j.mesh, fixed) if axis == "X" else (fixed, j.mesh)
                row = index[3 * (z - 1) + x, j.key, j.sign]
                items.append(dict(row, name=j.name, mesh=j.mesh))
            summary = summarize(part, items)

            def position(level):
                return f"X{level}Z{fixed}" if axis == "X" else f"X{fixed}Z{level}"

            for step in summary["steps"]:
                step["start"] = position(step["mesh"] - 1)
                step["end"] = position(step["mesh"])
                step["name"] = step["end"].lower() + "-" + step["name"][3:]
            sweeps.append(
                dict(
                    axis=axis,
                    fixed=fixed,
                    status=summary["status"],
                    order=summary["order"],
                    steps=summary["steps"],
                    drift=summary["drift"],
                )
            )
            if axis == "X":
                for x in (1, 2, 3):
                    base = index[3 * (fixed - 1) + x, "base", 0]
                    cells[f"X{x}Z{fixed}"] = dict(
                        x=x,
                        z=fixed,
                        rows=design.rows[fixed - 1],
                        base=base,
                        effects=[e for e in summary["effects"] if e["mesh"] == x],
                        rank=summary["ranks"][x - 1],
                    )
    steps = [step for s in sweeps for step in s["steps"]]
    final = [step for s in sweeps if s["fixed"] == 3 for step in s["steps"] if step["mesh"] == 3]
    ranks = [cell["rank"] for cell in cells.values()]
    order = (
        "单参数"
        if len(design.keys) == 1
        else "排序未分清"
        if any(not r["distinct"] for r in ranks)
        else "排序一致"
        if len({tuple(r["order"]) for r in ranks}) == 1
        else "排序变化"
    )
    return dict(
        design=asdict(design),
        target=design.target,
        cells=cells,
        sweeps=sweeps,
        cases=records,
        status=mesh_status(steps),
        order=order,
        corner_status=mesh_status(final),
        worst_corner=max(final, key=lambda s: s["hi"])["hi"],
    )
