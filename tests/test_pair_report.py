"""Check archived inputs, assigned strata, sample gaps and reusable exports."""

import csv
from io import StringIO
import json
import os
from pathlib import Path
import time
from zipfile import ZipFile

import numpy as np
import pytest

from flac3d_workflow.cases import defaults, prepare
from flac3d_workflow.core.comparison import Pair, Result
from flac3d_workflow.examples import layered_case
from flac3d_workflow.pair_report import PairReport, html_report


def record(name, kind="road", raw=None):
    raw = raw or defaults(kind)
    data = dict(
        steps=np.arange(0, 1201, 40),
        xy=np.array([[[0.0, 0], [1, 0], [1, 1], [0, 1]]]),
        centers=np.array([[0.5, 1.0, 0.5]]),
        values=np.zeros((31, 1, 4)),
        stress=np.arange(32)[:, None],
        nodes=np.array([[0, 1, 2, 3]]),
        ids=np.array([4]),
        material=np.array([1]),
    )
    stats = (
        dict(zones=2, brick_format=1, roof=1, floor=2, closure=3)
        if kind == "road"
        else dict(
            zones=2,
            brick_format=1,
            stable=1.80,
            unstable=1.81,
            factor_of_safety=1.81,
            factor=float(raw["factor"]),
            contact=[],
        )
    )
    return Result(
        Path(name),
        kind,
        raw,
        data,
        stats,
        dict(faces=np.array([[0.0, 0, 0], [40.0, 2, 40]])),
        dict(bricks=True, auto=(1, 1), cut_ranges={True: {}, False: {}}, disp=np.zeros((32, 4, 3))),
    )


def test_published_projects_reopen_without_input_drift():
    folder = Path(__file__).resolve().parents[1] / "examples" / "paired_cases"
    models = [json.loads((folder / (key + ".json")).read_text(encoding="utf8")) for key in "AB"]
    cases = []
    for key, model in zip("AB", models):
        prepare(model["kind"], model["params"])
        cases.append(record(key, model["kind"], model["params"]))
    report = PairReport(Pair(*cases))
    assert report.projects == models
    assert len(report.changes) == 3 and report.pair.probes == [[20.5, 22.5]]


def test_effective_inputs_and_replay_are_separate():
    a, b = record("a"), record("b")
    for c in (a, b):
        c.raw.update(law="弹性", shape="圆形")
    b.raw.update(height=14, friction=11, width="6.0", cohesion=999, pressure="2.0")
    report = PairReport(Pair(a, b))
    assert not report.changes
    assert report.step == 1200
    assert not any(r.field == "黏聚力" for r in report.inputs)
    assert all(prepare("road", p["params"])["height"] == 6 for p in report.projects)
    a, b = record("a", "slope"), record("b", "slope")
    b.raw["benches"][1]["angle"] = "41"
    b.raw["factor"] = b.stats["factor"] = 2.6
    r = PairReport(Pair(a, b), 12)
    assert [(x.group, x.field) for x in r.changes] == [
        ("台阶 2", "坡面角"),
        ("独立回放", "固定折减倍数"),
    ]
    assert any("折减倍数不同" in n for n in r.notes) and r.step == 480
    assert any(row.field == "稳定端" and row.a == 1.8 for row in r.results)
    assert any(row.field == "失稳端" and row.a == 1.81 for row in r.results)
    b.stats["factor"] = 1.2
    with pytest.raises(ValueError, match="折减倍数"):
        PairReport(Pair(a, b))


def test_profile_reference_and_ignored_layer_rows():
    a, b = record("a", "profile"), record("b", "profile")
    a.raw["points"] = "110,204\n120,210\n130,218"
    b.raw["points"] = "115,206\n125,212\n135,220"
    r = PairReport(Pair(a, b))
    origin = [(row.a, row.b) for row in r.inputs if row.group == "坐标基准"]
    assert origin == [(90, 95), (197, 199)] and any("坐标基准不同" in n for n in r.notes)
    for project in r.projects:
        assert prepare(project["kind"], project["params"]).profile == prepare("profile", a.raw).profile
    a, b = (record(name, *layered_case("fitted")) for name in "ab")
    b.raw["strata"][1]["rows"] = 4
    assert [x.field for x in PairReport(Pair(a, b)).changes] == ["第 2 层 行数"]
    for c in a, b:
        c.raw["fit_layers"] = False
    b.raw["young"] = 130
    b.raw["strata"][0]["color"] = "#abcdef"
    assert not PairReport(Pair(a, b)).changes


