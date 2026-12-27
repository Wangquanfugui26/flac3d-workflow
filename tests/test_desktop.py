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
    assert spec.width == pytest.approx(106)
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
        app.home("samples")
        app.switch[i].invoke()
        assert app.kind == kind
        assert app.stage_id == 0
        app.go.invoke()
        assert app.stage_id == 1
        app.entries["density"].set("invalid")
        app.go.invoke()
        assert not app.busy and app.data is None
        assert app.stage_id == 1
        app.entries["density"].set("2500")
        app.go.invoke()
        assert app.stage_id == 2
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
            assert app.stats["contact"]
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
        app.go.invoke()
        app.entries["density"].set("2600")
        assert app.data is None and app.mode == 0 and not app.playing
        app.load(path)
        assert app.mode == 1 and not errors, errors
    app.go.invoke()
    app.entries["width"].set("8")
    app.go.invoke()
    app.go.invoke()
    app.go.invoke()
    deadline = time.monotonic() + 180
    while app.busy and time.monotonic() < deadline and not errors:
        root.update()
        time.sleep(0.04)
    assert not errors and app.mode == 1, (errors, app.status["text"])
    assert app.folder != path and app.stats["zones"] == 3200 - 8 * 4 * 2
    assert app.stats["closure"] > 6.1
