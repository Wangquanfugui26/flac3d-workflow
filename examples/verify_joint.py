"""Recompute the 3 by 3 mesh checks from the published FLAC3D brackets."""

from collections import Counter
import csv
from pathlib import Path

from flac3d_workflow.core.joint import joint_jobs, analyze_joint
from flac3d_workflow.core.study import Design
from flac3d_workflow.examples import study_example


def reproduce():
    design = Design(*study_example(), layer=1, rows=(1, 2, 3))
    jobs = joint_jobs(design)
    with Path(__file__).with_name("joint_grid.csv").open(encoding="utf-8-sig", newline="") as f:
        data = list(csv.DictReader(f))
    if len(jobs) != len(data):
        raise ValueError("Incomplete matrix")
    rows = []
    for j, r in zip(jobs, data):
        if (
            r["case"] != j.name
            or int(r["mesh"]) != j.mesh
            or r["parameter"] != j.key
            or int(r["sign"]) != j.sign
            or j.value != (float(r["input"]) if r["input"] else None)
            or tuple(int(r[k]) for k in ("nx", "ny", "nz")) != j.shape
        ):
            raise ValueError(f"Unexpected input for {j.name}")
        row = j.record(
            dict(
                factor_of_safety=float(r["Fs"]),
                stable=float(r["stable"]),
                unstable=float(r["unstable"]),
                gravity_ratio=float(r["gravity_ratio"]),
                zones=int(r["zones"]),
            )
        )
        if row["hi"] - row["lo"] > design.resolution + 1e-10:
            raise ValueError(f"Unresolved bracket for {j.name}")
        rows.append(row)
    return analyze_joint(design, rows)


if __name__ == "__main__":
    result = reproduce()
    for name, cell in result["cells"].items():
        values = "  ".join(f"S({e['key']})={e['value']:.4f}" for e in cell["effects"])
        print(f"{name}  Fs={cell['base']['fs']:.5f}  {values}")
    print("全部相邻对照", dict(Counter(e["state"] for s in result["sweeps"] for e in s["steps"])))
    print(
        f"加密到 X3Z3 的两条路径  {result['corner_status']}  最大变化上界 {result['worst_corner']:.3f}%"
    )