def test_zip_preserves_holes_and_escapes_text(tmp_path, monkeypatch):
    a, b = (record(name, *layered_case("road")) for name in "ab")
    a.raw["strata"][1].update(name="<tag>&岩", hidden="do-not-copy")
    a.raw.update(probes=[[0.2, 0.1]], source="do-not-copy")
    b.data["xy"] += 2
    r = PairReport(Pair(a, b), 1)
    assert any("缺测" in n for n in r.notes)
    assert any(x.field == "竖向应力" and x.a == 1 and x.b is None for x in r.probes)
    assert any(x.field == "面中心至查找点距离" and x.a == pytest.approx(0.5) for x in r.probes)
    out = tmp_path / "复算.zip"
    r.save(out)
    with ZipFile(out) as z:
        html = z.read("report.html").decode()
        assert "&lt;tag&gt;&amp;岩" in html and "<tag>" not in html
        assert all(b"do-not-copy" not in z.read(f) for f in z.namelist())
        rows = list(csv.DictReader(StringIO(z.read("M1.csv").decode("utf-8-sig"))))
        assert len(rows) == 62 and rows[-1]["status"] == "no_cell"
        assert rows[-1]["stress_zz_MPa"] == ""
        for letter in "AB":
            data = json.loads(z.read(letter + ".json"))
            assert data["params"]["probes"] == [[0.2, 0.1]]
            prepare(data["kind"], data["params"])
    before = out.read_bytes()

    def fail(*args):
        raise OSError("write failed")

    monkeypatch.setattr("flac3d_workflow.pair_report.write_pair_csv", fail)
    with pytest.raises(OSError):
        r.save(out)
    assert out.read_bytes() == before and list(tmp_path.iterdir()) == [out]


def check_native_report(app, root, paths, tmp_path, monkeypatch):
    app.load(paths[0])
    app.compare_result(paths[1])
    root.update()
    app.add_point([20.5, 22.5])
    app.show(2)
    app.slider.set(19)
    root.update()
    window = app.open_pair_report()
    window.top.attributes("-alpha", 0)
    root.update()
    r = window.report
    assert r.step == 760
    assert len(r.changes) == 3
    assert {x.field for x in r.changes} == {"顶部压力", "顶界 1 局部 Z", "顶界 2 局部 Z"}
    assert any("取样层" in n for n in r.notes)
    material = next(x for x in r.probes if x.field == "取样材料")
    assert "泥岩" in material.a and "顶板砂岩" in material.b
    stress = next(x for x in r.probes if x.field == "竖向应力")
    for case, number in zip(app.pair.cases, (stress.a, stress.b)):
        xyz = case.data["centers"]
        idx = np.flatnonzero(np.all(xyz == [20.5, 1, 22.5], axis=1)).item()
        zone = case.motion["section_zones"][idx]
        assert case.motion["szz"][19, zone] == number
    for j, rows in enumerate([r.changes, r.inputs, r.results, r.probes]):
        window.tabs.select(j)
        root.update()
        tree = window.trees[j]
        assert tree.winfo_ismapped() and len(tree.get_children()) == len(rows)
    for suffix in ("html", "zip"):
        target = tmp_path / ("工况报告." + suffix)
        monkeypatch.setattr(
            "flac3d_workflow.pair_report_view.filedialog.asksaveasfilename", lambda **_: str(target)
        )
        window.save(suffix)
        assert target.is_file() and "已导出" in window.status["text"], window.status["text"]
    window.top.destroy()
    app.compare_result()
    root.update()
    assert app.active_case == 0 and app.frame == 19
    assert html_report(PairReport(app.pair, app.frame)) == html_report(r)
    app.end_comparison()
    with ZipFile(target) as z:
        assert z.read("report.html") == target.with_suffix(".html").read_bytes()
        assert b"data:image/png;base64," in z.read("report.html")
        for i, letter in enumerate("AB"):
            project = tmp_path / (letter + ".json")
            project.write_bytes(z.read(project.name))
            app.open_project(project)
            root.update()
            assert app.project == project and app.mode == 0 and app.probes == [[20.5, 22.5]]
            assert float(app.entries["pressure"].get()) == [2.1, 2.3][i]
            assert app.strata[1]["roof"][0][1] == [23, 22.2][i]


@pytest.mark.skipif(not os.environ.get("FLAC3D_CONSOLE"), reason="Desktop and FLAC3D required")
def test_native_report(tmp_path, window, monkeypatch):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path / "对照分析", os.environ["FLAC3D_CONSOLE"])
    root.update()
    paths = []
    for pressure, roof in ((2.1, 23), (2.3, 22.2)):
        kind, raw = layered_case("road")
        raw.update(width=8, height=4, pressure=pressure, density_level="标准", name="矩形巷道 8×4 m")
        raw["strata"][1]["roof"] = [[0, roof], [40, roof]]
        app.form(kind, raw=raw)
        root.update()
        app.go.invoke()
        deadline = time.monotonic() + 600
        while app.busy and not errors and time.monotonic() < deadline:
            root.update()
            time.sleep(0.06)
        root.update()
        assert app.mode == 1 and not errors, (app.status["text"], errors)
        assert app.stats["final_ratio"] <= 1e-5
        paths.append(app.folder)
    check_native_report(app, root, paths, tmp_path, monkeypatch)
    assert not errors
