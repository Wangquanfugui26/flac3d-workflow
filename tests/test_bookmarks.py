import json
import os
import time

import numpy as np
import pytest

from flac3d_workflow.bookmarks import validate, read_views, zoom_at


def test_scaling_with_legend():
    center = (400 - 115 / 2, 250)
    point = (451, 127)
    pan = (13, -19)
    p = zoom_at(pan, 1, 3, center, point)
    for m, n, o, q, r in zip(center, point, pan, p, zoom_at(p, 3, 1, center, point)):
        assert n - m - q == pytest.approx(3 * (n - m - o))
        assert r == pytest.approx(o)
    assert zoom_at(pan, 1, 2, center, (None, None)) == list(pan)


def test_bookmark_limits(tmp_path):
    path = tmp_path / "views.json"
    assert read_views(path) == {}
    v = dict(angle=[3, 20], zoom=2, offset=[0.01, -2])
    path.write_text(json.dumps({"A": v}), encoding="utf8")
    assert read_views(path) == {"A": v}
    assert validate({"B": dict(v, angle=None)})
    for arg in (
        dict(angle=[1, 2, 3]),
        dict(angle=[0, 91]),
        dict(zoom=float("nan")),
        dict(zoom=False),
        dict(offset=[1, float("inf")]),
        dict(offset=None),
    ):
        with pytest.raises(ValueError):
            validate({"bad": {**v, **arg}})


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Desktop required")
def test_camera_reopen(window, tmp_path, monkeypatch):
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, os.environ["FLAC3D_CONSOLE"])
    app.new("road")
    root.update()
    app.magnify(1.6, 200, 250)
    pan = app.pan.copy()
    app.save_camera("正面")
    app.open_3d()
    app.angle = (15, 29)
    app.magnify(2, 340, 180)
    app.save_camera("三维")
    app.list_views()
    app.saved_menu.invoke(0)
    assert app.angle is None and app.pan == pytest.approx(pan)
    app.saved_menu.invoke(1)
    assert app.angle == (15, 29) and app.zoom == 2
    monkeypatch.setattr("flac3d_workflow.bookmarks.messagebox.askyesno", lambda *a, **k: True)
    app.remove_camera("三维")
    assert list(read_views(app.views_path)) == ["正面"]
    app.views_path.write_text("bad", encoding="utf8")
    app.save_camera("test")
    assert app.views_path.read_text(encoding="utf8") == "bad"
    assert not errors


def test_cut_record_limits(tmp_path):
    from flac3d_workflow.bookmarks import cut_description, same_bounds

    box = [[-1, 2, -3], [6, 6, 3]]
    cut = dict(axis="Y", percent=25, keep_high=False, bounds=box)
    view = dict(angle=[172, 19], zoom=2, offset=[0, 1.4])
    path = tmp_path / "views.json"
    both = {"old": view, "new": dict(view, cut=cut)}
    path.write_text(json.dumps(both), encoding="utf8")
    assert read_views(path) == both
    assert cut_description(cut) == "Y = 3.000 m   25%   保留 −Y"
    assert cut_description(dict(cut, axis="X")) == "X = 0.750 m   25%   保留 −X"
    assert cut_description(dict(cut, axis="Z")) == "Z = -1.500 m   25%   保留 −Z"
    assert same_bounds(box, [[-1, 2, -3], [6, 6, 3 + 1e-9]])
    assert not same_bounds(box, [[-1, 0, -3], [6, 4, 3]])
    for invalid in (
        None,
        {},
        dict(cut, axis="A"),
        dict(cut, percent=0),
        dict(cut, percent=100),
        dict(cut, percent=True),
        dict(cut, percent=1.5),
        dict(cut, keep_high=0),
        dict(cut, bounds=[[1, 2], [2, 3]]),
        dict(cut, bounds=box[::-1]),
        dict(cut, bounds=[box[0], [6, 6, float("nan")]]),
    ):
        with pytest.raises(ValueError):
            validate({"bad": dict(view, cut=invalid)})
    with pytest.raises(ValueError):
        validate({"bad": dict(view, cut=cut, angle=None)})


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Desktop and FLAC3D required")
def test_native_cut_bookmark(window, tmp_path):
    from flac3d_workflow.desktop import Workbench
    from flac3d_workflow.examples import layered_case
    from flac3d_workflow.figures import caption

    root, errors = window
    app = Workbench(root, tmp_path / "剖切视角", os.environ["FLAC3D_CONSOLE"])
    kind, raw = layered_case("road")
    raw.update(width=8, height=8, shape="圆形", density_level="粗")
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
    folder = app.folder
    app.toggle_cut()
    root.update()
    app.cut_side.current(1)
    app.cut_side.event_generate("<<ComboboxSelected>>")
    app.angle = (162, 17)
    app.magnify(1.35, 345, 200)
    app.cut_slider.set(72)
    app.queue_cut()
    app.save_camera("顶板")
    app.save_camera("仅相机", include_cut=False)
    root.update()
    camera = read_views(app.views_path)
    assert camera["顶板"]["cut"]["percent"] == 72
    assert "cut" not in camera["仅相机"]
    assert app.volume["cut_y"] == pytest.approx(1.44)
    assert not app.volume["keep_high"]
    ids = app.volume["ids"].copy()
    stress = app.volume["stress"].copy()
    offset = np.array(app.pan) / app.scale
    app.load(folder)
    root.geometry("1120x740")
    root.update()
    assert app.cut_source is None
    source = app.volume
    app.show(2)
    app.set_layer(4)
    app.slider.set(17)
    root.update()
    app.list_views()
    assert "1.440 m" in app.saved_menu.entrycget(0, "accelerator")
    app.saved_menu.invoke(0)
    root.update()
    assert app.angle == (162, 17) and app.zoom == 1.35
    np.testing.assert_allclose(np.array(app.pan) / app.scale, offset)
    assert app.mode == 2 and app.frame == 17 and app.layer == 4
    assert app.cut_source is source and app.cut_side.current() == 1
    assert app.cut_slider.get() == 72
    np.testing.assert_array_equal(app.volume["ids"], ids)
    np.testing.assert_array_equal(app.volume["stress"], stress)
    assert "剖切 Y = 1.440 m" in caption(app.capture(), 17)
    app.pin = app.volume["cap_start"]
    app.cut_slider.set(10)
    app.queue_cut()
    app.saved_menu.invoke(1)
    root.update()
    assert app.volume is source and app.cut_source is None
    assert not app.cut_bar.winfo_ismapped() and app.pin is None
    assert app.cut_pending is None
    app.show(0)
    app.restore_camera("顶板")
    root.update()
    assert app.mode == 1 and app.cut_source is source
    app.toggle_cut()
    camera["顶板"]["cut"]["bounds"][1][1] = 4
    app.views_path.write_text(json.dumps(camera), encoding="utf8")
    app.restore_camera("顶板")
    assert "范围不一致" in app.status["text"] and app.cut_source is None
    app.form(kind, raw=raw)
    root.update()
    app.restore_camera("顶板")
    assert "需要计算结果" in app.status["text"]
    assert not errors
