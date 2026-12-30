"""Dense mesh color and pick buffers must agree on every visible face."""

import json
import os
import time
from types import SimpleNamespace

import numpy as np
import pytest

from flac3d_workflow.mesh_frame import DEFAULT_EDGE, MeshFrame

desktop = pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Desktop required")


def test_shared_edges_and_occlusion():
    polys = np.array(
        [
            [[1, 1], [9, 1], [9, 9], [1, 9]],
            [[9, 1], [17, 1], [17, 9], [9, 9]],
            [[5, 5], [13, 5], [13, 13], [5, 13]],
        ],
        dtype=float,
    )
    f = MeshFrame((21, 16), polys)
    colors = ["#7a9201", "#ffe101", "#ff0033"]
    image = f.image(colors, "#123456")
    for x, y in ((0, 0), (19, 3), (20, 15)):
        assert f.at(x, y) is None
        assert image.getpixel((x, y)) == (0, 0, 0, 0)
    assert f.at(-1, 2) is None and f.at(21, 0) is None
    assert f.at(9, 2) == 2 and f.at(9, 8) == 3
    for x, y, idx in ((2, 2, 1), (12, 3, 2), (8, 7, 3)):
        assert f.at(x, y) == idx
        assert image.getpixel((x, y)) == tuple(bytes.fromhex(colors[idx - 1][1:])) + (255,)
        assert f.coords(idx) == polys[idx - 1].ravel().tolist()
    for p in ((9, 2), (9, 5), (5, 5), (1, 1)):
        assert image.getpixel(p) == (18, 52, 86, 255)
    second = f.image(["#000000"] * 3)
    assert second.getpixel((9, 2)) == tuple(bytes.fromhex(DEFAULT_EDGE[1:])) + (255,)
    assert f.at(9, 2) == 2


def test_clipping_and_large_face_numbers():
    original = np.array([[[-10, -10], [5, 0], [5, 5], [-10, 5]]], dtype=float)
    quads = np.tile(original, (1200, 1, 1))
    quads[1:-1] += 500
    quads[-1] += 3.25
    f = MeshFrame((15, 11), quads)
    image = f.image(np.array(["#432100"] * 1199 + ["#88ff66"]))
    assert f.at(6, 6) == 1200 and image.getpixel((6, 6)) == (136, 255, 102, 255)
    assert f.at(8, 8) == 1200
    assert f.at(12, 8) is None
    assert f.coords(1200) == quads[-1].ravel().tolist()


@desktop
def test_mesh_dialog_persistence(window, tmp_path, monkeypatch):
    from flac3d_workflow.desktop import Workbench
    from tkinter import ttk, colorchooser

    root, errors = window
    app = Workbench(root, tmp_path, os.getenv("FLAC3D_CONSOLE"))
    app.layer_example("fitted")
    root.update()
    app.mesh.set(True)
    app.draw()
    assert app.mesh_frame is not None
    app.appearance()
    root.update()
    panel = app.box.winfo_children()[0]
    monkeypatch.setattr(colorchooser, "askcolor", lambda *a, **k: ((255, 254, 173), "#fffead"))
    panel.grid_slaves(row=4, column=1)[0].invoke()
    next(
        c for c in panel.winfo_children() if isinstance(c, ttk.Button) and c["text"] == "确定"
    ).invoke()
    root.update()
    assert app.mesh_color == "#fffead" and not app.dirty
    assert json.loads(app.pref_path.read_text(encoding="utf8"))["mesh_color"] == "#fffead"
    app.layer_action("only", 1)
    root.update()
    assert app.mesh_frame is None
    assert app.canvas.itemcget(next(iter(app.preview_hits)), "outline") == "#fffead"
    app.layer_action("all")
    root.update()
    assert app.mesh_frame is not None
    app.form("road")
    assert app.mesh_color == "#fffead"
    assert not errors


