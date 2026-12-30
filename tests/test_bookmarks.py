import json
import os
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
