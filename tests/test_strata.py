import json
import os
import time
from types import SimpleNamespace

import numpy as np
import pytest

from flac3d_workflow.cases import defaults, prepare
from flac3d_workflow.core.grid import extrude, mesh_size, preview
from flac3d_workflow.core.strata import checked_line, plan_for
from flac3d_workflow.examples import layered_case
from flac3d_workflow.geology import split_layers
from flac3d_workflow.solvers.flac3d.strata import audit, commands, reduced


@pytest.mark.parametrize(
    "key,counts",
    [
        ("weak", [698, 98, 436]),
        ("fitted", [528, 264, 616]),
        ("weathered", [770, 188, 138, 136]),
        ("road", [1280, 512, 560, 800]),
    ],
)
def test_layer_maps(key, counts):
    kind, raw = layered_case(key)
    p = prepare(kind, raw)
    plan = plan_for(p, raw)
    cells = preview(p, plan)
    ids = plan.cells(cells)
    assert (np.bincount(ids) * 2).tolist() == counts
    faces, owners = extrude(cells, 2, owners=True)
    assert len(faces) == len(owners)
    assert np.array_equal(owners[: len(cells)], np.arange(len(cells)))
    if plan.fitted:
        assert mesh_size(p, plan) == (44, 2, 16)
        mid = cells[ids == 1]
        assert np.allclose(mid[:, 3, 1] - mid[:, 0, 1], 1)
        assert np.allclose(mid[:44, 0, 1], 7 + mid[:44, 0, 0] * 39 / 140)


def test_insert_and_conversion():
    raw = defaults("slope")
    items, i = split_layers(raw, [[[140, 14], [0, 10]], [[0, 4], [90, 5]]])
    assert i == 0 and len(items) == 3 and not items[-1]["roof"]
    items[0].update(name="地层 'ABC'", cohesion=30, young=70)
    raw.update(strata=items)
    plan = plan_for(prepare("slope", raw), raw)
    assert plan.layers[0].rock["cohesion"] == 30000
    assert plan.layers[0].rock["young"] == 70e6
    assert reduced(plan.layers[0].rock, 2)["cohesion"] == 15000
    script = commands(plan)
    assert "ABC" not in script and "'Strata'" in script
    assert plan.classify(np.array([0.0, 90.0]), np.array([4.0, 4.0])).tolist() == [1, 0]


@pytest.mark.parametrize(
    "bad",
    [
        dict(roof=[[0, 4], [30, 40], [140, 3]]),
        dict(roof=[[0, -4], [100, -4]]),
        dict(roof=[[0, 0], [140, 70]]),
        dict(law="弹性"),
        dict(name="上盘岩体"),
        dict(density="nan"),
        dict(tension=9),
        dict(rows=0),
        dict(color="red"),
        dict(dilation=35),
    ],
)
def test_invalid_input(bad):
    kind, raw = layered_case("fitted")
    raw["strata"][0].update(bad)
    with pytest.raises(ValueError):
        prepare(kind, raw)


@pytest.mark.parametrize("bad", [[], [[0, 1], [0, 2]], [[0, 1], [2, 2], [1, 3]], [[0, 1], [2, "nan"]]])
def test_bad_line(bad):
    with pytest.raises(ValueError):
        checked_line(bad)


def test_missing_or_wrong_zone():
    kind, raw = layered_case("weak")
    plan = plan_for(prepare(kind, raw), raw)
    for log in ("", "MAT,1,M00,mohr-coulomb,1,2,3,4,5,6,7", "MAT,1,M05,elastic,1000,1,2"):
        with pytest.raises(ValueError):
            audit(log, plan, 1232)


live = pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Local FLAC3D and Tk required")


@live
def test_workbench_layers(window, tmp_path, monkeypatch):
    import ezdxf
    import tkinter as tk
    from tkinter import filedialog, ttk
    from flac3d_workflow.desktop import Workbench

    win, errors = window
    app = Workbench(win, tmp_path, os.getenv("FLAC3D_CONSOLE"))
    app.examples.invoke(2)
    app.focus_node("rock")
    win.update()
    app.start_line()

    def pointer(x, z):
        return SimpleNamespace(x=round(app.ox + x * app.scale), y=round(app.oy - z * app.scale))

    for x in [0, 40]:
        e = pointer(x, 9)
        app.press(e)
        app.pick_cell(e)
    app.finish_line()
    assert len(app.strata) == 2
    win.update()
    app.press(pointer(0, 9))
    app.spin(pointer(0, 11))
    app.pick_cell(pointer(0, 11))
    assert app.strata[0]["roof"][0][1] == pytest.approx(11, abs=0.2)
    app.layer_history()
    assert app.strata[0]["roof"][0][1] == pytest.approx(9, abs=0.2)
    app.layer_history(True)
    assert app.strata[0]["roof"][0][1] == pytest.approx(11, abs=0.2)
    doc = ezdxf.new()
    doc.units = 4
    for z in [17000, 26000]:
        doc.modelspace().add_line((40000, z), (0, z))
    path = tmp_path / "test.dxf"
    doc.saveas(path)
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **kwargs: str(path))

    def dialog():
        win.update()
        return (
            next(w for w in win.winfo_children() if isinstance(w, tk.Toplevel))
            .winfo_children()[0]
            .winfo_children()
        )

    def click(widgets, text):
        next(w for w in widgets if isinstance(w, ttk.Button) and w["text"] == text).invoke()
        win.update()

    app.import_lines()
    items = dialog()
    next(w for w in items if isinstance(w, tk.Listbox)).selection_set(0, "end")
    click(items, "导入所选分界线")
    assert len(app.strata) == 4
    assert app.strata[1]["roof"] == [[0, 17], [40, 17]]
    app.edit_stratum()
    items = dialog()
    field = next(w for w in items if w.grid_info()["row"] == 4 and w.grid_info()["column"] == 1)
    field.delete(0, "end")
    field.insert(0, "3200")
    click(items, "存入库")
    field.delete(0, "end")
    field.insert(0, "5100")
    combo = next(w for w in items if isinstance(w, ttk.Combobox))
    combo.current(0)
    combo.event_generate("<<ComboboxSelected>>")
    win.update()
    assert field.get() == "3200"
    click(items, "应用")
    assert float(app.strata[2]["young"]) == 3200
    assert (tmp_path / "materials.json").exists()
    saved = tmp_path / "layers.json"
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kwargs: str(saved))
    assert app.save()
    app.new("slope")
    app.open_project(saved)
    win.update()
    assert app.raw()["strata"] == json.loads(saved.read_text(encoding="utf8"))["params"]["strata"]
    assert app.kind == "road"
    app.open_3d()
    win.update()
    assert set(app.face_layers) == set(range(4))
    app.open_3d()
    app.go.invoke()
    deadline = time.monotonic() + 1200
    while app.busy and time.monotonic() < deadline and not errors:
        win.update()
        time.sleep(0.04)
    assert not errors, errors
    assert app.mode == 1 and app.data is not None, app.status["text"]
    assert len(app.stats["strata_counts"]) == 4
    app.show_cell(0, None)
    assert app.strata[app.data["material"][0]]["name"] in app.readout.get()
    app.open_3d()
    app.show(2)
    app.slider.set(15)
    win.update()
    app.show_cell(0, None)
    assert app.strata[app.volume["material"][0]]["name"] in app.readout.get()
    assert np.isfinite(app.stats["closure"])
