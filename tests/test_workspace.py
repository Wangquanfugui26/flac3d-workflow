"""Portable workspace integrity and a desktop round trip using a real FLAC3D result."""

import csv
import json
import os
from pathlib import Path
import shutil
import time
from zipfile import ZipFile

import numpy as np
import pytest

from flac3d_workflow.cases import prepare
from flac3d_workflow.workspace import read_workspace, save_workspace, validate_state


def test_reject_unknown_version_and_invalid_case_count(tmp_path):
    with pytest.raises(ValueError, match="版本"):
        validate_state({"format": "future"}, [])
    file = tmp_path / "异常.fwz"
    for count in (True, -1, 0, 3, "2"):
        with ZipFile(file, "w") as archive:
            archive.writestr("workspace.json", json.dumps({"count": count}))
        with pytest.raises(ValueError, match="工况数"):
            read_workspace(file)


def verify_surface(folder, raw):
    """Check that all edited profile vertices occur on the actual FLAC3D surface."""
    top = {}
    with (folder / "fields" / "nodes.csv").open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            x, z = float(row["x_m"]), float(row["z_m"])
            top[x] = max(top.get(x, -np.inf), z)
    for x, z in prepare("profile", raw).profile:
        nearest = min(top, key=lambda k: abs(k - x))
        assert (nearest, top[nearest]) == pytest.approx((x, z), abs=1e-6)


def verify_restore(app, root, tmp_path, monkeypatch):
    verify_surface(app.folder, app.raw())
    assert app.stats["gravity_ratio"] <= 1e-5
    assert app.stats["stable"] <= app.stats["factor_of_safety"] <= app.stats["unstable"]
    app.show(2)
    app.slider.set(13)
    app.layers[4].invoke()
    app.toggle_cut()
    app.change_view("轴测")
    root.update()
    target = tmp_path / "计算 剖面.fwz"
    assert app.save_analysis(target), app.status["text"]
    state, records, pair = read_workspace(target)
    assert pair is None and not state["probes"]
    assert "cut" in state["camera"] and state["point"] == -1
    assert records[0].stats == app.stats
    assert records[0].raw == app.raw()
    for k in ("xyz", "point_ids", "zone_ids", "disp", "bricks", "szz", "state_bits", "shear"):
        np.testing.assert_array_equal(records[0].motion[k], app.motion[k])
    original = target.read_bytes()
    with monkeypatch.context() as m:

        def interrupted(*args):
            raise OSError("interrupted")

        m.setattr("flac3d_workflow.workspace.os.replace", interrupted)
        assert not app.save_analysis(target)
    assert target.read_bytes() == original
    with pytest.raises(ValueError):
        save_workspace(target, {**state, "frame": 31}, records)
    assert target.read_bytes() == original
    expected = app.volume["stress"].copy()
    app.new("road")
    assert app.open_project(target), app.status["text"]
    root.update()
    assert app.kind == "profile" and app.mode == 2 and app.layer == 4 and app.frame == 13
    np.testing.assert_array_equal(app.volume["stress"], expected)
    app.add_point([54.2, 20.2])
    app.dirty = True  # simulate a pending edit before opening a damaged file
    before = app.volume
    bad = tmp_path / "截断.fwz"
    bad.write_bytes(original[:1000])
    assert not app.open_project(bad)
    assert app.volume is before and app.view_points == [[54.2, 20.2]] and app.dirty


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Local FLAC3D and Tk required")
def test_profile_workspace(window, tmp_path, monkeypatch):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path / "计算结果", os.environ["FLAC3D_CONSOLE"])
    source = tmp_path / "工作区 边坡.csv"
    shutil.copyfile(Path(__file__).resolve().parents[1] / "examples/terrace_profile.csv", source)
    root.update()
    app.import_file(source)
    assert app.kind == "profile" and app.dirty
    for key, value in dict(
        cohesion="118", friction="28", density_level="细", factor="3", margin="25"
    ).items():
        app.entries[key].set(value)
    root.update()
    app.go.invoke()
    deadline = time.monotonic() + 1250
    while app.busy and not errors and time.monotonic() < deadline:
        root.update()
        time.sleep(0.06)
    root.update()
    assert app.mode == 1 and app.folder and not errors, app.status["text"]
    verify_restore(app, root, tmp_path, monkeypatch)