@desktop
def test_dense_geometry_and_id_switching(window, tmp_path):
    from flac3d_workflow.desktop import Workbench
    from flac3d_workflow.examples import layered_case

    root, errors = window
    app = Workbench(root, tmp_path, os.getenv("FLAC3D_CONSOLE"))
    kind, raw = layered_case("fitted")
    app.mesh.set(True)
    app.form(kind, raw=raw)
    root.update()
    for angle in ("中剖面", "轴测", "背视 +Y"):
        app.change_view(angle)
        root.update()
        assert app.mesh_frame is not None
        assert len(app.preview_hits) == app.mesh_frame.count
        assert len(app.canvas.find_all()) < 200
        for material in (0, 1, 2):
            for slot, owner in app.preview_hits.items():
                if owner != material:
                    continue
                x, y = np.rint(np.array(app.face_coords(slot)).reshape(4, 2).mean(axis=0)).astype(int)
                if x < 180 or y < 80 or app.layer_at(x, y) != material:
                    continue
                event = SimpleNamespace(x=x, y=y)
                app.press(event)
                app.pick_cell(event)
                root.update()
                assert app.active_stratum == material and app.selected == "rock"
                break
            else:
                pytest.fail(f"Missing layer {material} in {angle}")
        app.layer_action("fit", 1)
        app.layer_action("only", 1)
        root.update()
        assert app.mesh_frame is None and set(app.preview_hits.values()) == {1}
        app.layer_action("all")
        app.fit()
    root.geometry("1120x720")
    root.update()
    assert app.mesh_frame.buffer.size == (app.canvas.winfo_width(), app.canvas.winfo_height())
    app.mesh.set(False)
    app.draw()
    assert app.mesh_frame is None
    assert not errors


@desktop
def test_native_result_picking(window, tmp_path, monkeypatch):
    from tkinter import colorchooser, ttk
    from flac3d_workflow.desktop import Workbench
    from flac3d_workflow.examples import layered_case

    root, errors = window
    app = Workbench(root, tmp_path / "网格颜色", os.environ["FLAC3D_CONSOLE"])
    kind, raw = layered_case("road")
    raw.update(width=8, height=6)
    app.grid_menu.invoke(0)
    assert app.mesh.get() and app.grid.get()
    app.form(kind, raw=raw)
    root.update()
    app.appearance()
    root.update()
    panel = app.box.winfo_children()[0]
    monkeypatch.setattr(colorchooser, "askcolor", lambda *a, **k: ((22, 32, 45), "#16202d"))
    panel.grid_slaves(row=4, column=1)[0].invoke()
    next(
        c for c in panel.winfo_children() if isinstance(c, ttk.Button) and c["text"] == "确定"
    ).invoke()
    app.layer_action("only", 2)
    app.go.invoke()
    deadline = time.monotonic() + 600
    while app.busy and not errors and time.monotonic() < deadline:
        root.update()
        time.sleep(0.05)
    root.update()
    assert app.mode == 1 and not errors, (app.status["text"], errors)
    assert app.stats["final_ratio"] <= 1e-5 and not app.hidden_layers
    folder = app.folder
    from flac3d_workflow.figures import export_figure

    figure_path = tmp_path / "边线测试.svg"
    export_figure(app.capture(), figure_path)
    assert "stroke: #16202d" in figure_path.read_text(encoding="utf8")
    for mode, angle in ((1, "中剖面"), (1, "轴测"), (2, "轴测")):
        app.show(mode)
        app.change_view(angle)
        app.set_layer(4)
        if mode == 2:
            app.slider.set(20)
            app.factor.set("自动")
        root.update()
        f = app.mesh_frame
        assert f is not None
        y, x = np.argwhere(np.asarray(f.buffer) > f.count)[0]
        assert tuple(app.canvas.tk.call(str(f.photo), "get", int(x), int(y))) == (22, 32, 45)
        fields = app.data if app.angle is None else app.volume
        for slot, idx in app.hits.items():
            x, y = np.rint(np.array(app.face_coords(slot)).reshape(4, 2).mean(axis=0)).astype(int)
            if not (
                100 < x < app.canvas.winfo_width() - 140 and 65 < y < app.canvas.winfo_height() - 80
            ):
                continue
            if app.hit_cell(x, y) != (idx, slot):
                continue
            event = SimpleNamespace(x=x, y=y)
            app.press(event)
            app.pick_cell(event)
            assert app.pin == idx and f"单元 {fields['ids'][idx]}" in app.readout.get()
            assert f"{fields['stress'][app.frame, idx]:.5g} MPa" in app.readout.get()
            app.magnify(1.15, x, y)
            assert app.pin == idx and app.hits[app.pin_item] == idx
            np.testing.assert_allclose(app.canvas.coords("highlight"), app.face_coords(app.pin_item))
            app.clear_pin()
            break
        else:
            pytest.fail("No visible cell in the mesh")
    app.mesh.set(False)
    app.draw()
    assert app.mesh_frame is None
    app.mesh.set(True)
    app.load(folder)
    root.update()
    assert app.mode == 1 and app.mesh_frame and not errors
