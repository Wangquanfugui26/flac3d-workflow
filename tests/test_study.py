"""Numerical invariants, persistence, error handling and optional native verification."""

from copy import deepcopy
from dataclasses import replace
import json
import math
import os
import time
from types import SimpleNamespace

import pytest

from flac3d_workflow import study
from flac3d_workflow.core.study import Design, central, step_change, summarize
from flac3d_workflow.core.grid import mesh_size
from flac3d_workflow.cases import defaults
from flac3d_workflow.examples import study_example, layered_case


def plan():
    return Design(*study_example(), layer=1)


def result(f, delta=0.001):
    return dict(fs=f, lo=f - delta, hi=f + delta)


def synthetic(design, uncertain=False, swap=False):
    out = []
    for j in design.jobs():
        high = (j.key == "friction") != (j.mesh == 2 and swap)
        scale = 0.04 if high else 0.01
        row = result(2 + j.sign * scale, 0.019 if uncertain else 0.0005)
        out.append(dict(row, name=j.name, mesh=j.mesh, key=j.key, sign=j.sign, label=j.label))
    return out


def test_independent_crossed_inputs():
    d = plan()
    original = deepcopy(d.params)
    jobs = d.jobs()
    assert len(jobs) == 15 and len({j.name for j in jobs}) == 15
    assert [j.shape for j in jobs[:3]] == [(19, 2, 9), (31, 2, 9), (43, 2, 9)]
    assert jobs[3].value == 67.5
    assert jobs[-1].value == 24.2
    for j in jobs:
        copied = deepcopy(j.params)
        if j.sign:
            copied["strata"][1][j.key] = original["strata"][1][j.key]
        copied["density_level"] = original["density_level"]
        assert copied == original
    jobs[0].params["strata"][1]["cohesion"] = 100
    assert d.params == original
    assert jobs[1].params["strata"][1]["cohesion"] == 75


def test_vertical_sweep():
    d = replace(plan(), rows=(1, 2, 3))
    jobs = d.jobs()
    assert [j.shape for j in jobs[:3]] == [(19, 2, 8), (19, 2, 9), (19, 2, 10)]
    assert len([j for j in jobs if j.mesh == 2]) == 5
    assert [j.params for j in jobs if j.mesh == 2] == [j.params for j in plan().jobs() if j.mesh == 1]


def test_general_sweep():
    d = Design("slope", defaults("slope"), keys=("poisson", "density", "young"))
    assert len(d.jobs()) == 21
    assert d.target == "均质材料"
    assert d.jobs()[3].value == 0.225
    assert len(Design(*layered_case("weathered")).jobs()) == 15
    with pytest.raises(ValueError):
        Design(*layered_case("road")).jobs()
    with pytest.raises(ValueError):
        replace(d, rows=(1, 2, 3)).jobs()


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(rows=[1, 1, 3]),
        dict(rows=[0, 2, 3]),
        dict(rows=[1, 2, 25]),
        dict(keys=[]),
        dict(keys=["bogus"]),
        dict(keys=["young", "young"]),
        dict(percent=0),
        dict(percent=float("inf")),
        dict(layer=-1),
        dict(layer=3),
        dict(tolerance=float("nan")),
        dict(resolution=0.9),
    ],
)
def test_bad_inputs(kwargs):
    with pytest.raises(ValueError):
        replace(plan(), **kwargs).jobs()


def test_all_perturbations_preflight(tmp_path):
    d = plan()
    d.params["strata"][1]["friction"] = 59
    with pytest.raises(ValueError, match="内摩擦角"):
        study.make_study(tmp_path / "invalid", d)
    assert not (tmp_path / "invalid").exists()


def test_interval_arithmetic():
    c = central(result(2), result(1.8), result(2.2), 10)
    assert c["value"] == pytest.approx(1)
    assert c["lo"] == pytest.approx(0.398 / (0.2 * 2.001))
    assert c["hi"] == pytest.approx(0.402 / (0.2 * 1.999))
    assert central(result(2), result(2.1), result(1.9), 10)["direction"] == "负"
    assert central(result(2), result(2), result(2.001), 10)["direction"] == "待辨别"
    assert step_change(result(2), result(2.04), 2)["state"] == "待辨别"
    assert step_change(result(2), result(2.1), 2)["state"] == "超限"
    assert step_change(result(2), result(2), 2)["lo"] == 0


def test_do_not_claim_stability_on_point_estimates():
    d = plan()
    report = summarize(d, synthetic(d))
    assert report["status"] == "通过" and report["order"] == "排序一致"
    assert report["drift"][0]["spread"] == 0
    assert summarize(d, synthetic(d, uncertain=True))["order"] == "排序未分清"
    swap = summarize(d, synthetic(d, swap=True))
    assert swap["order"] == "排序变化"
    assert all(row["lo"] > 0 for row in swap["drift"])
    bad = synthetic(d)
    bad[3].update(result(1.75))
    assert summarize(d, bad)["status"] == "超限"
    with pytest.raises(ValueError):
        summarize(d, bad[:-1])
    with pytest.raises(ValueError):
        summarize(d, bad[::-1])


