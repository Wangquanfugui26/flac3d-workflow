"""Exercise the same Tk actions used for interactive jobs, including real console runs."""

import os
import time

import numpy as np
import pytest

from flac3d_workflow.cases import defaults, prepare

SOLVER = os.getenv("FLAC3D_CONSOLE")
live = pytest.mark.skipif(not SOLVER, reason="Set FLAC3D_CONSOLE for desktop tests")


def test_editor_units():
    spec = prepare("slope", defaults("slope"))
    assert spec.width == pytest.approx(140)
    assert spec.cohesion == 150000 and spec.young == 1e8
    assert prepare("road", defaults("road"))["pressure"] == 2e6
    for bad in ({"width": 5}, {"pressure": "nan"}, {"height": "x"}):
        with pytest.raises(ValueError):
            prepare("road", dict(defaults("road"), **bad))


@live
def test_desktop_console(tmp_path, window):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, SOLVER)
    root.update()
    for i, kind in enumerate(["slope", "road"]):
        app.examples.invoke(i)
        root.update()
        assert app.kind == kind
        app.focus_node("rock")
        root.update()
        assert app.selected == "rock"
        app.entries["density"].set("invalid")
        app.go.invoke()
        assert not app.busy and app.data is None
        app.entries["density"].set("2500")
        app.go.invoke()
        deadline = time.monotonic() + 1200
        while app.busy and time.monotonic() < deadline and not errors:
            root.update()
            time.sleep(0.04)
        assert not errors, errors
        assert app.mode == 1 and app.data is not None, app.status["text"]
        path = app.folder
        if kind == "slope":
            assert 2.45 < app.stats["factor_of_safety"] < 2.6
            assert (path / "fields/model.html").is_file()
            assert not app.stats["contact"]
            assert app.stats["zones"] == 2760
        else:
            assert app.stats["closure"] == pytest.approx(6.095, abs=0.05)
            assert (path / "excavated.sav").is_file()
        assert app.data["final"].shape == (app.stats["zones"] // 2, 4)
        assert np.array_equal(app.data["steps"], np.arange(0, 1201, 40))
        assert np.max(app.data["values"][-1, :, 0]) > 0
        assert np.max(app.data["values"][0, :, 0]) == 0
        app.tabs[2].invoke()
        for layer in app.layers:
            layer.invoke()
            root.update()
            assert len(app.canvas.find_all()) > 1000
        exercise_view(app, root)
        app.play.invoke()
        until = time.monotonic() + 0.65
        while time.monotonic() < until:
            root.update()
            time.sleep(0.02)
        assert app.slider.get() > 0
        app.play.invoke()
        app.slider.set(30)
        root.update()
        assert "1200" in app.step["text"]
        app.focus_node("rock")
        root.update()
        app.entries["density"].set("2600")
        assert app.data is None and app.mode == 0 and not app.playing
        app.load(path)
        assert app.mode == 1 and not errors, errors
    app.tabs[0].invoke()
    root.update()
    app.entries["width"].set("8")
    app.go.invoke()
    deadline = time.monotonic() + 360
    while app.busy and time.monotonic() < deadline and not errors:
        root.update()
        time.sleep(0.04)
    assert not errors and app.mode == 1, (errors, app.status["text"])
    assert app.folder != path and app.stats["zones"] == 3200 - 8 * 4 * 2
    assert app.stats["closure"] > 6.1


def exercise_view(app, root):
    from flac3d_workflow.viewport import THEMES, VIEWS
    from flac3d_workflow.core.grid import preview
    from flac3d_workflow.monitor import locate
    from types import SimpleNamespace

    assert app.volume is not None
    actual = app.data["xy"]
    expected = preview(prepare(app.kind, app.raw()))

    def ordered(q):
        c = q.mean(axis=1)
        return c[np.lexsort((c[:, 1], c[:, 0].round(3)))]

    np.testing.assert_allclose(ordered(actual), ordered(expected), atol=0.001)
    for key in VIEWS:
        app.change_view(key)
        assert app.view.get() == key
        assert len(app.canvas.find_all()) > 30
    app.colors = THEMES["白色"]
    app.pattern = "点线"
    app.ramp = "自定义"
    app.custom = ("#000000", "#11ddee", "#ffffff")
    app.mesh.set(True)
    app.set_layer(1)
    app.limits[1] = (0, 0.01)
    app.draw()
    app.probe_btn.invoke()
    root.update()
    idx = len(actual) // 2
    x, z = actual[idx].mean(axis=0)
    app.press(SimpleNamespace(x=x * app.scale + app.ox, y=app.oy - z * app.scale))
    assert locate(actual, x, z) == idx
    np.testing.assert_array_equal(app.series(), app.data["values"][:, idx])
    app.metric.current(2)
    app.graph()
    assert len(app.plot.find_all()) > 10
    app.remove_point()
    exercise_motion(app, root)
    app.probe_btn.invoke()
    app.mesh.set(False)
    app.limits.clear()
    app.ramp = "彩虹"
    root.update()


@live
@pytest.mark.parametrize("law,level", [("Drucker-Prager", "细"), ("弹性", "粗")])
def test_circle(tmp_path, window, law, level):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, SOLVER)
    app.examples.invoke(2)
    root.update()
    app.entries["density_level"].set(level)
    app.entries["law"].set(law)
    app.go.invoke()
    deadline = time.monotonic() + 400
    while app.busy and time.monotonic() < deadline and not errors:
        root.update()
        time.sleep(0.05)
    assert not errors and app.mode == 1, (errors, app.status["text"])
    assert app.stats["final_ratio"] <= 1e-5 and app.stats["closure"] > 0
    assert app.stats["zones"] == (5880 if level == "细" else 1496)
    app.show(2)
    exercise_view(app, root)


