"""Thickness cuts preserve native cells and reconstruct nodal fields."""

from collections import Counter
import os
import time
from types import SimpleNamespace

import numpy as np
import pytest

from flac3d_workflow.core.section import SIDES, cut_axis, cut_ranges, cut_y, validate_bricks
from flac3d_workflow.motion import displaced, read_motion
from flac3d_workflow.viewport import field_colors, RAMPS


@pytest.fixture
def bricks():
    xyz = np.array([(x, y, z) for y in (0, 1, 2) for x, z in ((0, 0), (1, 0), (1, 1), (0, 1))], float)
    cells = np.array([np.arange(8), np.arange(4, 12)]).reshape(2, 2, 4)
    surface = np.delete(cells.reshape(2, 8)[:, SIDES].reshape(-1, 4), [1, 6], axis=0)
    dy = np.arange(1, 33)[:, None] * xyz[None, :, 1] * 0.001
    disp = np.zeros((32, 12, 3))
    disp[:, :, 2] = dy
    disp[-1] *= -2
    m = dict(
        xyz=xyz,
        bricks=cells,
        levels=np.arange(3),
        zone_ids=np.array([101, 205]),
        point_ids=10 + np.arange(12),
        disp=disp,
        material=np.array([1, 3]),
        shear=np.tile([0.25, 0.75], (32, 1)),
        state_bits=np.tile([3, 4], (32, 1)),
        szz=-np.arange(1.0, 33.0)[:, None] * np.array([1.0, 2.0]),
        section_zones=np.array([1]),
        section_faces=cells[1:2, 0].copy(),
        surface_zones=np.repeat([0, 1], 5),
        surface_faces=surface,
    )
    m["cut_ranges"] = cut_ranges(m)
    return m


def assert_closed(result):
    q = result["nodes"]
    edges = Counter((a, b) for a, b in zip(q.ravel(), np.roll(q, -1, axis=1).ravel()) if a != b)
    assert all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())


@pytest.mark.parametrize("high", [True, False])
@pytest.mark.parametrize("y", [0.02, 0.5, 1, 1.5, 1.98])
def test_cut_fields_and_boundary(bricks, y, high):
    m = bricks
    before = m["disp"].copy()
    result = cut_y(m, y, high)
    assert_closed(result)
    z = int(y > 1 or (y == 1 and high))
    a = result["cap_start"]
    assert a == len(result["ids"]) - 1
    assert result["ids"][a] == (101, 205)[z]
    assert result["material"][a] == (1, 3)[z]
    ys = result["faces"][:, :, 1]
    assert np.all(ys[a] == y)
    assert (ys.min(), ys.max()) == ((y, 2) if high else (0, y))
    assert result["stress"][5, a] == (-6, -12)[z]
    assert result["values"][5, a, 1] == (0.25, 0.75)[z]
    assert result["values"][5, a, 2] == (4, 1)[z]
    assert result["values"][5, a, 0] == pytest.approx(6 * y)
    assert result["final"][a, 3] == pytest.approx(-64 * y)
    moved = displaced(result, m, -1, 2)
    np.testing.assert_allclose(moved[a, :, 2] - result["faces"][a, :, 2], -0.128 * y)
    np.testing.assert_array_equal(m["disp"], before)
    for node in result["nodes"][a]:
        pair = result["source_nodes"][node] - 10
        lo, hi = m["xyz"][pair, 1]
        assert lo + (hi - lo) * result["weight"][node] == pytest.approx(y)