def test_pause_and_resume(tmp_path, monkeypatch):
    path = study.make_study(tmp_path / "batch", plan())
    submitted = []

    def execute(spec, plan, folder, exe, res, restore=False):
        if restore:
            return json.loads((folder / "fos.json").read_text(encoding="utf8"))
        submitted.append(folder)
        folder.mkdir()
        if len(submitted) == 2:
            raise RuntimeError("test failure")
        report = dict(
            factor_of_safety=2.0,
            stable=1.999,
            unstable=2.001,
            zones=math.prod(mesh_size(spec, plan)),
            gravity_ratio=1e-6,
        )
        study.save_json(folder / "fos.json", report)
        return report

    monkeypatch.setattr(
        study, "resolve", lambda: SimpleNamespace(require=lambda _: None, study_case=execute)
    )
    from flac3d_workflow import study_report

    monkeypatch.setattr(study_report, "export_report", lambda *a: None)
    assert study.run_study(path, None, stop=lambda: bool(submitted)) is None
    assert not (path / "results.json").exists()
    with pytest.raises(RuntimeError, match="test failure"):
        study.run_study(path, None)
    assert not (path / "m2-base").exists()
    assert (path / "m1-base/project.json").is_file()
    report = study.run_study(path, None)
    assert len(report["cases"]) == 15 and len(submitted) == 16
    assert len((path / "cases.csv").read_text(encoding="utf-8-sig").splitlines()) == 16
    assert "网格" in study_report.markdown(report)
    study.run_study(path, None)
    assert len(submitted) == 16
    assert study.run_study(path, None, review=True) == report
    (path / "results.json").write_text("{}", encoding="utf8")
    with pytest.raises(ValueError):
        study.run_study(path, None, review=True)
    (path / "m1-base/project.json").write_text("{}", encoding="utf8")
    with pytest.raises(RuntimeError, match="输入不一致"):
        study.run_study(path, None)


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Tk and FLAC3D required")
def test_study_window(window, tmp_path):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, os.environ["FLAC3D_CONSOLE"])
    app.examples.invoke(6)
    root.update()
    s = app.research
    assert s.target.current() == 1 and len(s.jobs) == 15
    s.percent.set("60")
    assert not s.jobs
    s.percent.set("10")
    s.axis.current(1)
    s.preview()
    assert [j.shape[-1] for j in s.jobs[:3]] == [8, 9, 10]
    s.close()
    assert not errors


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="FLAC3D required")
def test_native_checkpoint(window, tmp_path):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, os.environ["FLAC3D_CONSOLE"])
    app.examples.invoke(6)
    root.update()
    s = app.research
    s.start_button.invoke()
    end = time.monotonic() + 1900
    while s.running and not errors and time.monotonic() < end:
        root.update()
        if s.active and not s.halt.is_set():
            s.pause.invoke()
        time.sleep(0.06)
    assert s.done == 1 and not errors, s.status["text"]
    folder = s.folder
    s.close()
    d = study.load_design(folder)
    job = d.jobs()[0]
    solver = study.resolve()
    row, old = study.solve_job(solver, folder, d, job, None)
    assert old and row["fs"] == pytest.approx(2.05469, abs=0.02)
    assert not (folder / "results.json").exists()
    path = folder / job.name / "solver.log"
    path.write_text(
        path.read_text(encoding="utf8").replace("workflow_fos=2.", "workflow_fos=3."), encoding="utf8"
    )
    with pytest.raises(ValueError):
        study.solve_job(solver, folder, d, job, None)


def test_refinement_plan_shares_middle_mesh():
    d = plan()
    report = summarize(d, synthetic(d))
    assert not study.refinement_plan(d, report)[1]
    report["steps"][0]["state"] = "待辨别"
    report["steps"][1]["state"] = "待辨别"
    precision, jobs, links = study.refinement_plan(d, report)
    assert precision.resolution == 0.002
    assert len(jobs) == 3 and len(links) == 2
    assert [j.name for j in jobs] == ["m1-base", "m2-base", "m3-base"]
    assert not study.refinement_plan(replace(d, resolution=0.001), report)[1]


def test_benchmark_dataset():
    from pathlib import Path
    import runpy

    script = Path(__file__).parents[1] / "examples" / "verify_study.py"
    x, z, checks = runpy.run_path(str(script))["reproduce"]()
    assert x["order"] == z["order"] == "排序一致"
    assert x["status"] == "超限" and z["status"] == "待辨别"
    assert all(r["order"] == ["friction", "cohesion"] for r in x["ranks"] + z["ranks"])
    assert sum(s["state"] == "待辨别" for s in x["steps"] + z["steps"]) == len(checks) == 6
    assert [r["state"] for r in checks] == ["超限", "通过"] * 3
    for result in (x, z):
        d = Design(**result["design"])
        fine, jobs, pairs = study.refinement_plan(d, result)
        assert fine.resolution == 0.002 and len(jobs) == 6 and len(pairs) == 3


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="FLAC3D required")
def test_console_chinese_paths(tmp_path):
    from flac3d_workflow.runner import FLAC3DRunner,SolverConfig
    folder=tmp_path/"测试 计算目录"
    folder.mkdir()
    runner=FLAC3DRunner(SolverConfig(os.environ["FLAC3D_CONSOLE"],timeout_seconds=30))
    save=folder/"建模.dat"
    save.write_text("model new\nzone create brick size 2 2 2\nmodel save 'sample'\nprogram quit\n",encoding="ascii")
    assert runner.run_script(str(save)).success and (folder/"sample.sav").exists()
    restore=folder/"check.dat"
    restore.write_text("model restore 'sample'\n[io.out('restored_zones='+string(zone.num))]\nprogram quit\n",encoding="ascii")
    result=runner.run_script(str(restore))
    assert result.success and "restored_zones=8" in result.log_content.splitlines()
    assert not list(folder.glob("fw-*"))