def test_legacy_platform_and_grid():
    from flac3d_workflow.core.grid import preview
    from flac3d_workflow.monitor import locate

    old = defaults("slope")
    old.pop("density_level")
    old.update(w4=6)
    spec = prepare("slope", old)
    assert spec.width == pytest.approx(106)
    assert spec.platforms == (8, 6, 6, 26)
    assert spec.profile[-1][0] == pytest.approx(106)
    for kind in ("slope", "road"):
        counts = []
        for level in ("粗", "标准", "细"):
            mesh = preview(prepare(kind, dict(defaults(kind), density_level=level)))
            counts.append(len(mesh))
            if kind == "road":
                assert locate(mesh, 20, 20) is None
            assert locate(mesh, 1, 1) is not None
        assert counts[0] < counts[1] < counts[2]
    with pytest.raises(ValueError):
        prepare("road", dict(defaults("road"), dilation=40))


@live
@pytest.mark.parametrize("level", ["粗", "细"])
def test_bench_grid_gravity(level, tmp_path):
    from dataclasses import asdict
    from flac3d_workflow.core.grid import preview
    from flac3d_workflow.solvers.flac3d.model_generator import ModelGenerator
    from flac3d_workflow.solvers.flac3d.runner import FLAC3DRunner, SolverConfig
    from flac3d_workflow.solvers.flac3d.summary import read_metrics

    p = prepare("slope", dict(defaults("slope"), density_level=level, tension=0.01, dilation=3))
    script = tmp_path / "bench.dat"
    ModelGenerator().set_params(**asdict(p)).generate().save(str(script))
    result = FLAC3DRunner(SolverConfig(SOLVER, timeout_seconds=240)).run_script(str(script))
    assert result.status == "converged" and 0 <= result.ratio <= p.converge_ratio
    assert read_metrics(result.log_content)["zones"] == len(preview(p)) * 2


def exercise_motion(app, root):
    from flac3d_workflow.motion import displaced
    from types import SimpleNamespace
    from flac3d_workflow.figures import export_figure
    from PIL import Image

    section = app.data
    motion = app.motion
    assert motion is not None
    assert motion["disp"].shape[0] == 32 and motion["szz"].shape == (32, app.stats["zones"])
    assert np.all(motion["disp"][0] == 0)
    app.set_layer(4)
    app.factor.set("1")
    app.vectors.set(True)
    app.slider.set(30)
    root.update()
    app.draw()
    q = section["nodes"]
    np.testing.assert_allclose(app.display_xy, section["xy"] + motion["disp"][30, q][:, :, [0, 2]])
    for i in (20, len(section["xy"]) - 30):
        x, z = app.display_xy[i].mean(axis=0)
        a, b = x * app.scale + app.ox, app.oy - z * app.scale
        app.press(SimpleNamespace(x=a, y=b))
        idx, item = app.hit_cell(a, b)
        assert idx == i
        app.show_cell(idx, item)
        assert str(section["ids"][idx]) in app.readout.get()
    assert len(app.probes) == 2
    app.compare.set(True)
    app.metric.current(3)
    app.graph()
    assert len(app.histories()) == 2
    records = app.histories()
    for _, i, series in records:
        np.testing.assert_allclose(series[:, 4], motion["szz"][:-1, motion["section_zones"][i]])
        np.testing.assert_allclose(series[:, 5], motion["disp"][:-1, q[i], 0].mean(axis=1) * 1000)
    app.seek(SimpleNamespace(x=app.trace[0][10]))
    assert app.slider.get() == 10
    app.factor.set("自动")
    app.draw()
    assert app.magnification > 0
    app.change_view("轴测")
    root.update()
    assert app.hits
    np.testing.assert_allclose(
        displaced(app.volume, motion, -1, 1),
        app.volume["faces"] + motion["disp"][-1, app.volume["nodes"]],
    )
    app.change_view("中剖面")
    if app.kind == "slope":
        path = app.folder / "proof.png"
        export_figure(app.capture(), path)
        with Image.open(path) as im:
            assert im.size == (2880, 1620)
            assert im.info["dpi"][0] == pytest.approx(300, abs=0.01)
    app.factor.set("原形")
    app.vectors.set(False)
    app.compare.set(False)
    app.remove_point()
    app.remove_point()
    app.slider.set(0)
    root.update()