@pytest.mark.parametrize("axis", ["X", "Z"])
@pytest.mark.parametrize("high", [True, False])
@pytest.mark.parametrize("at", [0.5, 1.0, 1.5])
def test_oblique_brick_clipping(bricks, axis, high, at):
    m = bricks
    m["xyz"][:, [0, 2]] = np.tile([[0, 1], [1, 0], [2, 1], [1, 2]], (3, 1))
    m["disp"][:, :, 0] = m["xyz"][:, 0] * 0.003
    m["disp"][:, :, 2] += m["xyz"][:, 2] * 0.002
    before = m["disp"].copy()
    result = cut_axis(m, axis, at, high)
    assert_closed(result)
    dim = "XYZ".index(axis)
    start = result["cap_start"]
    caps = result["faces"][start:, :4]
    np.testing.assert_array_equal(result["ids"][start:], [101, 205])
    np.testing.assert_array_equal(result["material"][start:], [1, 3])
    np.testing.assert_array_equal(result["stress"][:, start:], m["szz"])
    np.testing.assert_allclose(caps[:, :, dim], at)
    np.testing.assert_allclose(np.ptp(caps[:, :, 2 - dim], axis=1), 2 * min(at, 2 - at))
    normal = np.cross(caps[:, 1] - caps[:, 0], caps[:, 2] - caps[:, 0])
    assert np.all(normal[:, dim] * (-1 if high else 1) > 0)
    sizes = result["counts"]
    assert set(sizes) == {4, 5 if (high and at < 1) or (not high and at > 1) else 3}
    for i, n in enumerate(sizes):
        face = result["faces"][i, :n]
        nodes = result["nodes"][i, :n]
        assert len(set(nodes)) == n
        np.testing.assert_allclose(result["centers"][i], face.mean(axis=0))
        expected = face[:, 0] * 0.003
        uz = face[:, 1] * 0.006 + face[:, 2] * 0.002
        np.testing.assert_allclose(result["point_disp"][5, nodes, 0], expected)
        np.testing.assert_allclose(result["values"][5, i, 0], np.hypot(expected, uz).mean() * 1000)
        np.testing.assert_allclose(result["values"][5, i, 3], uz.mean() * 1000)
    np.testing.assert_array_equal(m["disp"], before)


def test_plane_bounds(bricks):
    for axis, pos in (("Q", 0.3), ("X", 0), ("Z", 1), ("Z", float("nan"))):
        with pytest.raises(ValueError):
            cut_axis(bricks, axis, pos)
    for high in (True, False):
        result = cut_axis(bricks, "Y", 1, high)
        assert result["cut_y"] == result["cut_at"] == 1
        assert result["cut_axis"] == "Y"


def test_cut_limits(bricks):
    for y in (-1, 0, 2, 3, np.nan):
        with pytest.raises(ValueError, match="厚度"):
            cut_y(bricks, y)
    for y in (0.2, 1.8):
        result = cut_y(bricks, y)
        for frame, limits, expected in (
            (0, {}, (-62, -1)),
            (-1, {}, (-64, -32)),
            (5, {4: (-5, 1)}, (-5, 1)),
        ):
            _, key = field_colors(result, 4, frame, limits, RAMPS["彩虹"], 12)
            assert key[1:] == expected


