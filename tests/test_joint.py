"""Regression against the published two-direction benchmark and corrupt checkpoints."""

from dataclasses import replace
import json
import math
import os
from types import SimpleNamespace

import pytest

from flac3d_workflow import study
from flac3d_workflow.core.grid import mesh_size
from flac3d_workflow.core.joint import analyze_joint, joint_jobs
from flac3d_workflow.core.study import Design
from flac3d_workflow.examples import study_example


def plan():
    return Design(*study_example(), layer=1, rows=(1, 2, 3))


def test_grid_order_and_target():
    d = plan()
    jobs = joint_jobs(d)
    assert len(jobs) == len(set(j.name for j in jobs)) == 45
    assert [j.shape for j in jobs[:9]] == [(x, 2, z) for z in (8, 9, 10) for x in (19, 31, 43)]
    for j in jobs:
        for n, layer in enumerate(j.params["strata"]):
            if n == 1:
                assert layer["rows"] == int(j.name[3])
            else:
                assert layer == d.params["strata"][n]
    assert d.material(d.params)["rows"] == 2
    assert len(joint_jobs(replace(d, keys=("cohesion",)))) == 27
    assert len(joint_jobs(replace(d, keys=tuple(study.PARAMETERS)))) == 99
    for rows in ((), (1, 3), (1, 1, 2), (1, 3, 2), (1, 2, 25)):
        with pytest.raises(ValueError):
            joint_jobs(replace(d, rows=rows))


def test_reference_grid():
    d = plan()
    from examples.verify_joint import reproduce

    result = reproduce()
    rows = result["cases"]
    assert len(rows) == 45
    assert result["status"] == "超限" and result["corner_status"] == "通过"
    assert result["worst_corner"] == pytest.approx(1.56862548)
    assert result["order"] == "排序一致"
    assert all(c["rank"]["order"] == ["friction", "cohesion"] for c in result["cells"].values())
    edges = [e for s in result["sweeps"] for e in s["steps"]]
    assert len(edges) == 60
    assert [sum(e["state"] == state for e in edges) for state in ("通过", "待辨别", "超限")] == [
        32,
        21,
        7,
    ]
    assert sum(e["end"] == "X3Z3" for e in edges) == 10
    assert len({(e["start"], e["end"], e["label"]) for e in edges}) == 60
    for e in edges:
        a, b = e["start"], e["end"]
        assert (int(b[1]) - int(a[1]), int(b[3]) - int(a[3])) in ((1, 0), (0, 1))
        assert e["name"] in {j["name"] for j in rows}
    for wrong in (rows[:-1], rows[::-1]):
        with pytest.raises(ValueError):
            analyze_joint(d, wrong)


def test_joint_checkpoint(tmp_path, monkeypatch):
    path = study.make_study(tmp_path / "联合网格", replace(plan(), keys=("cohesion",)), joint=True)
    runs = []

    def solve(spec, plan, folder, exe, res, restore=False):
        if restore:
            return json.loads((folder / "fos.json").read_text(encoding="utf8"))
        folder.mkdir()
        runs.append(folder)
        report = dict(
            factor_of_safety=2,
            stable=1.999,
            unstable=2.001,
            zones=math.prod(mesh_size(spec, plan)),
            gravity_ratio=1e-6,
        )
        study.save_json(folder / "fos.json", report)
        return report

    monkeypatch.setattr(
        study, "resolve", lambda: SimpleNamespace(require=lambda _: None, study_case=solve)
    )
    assert study.run_study(path, None, stop=lambda: len(runs) >= 2, joint=True) is None
    assert not (path / "results.json").exists()
    with pytest.raises(ValueError, match="缺少结果"):
        study.run_study(path, None, review=True, joint=True)
    result = study.run_study(path, None, joint=True)
    assert len(result["cases"]) == len(runs) == 27
    assert result["order"] == "单参数"
    for f in (
        "comparison.pdf",
        "comparison.png",
        "report.md",
        "cases.csv",
        "mesh.csv",
        "sensitivity.csv",
    ):
        assert (path / f).stat().st_size > 0
    assert study.run_study(path, None, joint=True, review=True) == result
    study.save_json(path / "results.json", {})
    with pytest.raises(ValueError, match="汇总"):
        study.run_study(path, None, joint=True, review=True)
    assert len(runs) == 27


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Desktop required")
def test_joint_ui(window, tmp_path):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, os.environ["FLAC3D_CONSOLE"])
    app.examples.invoke(6)
    root.update()
    w = app.research
    w.axis.current(2)
    w.preview()
    assert len(w.jobs) == 45 and w.joint
    w.rows.set("2,1,3")
    assert not w.jobs
    w.rows.set("2,3,4")
    assert w.jobs[8].shape == (43, 2, 11)
    w.axis.current(0)
    w.preview()
    assert not w.joint and len(w.jobs) == 15
    w.close()
    assert not errors
