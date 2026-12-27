"""Verify three input routes map the same engineering section onto the real mesh."""

import csv
import os
import time
from pathlib import Path

import ezdxf
import pytest
from PIL import Image

from flac3d_workflow.cases import defaults, prepare
from flac3d_workflow.import_view import SectionPicker, traced
from flac3d_workflow.profiles import coordinates, points, read_csv

SOURCE = Path(__file__).resolve().parents[1] / "examples" / "surface.csv"


def test_profile_inputs():
    text = read_csv(SOURCE)
    p = prepare("profile", dict(defaults("profile"), points=text))
    assert p.height == 25 and p.width == 82
    assert p.profile == (
        (0, 12.5),
        (20, 12.5),
        (30, 19.5),
        (36, 19.5),
        (45, 28.5),
        (50, 29.5),
        (62, 37.5),
        (82, 37.5),
    )
    assert points("50,2\n35,12\n25,1") == ((25, 1), (35, 12), (50, 2))
    for bad in ("0,0", "1,2\n1,4", "0,0\n3,1\n2,2", "0,0\n20,nan", "0,0\n1,8"):
        with pytest.raises(ValueError):
            points(bad)
    with pytest.raises(ValueError):
        traced([(0, 0), (1, 0), (2, 0), (8, 0)], 10)


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Requires Tk desktop and real console")
def test_profile_console(tmp_path, monkeypatch, window):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, os.environ["FLAC3D_CONSOLE"])
    root.update()
    assert app.kind == "profile" and not app.entries["points"].get()
    app.import_file(SOURCE)
    root.update()
    raw = app.raw()
    expected = prepare("profile", raw)
    doc = ezdxf.new()
    doc.units = 4
    doc.modelspace().add_lwpolyline([(x * 1000, z * 1000) for x, z in points(raw["points"])])
    doc.saveas(tmp_path / "shape.dxf")
    picker = SectionPicker(root, tmp_path / "shape.dxf")
    root.update()
    picker.accept()
    assert picker.text == raw["points"]
    img = tmp_path / "sample.png"
    Image.new("RGB", (600, 400), "white").save(img)
    picker = SectionPicker(root, img)
    root.update()
    picker.number.set("10")
    picker.clicks = [(10, 10), (110, 10)] + [(20 + x * 10, 330 - z * 10) for x, z in expected.terrain]
    picker.draw()
    picker.accept()
    assert picker.text == coordinates(expected.terrain)
    assert prepare("profile", dict(raw, points=picker.text)) == expected
    project = tmp_path / "demo.json"
    monkeypatch.setattr("tkinter.filedialog.asksaveasfilename", lambda **kw: str(project))
    app.save_btn.invoke()
    app.new("road")
    app.open_project(project)
    assert prepare("profile", app.raw()) == expected
    app.magnify(1.25)
    app.toggle_grid()
    assert app.zoom == 1.25 and not app.grid.get()
    app.fit()
    app.go.invoke()
    deadline = time.monotonic() + 1200
    while app.busy and time.monotonic() < deadline and not errors:
        root.update()
        time.sleep(0.05)
    assert not errors and app.mode == 1, (errors, app.status["text"])
    surface = {}
    with (app.folder / "fields/nodes.csv").open() as stream:
        for item in csv.DictReader(stream):
            x, z = float(item["x_m"]), float(item["z_m"])
            surface[x] = max(surface.get(x, 0), z)
    assert all(surface[x] == pytest.approx(z) for x, z in expected.profile)
    assert app.stats["stable"] <= app.stats["factor_of_safety"] <= app.stats["unstable"]
    app.tabs[2].invoke()
    app.slider.set(30)
    root.update()
    assert "1200" in app.step["text"] and not errors