def test_damaged_archive(bricks, tmp_path):
    def fields(z):
        v = np.zeros((32, len(z), 4))
        v[:, :, 1] = bricks["shear"][:, z]
        v[:, :, 2] = np.array([4, 1])[z]
        return dict(values=v[:-1], final=v[-1])

    section = fields(bricks["section_zones"])
    surface = fields(bricks["surface_zones"])
    np.testing.assert_array_equal(validate_bricks(bricks, section, surface), [0, 1, 2])
    for key, index, value in (
        ("bricks", (1, 0, 0), 6),
        ("surface_zones", 0, 1),
        ("state_bits", (31, 0), 0),
        ("shear", (8, 1), 0.5),
        ("xyz", (9, 1), 2.2),
    ):
        bad = {**bricks, key: bricks[key].copy()}
        bad[key][index] = value
        with pytest.raises(ValueError, match="体单元"):
            validate_bricks(bad, section, surface)
    archive = tmp_path / "missing.npz"
    np.savez(archive, **{k: v for k, v in bricks.items() if k not in ("state_bits", "cut_ranges")})
    with pytest.raises(ValueError, match="不完整"):
        read_motion(archive, section, surface, 2)


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Desktop and FLAC3D required")
def test_native_cut(window, tmp_path):
    from flac3d_workflow.desktop import Workbench
    from flac3d_workflow.examples import layered_case
    from flac3d_workflow.figures import caption, export_figure, figure

    root, errors = window
    app = Workbench(root, tmp_path / "剖切与回放", os.environ["FLAC3D_CONSOLE"])
    kind, raw = layered_case("road")
    raw.update(width=8, height=4, density_level="粗")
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
    source = app.volume
    app.toggle_cut()
    root.update()
    assert app.cut_source is source and app.cut_bar.winfo_ismapped()
    v = app.volume
    start = v["cap_start"]
    np.testing.assert_array_equal(v["ids"][start:], app.data["ids"])
    np.testing.assert_allclose(v["values"][:, start:], app.data["values"])
    np.testing.assert_allclose(v["final"][start:], app.data["final"])
    np.testing.assert_allclose(v["stress"][:, start:], app.data["stress"])
    for high in (True, False):
        for pct in (1, 25, 49, 50, 51, 75, 99):
            assert_closed(cut_y(app.motion, pct / 50, high))
    app.cut_slider.set(75)
    root.update()
    time.sleep(0.06)
    root.update()
    assert app.volume["cut_y"] == 1.5
    app.cut_side.current(1)
    app.cut_side.event_generate("<<ComboboxSelected>>")
    app.show(2)
    app.slider.set(20)
    app.factor.set("自动")
    app.set_layer(4)
    root.update()
    v = app.volume
    assert app.frame == 20 and not v["keep_high"]
    for item, i in app.hits.items():
        if i < v["cap_start"]:
            continue
        x, y = np.rint(np.array(app.face_coords(item)).reshape(4, 2).mean(axis=0)).astype(int)
        if y < 70 or x < 100 or app.hit_cell(x, y) != (i, item):
            continue
        e = SimpleNamespace(x=x, y=y)
        app.press(e)
        app.pick_cell(e)
        text = app.readout.get()
        assert "剖切面" in text and f"单元 {v['ids'][i]}" in text
        assert f"{v['stress'][20, i]:.5g} MPa" in text
        ux, _, uz = v["point_disp"][20, v["nodes"][i]].mean(0) * 1000
        assert f"{ux:.5g} / {uz:.5g} mm" in text
        break
    else:
        pytest.fail("No pickable cap face")
    spec = app.capture()
    assert "剖切 Y = 1.500 m" in caption(spec, 20)
    assert "三维剖切" in figure(spec, 100, 20).texts[0].get_text()
    app.center_cut()
    assert app.pin is None and app.volume["cut_y"] == 1
    app.change_view("中剖面")
    root.update()
    assert app.cut_source is None and app.volume is source
    export_figure(spec, tmp_path / "三维切面.svg")
    app.toggle_cut()
    app.load(app.folder)
    root.update()
    assert app.mode == 1 and app.cut_source is None and not errors

    # A plane through the opening must leave a gap along its full thickness.
    app.toggle_cut()
    app.mesh.set(True)
    for axis, span in (("X", 4), ("Z", 8)):
        app.cut_axis.current("XYZ".index(axis))
        app.cut_axis.event_generate("<<ComboboxSelected>>")
        root.update()
        for side in (0, 1):
            app.cut_side.current(side)
            app.cut_side.event_generate("<<ComboboxSelected>>")
            root.update()
            fields = app.volume
            assert fields["cut_axis"] == axis and fields["cut_at"] == 20
            assert fields["keep_high"] == (side == 0)
            assert_closed(fields)
            cap = fields["faces"][fields["cap_start"] :, :4]
            area = np.linalg.norm(np.cross(cap[:, 1] - cap[:, 0], cap[:, 2] - cap[:, 0]), axis=1).sum()
            assert area == pytest.approx((40 - span) * 2)
            assert any(i >= fields["cap_start"] for i in app.hits.values())
            app.save_camera(f"{axis}{side}")
    app.change_view("中剖面")
    app.restore_camera("X0")
    root.update()
    assert app.cut_axis.current() == 0 and app.cut_side.current() == 0
    assert "剖切 X = 20.000 m" in caption(app.capture(), -1)
    assert not errors
