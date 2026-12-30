"""Verify local coordinates, missing cells, cursor and CSV against independent mesh records."""

import csv
from io import StringIO
import os
from types import SimpleNamespace
import time

import numpy as np
import pytest

from flac3d_workflow.core.probes import locate, paired_samples, write_pair_csv


def synthetic(x0, width, zone):
    xy = np.array([[[x0, 0], [x0 + width, 0], [x0 + width, 1], [x0, 1]]], dtype=float)
    data = dict(
        xy=xy,
        steps=np.array([0, 40]),
        ids=[zone],
        values=np.ones((2, 1, 4)),
        nodes=[[0, 1, 2, 3]],
        centers=[[x0 + width / 2, 1, 0.5]],
        stress=np.array([[1], [2], [900]]),
    )
    disp = np.zeros((3, 4, 3))
    disp[1, :, 0] = [0.001, 0.002, 0.003, 0.004]
    disp[-1, :, 0] = 900
    return SimpleNamespace(data=data, motion=dict(disp=disp), road=False, stats=dict(factor=2.4))


def test_samples_use_coordinates_and_keep_missing():
    a, b = synthetic(0, 2, 32), synthetic(1, 2, 91)
    pair = SimpleNamespace(cases=(a, b), probes=[[1.75, 0.5], [0.25, 0.5], [1.75, 2]])
    for values in paired_samples(pair, 0):
        assert values[0] == 0
        np.testing.assert_allclose(values[1][:, 4:], [[1, 0], [2, 2.5]])
    assert paired_samples(pair, 1)[1] is None
    assert paired_samples(pair, 2) == (None, None)
    assert locate(b.data["xy"][:, ::-1], 1, 0) == 0
    out = StringIO()
    write_pair_csv(out, pair, 1)
    rows = list(csv.DictReader(StringIO(out.getvalue())))
    assert len(rows) == 4
    assert all(None not in r and r["replay_factor"] == "2.4" and r["x_m"] == "0.25" for r in rows)
    assert rows[2]["zone_id"] == "32" and rows[2]["disp_x_mm"] == "2.5"
    assert rows[3]["status"] == "no_cell" and all(
        rows[3][k] == "" for k in ("zone_id", "face_x_m", "disp_mm")
    )


def test_pair_chart_keeps_replay_factor_and_missing_cell():
    from flac3d_workflow.figures import PairChart

    a, b = synthetic(0, 2, 32), synthetic(1, 2, 91)
    b.stats["factor"] = 3.2
    pair = SimpleNamespace(cases=(a, b), probes=[[0.25, 0.5], [9, 9]], labels=("a", "b"))
    chart = PairChart.capture(pair, 0, 4)
    assert chart.zones == (32, None) and chart.factors == (2.4, 3.2)
    assert chart.series[1] is None and chart.number == 1
    pair.probes[0][0] = 99
    a.data["stress"][:] = 0
    assert chart.point == (0.25, 0.5)
    np.testing.assert_array_equal(chart.series[0], [1, 2])
    assert PairChart.capture(pair, 1, 4) is None


