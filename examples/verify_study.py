"""Recalculate the published comparisons from native FoS and stability brackets, offline."""

import csv
from dataclasses import replace
from pathlib import Path

from flac3d_workflow.core.study import Design, step_change, summarize
from flac3d_workflow.examples import study_example


def reproduce():
    with Path(__file__).with_name("mesh_sensitivity.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    data = {(r["grid"], r["variant"], float(r["resolution"])): r for r in rows}
    if len(data) != 34 or len(rows) != len(data):
        raise ValueError("Expected 25 distinct inputs and 9 precision checks")
    horizontal = Design(*study_example(), layer=1)
    vertical = replace(horizontal, rows=(1, 2, 3))

    def lookup(grid, j, resolution):
        r = data[grid, j.name[3:], resolution]
        if tuple(int(r[k]) for k in ("nx", "ny", "nz")) != j.shape:
            raise ValueError("Mesh mismatch")
        rock = j.params["strata"][1]
        if float(r["c_kPa"]) != rock["cohesion"] or float(r["phi_deg"]) != rock["friction"]:
            raise ValueError("Unexpected weak layer inputs")
        record = j.record(
            dict(
                factor_of_safety=float(r["Fs"]),
                stable=float(r["stable"]),
                unstable=float(r["unstable"]),
                zones=int(r["zones"]),
                gravity_ratio=float(r["gravity_ratio"]),
            )
        )
        if record["hi"] - record["lo"] > resolution + 1e-10:
            raise ValueError("Unresolved bracket")
        return record

    def sweep(design, grids):
        records = [lookup(grids[j.mesh - 1], j, 0.01) for j in design.jobs()]
        return summarize(design, records)

    checks = []
    for variant in ("cohesion-low", "cohesion-high", "friction-low"):
        fine = {}
        for grid, design, index in (("X1", horizontal, 1), ("X2", horizontal, 2), ("Z1", vertical, 1)):
            job = next(j for j in design.jobs() if j.name == f"m{index}-{variant}")
            fine[grid] = lookup(grid, job, 0.002)
        for a, b in (("X1", "X2"), ("Z1", "X1")):
            checks.append(dict(variant=variant, pair=a + " → " + b, **step_change(fine[a], fine[b], 2)))
    return sweep(horizontal, ["X1", "X2", "X3"]), sweep(vertical, ["Z1", "X1", "Z3"]), checks


if __name__ == "__main__":
    x, z, checks = reproduce()
    for report in (x, z):
        print(report["axis"], report["status"], report["order"])
        for e in report["effects"]:
            print(f"M{e['mesh']}  {e['key']:10s}  S={e['value']:.4f}  [{e['lo']:.4f}, {e['hi']:.4f}]")
    for c in checks:
        print(
            f"{c['pair']}  {c['variant']:15s}  {c['change']:.3f}%  [{c['lo']:.3f}%, {c['hi']:.3f}%]  {c['state']}"
        )
