"""Layer selection must affect only geometry, never the numerical inputs."""

from collections import Counter
from copy import deepcopy
import os
from types import SimpleNamespace

import numpy as np
import pytest

from flac3d_workflow.core.grid import extrude, preview
from flac3d_workflow.core.strata import plan_for
from flac3d_workflow.cases import geometry
from flac3d_workflow.examples import layered_case

desktop = pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Desktop required")


@pytest.mark.parametrize("key", ["road", "fitted", "weathered"])
def test_isolated_shells(key):
    kind, raw = layered_case(key)
    p = geometry(kind, raw)
    plan = plan_for(p, raw)
    polys = preview(p, plan)
    ids = plan.cells(polys)
    for i in range(len(plan.layers)):
        selected = polys[ids == i]
        faces, owners = extrude(selected, 2, owners=True)
        assert len(faces) == len(owners)
        assert set(owners) == set(range(len(selected)))
        assert np.array_equal(faces[: len(selected), :, [0, 2]], selected)
        # Every directed boundary edge needs a matching opposite edge.
        edges = Counter((tuple(q[j - 1]), tuple(q[j])) for q in faces for j in range(4))
        assert all(edges[b, a] == count for (a, b), count in edges.items())


def click_visible(app, i):
    for item, owner in app.preview_hits.items():
        if owner != i:
            continue
        coords = np.array(app.canvas.coords(item)).reshape(-1, 2)
        x, y = np.rint(coords.mean(axis=0)).astype(int)
        if app.layer_at(x, y) != i:
            continue
        event = SimpleNamespace(x=int(x), y=int(y))
        app.press(event)
        app.pick_cell(event)
        return
    pytest.fail("No pickable face")


@desktop
@pytest.mark.parametrize("key", ["road", "fitted"])
def test_layer_tree_and_solid(window, tmp_path, key):
    from flac3d_workflow.desktop import Workbench

    win, errors = window
    app = Workbench(win, tmp_path, os.environ["FLAC3D_CONSOLE"])
    app.layer_example(key)
    win.update()
    tree = app.tree
    expected = set(range(len(app.strata)))
    original = deepcopy(app.raw())
    assert tree.get_children("rock") == tuple(f"stratum{i}" for i in reversed(range(len(expected))))
    click_visible(app, 0)
    win.update()
    assert tree.selection() == ("stratum0",) and app.active_stratum == 0
    x, y, w, h = tree.bbox("stratum2")
    y += h // 2
    icon = next(a for a in range(x, x + w) if tree.identify_element(a, y).endswith("image"))
    tree.event_generate("<Button-1>", x=icon + 4, y=y)
    win.update()
    assert app.hidden_layers == {2} and set(app.preview_hits.values()) == expected - {2}
    app.open_3d()
    win.update()
    assert set(app.face_layers) == expected - {2}
    scale = app.scale
    click_visible(app, 1)
    win.update()
    assert app.selected == "rock" and tree.selection() == ("stratum1",)
    app.layer_key("only")
    win.update()
    assert app.hidden_layers == expected - {1}
    assert app.scale == pytest.approx(scale)
    assert set(app.face_layers) == set(app.preview_hits.values()) == {1}
    app.layer_key("toggle")
    assert app.hidden_layers == expected - {1}
    app.pan = [-300, 150]
    app.zoom = 1.4
    app.draw()
    app.layer_key("fit")
    win.update()
    bounds = np.array([app.canvas.coords(item) for item in app.preview_hits]).reshape(-1, 2)
    assert (bounds.max(0) + bounds.min(0)) / 2 == pytest.approx(
        [app.canvas.winfo_width() / 2, app.canvas.winfo_height() / 2]
    )
    app.layer_key("all")
    win.update()
    assert set(app.face_layers) == expected
    if key == "fitted":
        app.change_view("俯视 +Z")
        app.layer_action("fit", 1)
        assert 1 in app.preview_hits.values()
        app.mesh.set(True)
        app.draw()
        assert len(app.face_layers) > 2 * len(preview(app.param, app.plan))
        app.mesh.set(False)
        app.draw()
        assert len(app.face_layers) < 2 * len(preview(app.param, app.plan))
    assert app.raw() == original and not app.dirty
    app.layer_action("only", 0)
    app.toggle_points()
    assert not app.hidden_layers
    app.toggle_points()
    app.layer_action("only", 1)
    app.set_busy(True)
    assert not app.hidden_layers and app.raw() == original
    app.set_busy(False)
    app.layer_action("only", 0)
    app.new("road")
    win.update()
    assert not app.hidden_layers and not tree.get_children("rock")
    assert not errors


def test_preview_strips_preserve_all_interfaces():
    from flac3d_workflow.viewport import visible_section

    kind, raw = layered_case("fitted")
    p = geometry(kind, raw)
    plan = plan_for(p, raw)
    quads = preview(p, plan)
    ids = plan.cells(quads)

    # A closed strip must have exactly the same area as the underlying cells.
    def area(q):
        a, b = q[:, :, 0], q[:, :, 1]
        return 0.5 * abs((a * np.roll(b, 1, axis=1) - b * np.roll(a, 1, axis=1)).sum())

    strips, labels = visible_section(quads, plan, {2}, False)
    assert set(labels) == {0, 1}
    for i in range(2):
        row = quads[ids == i].reshape(plan.layers[i].rows, -1, 4, 2)
        assert np.array_equal(strips[labels == i, :2], row[0, :, :2])
        assert np.array_equal(strips[labels == i, 2:], row[-1, :, 2:])
        assert area(strips[labels == i]) == pytest.approx(area(quads[ids == i]))
    full, owners = visible_section(quads, plan, {1}, True)
    assert np.array_equal(full, quads[ids != 1])
    assert np.array_equal(owners, ids[ids != 1])
    for key in ("road", "weathered"):
        kind, raw = layered_case(key)
        p = geometry(kind, raw)
        plan = plan_for(p, raw)
        original = preview(p, plan)
        assert np.array_equal(visible_section(original, plan, set(), False)[0], original)