def check_history(app, root, monkeypatch, tmp_path):
    """Check every saved sample against the raw displacement and cell arrays."""
    from flac3d_workflow.figures import figure, export_figure

    app.probe_btn.invoke()
    root.update()
    assert app.picking and app.pair_hint.winfo_ismapped()
    assert not app.multiple.winfo_ismapped()
    assert app.active_case == 1 and app.angle is None
    original = [c.raw.get("probes", [])[:] for c in app.pair.cases]

    def click(x, z):
        app.press(SimpleNamespace(x=app.ox + x * app.scale, y=app.oy - z * app.scale))
        root.update()

    click(20, 20)
    assert not app.view_points and "没有实体单元" in app.status["text"]
    click(20.3, 24.4)
    assert len(app.view_points) == 1 and set(app.trace_values) == {0, 1}
    target = app.view_points[0].copy()
    path = tmp_path / "回放.csv"
    monkeypatch.setattr("flac3d_workflow.monitor.filedialog.asksaveasfilename", lambda **_: str(path))

    def export():
        app.export_history()
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 62
        assert [int(r["step"]) for r in rows[::2]] == list(range(0, 1201, 40))
        assert [r["case"] for r in rows] == ["A", "B"] * 31
        assert all(None not in r and r["replay_factor"] == "" for r in rows)
        return rows

    rows = export()
    centers = []
    for i, case in enumerate(app.pair.cases):
        subset = rows[i::2]
        assert all([float(r[k]) for k in ("x_m", "z_m")] == target for r in subset)
        m = case.motion
        zone = int(subset[0]["zone_id"])
        slot = np.flatnonzero(m["zone_ids"] == zone).item()
        face = m["bricks"][slot, 0]
        xyz = m["xyz"][face]
        centers.append(xyz.mean(axis=0))
        np.testing.assert_allclose(
            centers[-1], [float(subset[0]["face_" + axis + "_m"]) for axis in "xyz"]
        )
        assert xyz[:, 1].min() == xyz[:, 1].max() == 1
        assert locate(xyz[:, [0, 2]][None], *target) == 0
        u = m["disp"][:-1, face] * 1000
        expected = [
            np.linalg.norm(u, axis=2).mean(axis=1),
            u[:, :, 2].mean(axis=1),
            m["shear"][:-1, slot],
            m["szz"][:-1, slot],
            u[:, :, 0].mean(axis=1),
        ]
        for k, (name, want) in enumerate(
            zip(("disp_mm", "disp_z_mm", "shear_increment", "stress_zz_MPa", "disp_x_mm"), expected)
        ):
            app.metric.current(k)
            app.metric.event_generate("<<ComboboxSelected>>")
            root.update()
            np.testing.assert_allclose(app.trace_values[i], want, atol=1e-9)
            np.testing.assert_allclose([float(r[name]) for r in subset], want, atol=1e-9)
    assert not np.allclose(*centers)
    app.metric.current(1)
    app.graph()
    app.seek(SimpleNamespace(x=app.trace[0][19]))
    root.update()
    assert app.frame == 19 and app.mode == 2
    before = app.trace_values.copy()
    spec = app.capture()
    fig = figure(spec, 100, spec.frame, chart=True)
    assert len(fig.axes[0].lines) == 2
    for i, line in enumerate(fig.axes[0].lines):
        np.testing.assert_array_equal(line.get_ydata(), before[i])
        np.testing.assert_array_equal(line.get_xdata(), app.data["steps"])
    fig.clear()
    app.compare_result()
    root.update()
    assert app.active_case == 0 and app.view_points[0] == target and app.frame == 19
    for i in (0, 1):
        np.testing.assert_array_equal(app.trace_values[i], before[i])
    app.compare_result()
    root.update()
    click(22.6, 22.6)
    assert len(app.view_points) == 2 and set(app.trace_values) == {1}
    assert any(
        "无对应单元" in app.plot.itemcget(t, "text")
        for t in app.plot.find_all()
        if app.plot.type(t) == "text"
    )
    app.compare_result()
    root.update()
    assert app.point.current() == 1 and app.series() is None and len(app.histories(True)) == 1
    assert set(app.trace_values) == {1}
    spec = app.capture()
    assert spec.pair_chart.zones[0] is None
    fig = figure(spec, 100, spec.frame, chart=True)
    assert len(fig.axes[0].lines) == 1 and any("无对应单元" in t.get_text() for t in fig.texts)
    fig.clear()
    target = tmp_path / "缺测.svg"
    export_figure(spec, target, chart=True)
    assert target.stat().st_size > 1000
    rows = export()
    assert all(r["status"] == "no_cell" and r["zone_id"] == r["disp_mm"] == "" for r in rows[::2])
    assert all(r["status"] == "ok" and r["zone_id"] for r in rows[1::2])
    app.point.current(0)
    app.compare_result()
    root.update()
    assert app.point.current() == 0 and set(app.trace_values) == {0, 1}
    app.remove_point()
    assert len(app.view_points) == 1
    assert [c.raw.get("probes", []) for c in app.pair.cases] == original
    app.end_comparison()
    root.update()
    assert app.view_points == original[1] and app.trace is None and app.multiple.winfo_ismapped()


@pytest.mark.skipif(not os.environ.get("FLAC3D_CONSOLE"), reason="Desktop and FLAC3D required")
def test_pair_probes_native(window, tmp_path, monkeypatch):
    from flac3d_workflow.desktop import Workbench
    from flac3d_workflow.examples import layered_case

    root, errors = window
    app = Workbench(root, tmp_path / "巷道测点", os.environ["FLAC3D_CONSOLE"])
    root.update()
    paths = []
    for shape in ("矩形", "圆形"):
        kind, raw = layered_case("road")
        raw.update(shape=shape, width=6, height=6, density_level="标准", name=f"{shape}巷道 · 6 m")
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
    app.load(paths[0])
    app.compare_result(paths[1])
    root.update()
    check_history(app, root, monkeypatch, tmp_path)
    assert not errors
