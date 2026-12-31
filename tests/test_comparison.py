"""Independent case metadata and desktop checks for linked results."""

from copy import deepcopy
import json
import os
from pathlib import Path
import time

import numpy as np
import pytest

from flac3d_workflow.core.comparison import Pair, Result, RESULT_UNITS


def sample(name, scale):
    return Result(
        Path(name),
        "road",
        {},
        dict(steps=np.arange(0, 1201, 40)),
        dict(brick_format=1, zones=200, roof=1, floor=2, closure=3 * scale),
        dict(faces=np.array([[[0.0, 0, 0], [40, 2, 40]]])),
        dict(
            bricks=True,
            auto=(10 / scale, scale),
            cut_ranges={
                True: {0: (0, scale), 4: (-scale, 1)},
                False: {0: (0, 2 * scale), 4: (-2, scale)},
            },
        ),
    )


def test_shared_units_and_limits():
    a, b = sample("a", 1), sample("b", 2)
    b.stats["result_units"] = RESULT_UNITS.copy()
    pair = Pair(a, b)
    assert pair.ranges[True] == {0: (0, 2), 4: (-2, 1)}
    assert pair.ranges[False] == {0: (0, 4), 4: (-2, 2)}
    assert pair.auto == (5, 1)
    assert pair.labels == ("200 单元", "200 单元")
    a.raw.update(shape="圆形", width=8, height=8, pressure="2")
    b.raw.update(shape="圆形", width=8, height=8, pressure=2.4)
    assert Pair(a, b).labels == ("顶压 2 MPa", "顶压 2.4 MPa")
    b.raw.update(shape="矩形", width=6, height=4)
    assert Pair(a, b).labels == ("Ø8 m", "6×4 m")
    assert "+3.000 mm" in pair.summary(False)
    assert "-3.000 mm" in Pair(b, a).summary(False)
    assert a.motion["cut_ranges"][True][0] == (0, 1)
    b.stats["result_units"]["displacement"] = "m"
    with pytest.raises(ValueError, match="单位"):
        Pair(a, b)


def test_shared_probes_do_not_edit_projects():
    a, b = sample("a", 1), sample("b", 2)
    a.raw["probes"] = [[2, 3], [3, 4]]
    b.raw["probes"] = [["3", "4"], [5, 6]]
    p = Pair(a, b)
    assert p.probes == [[2, 3], [3, 4], [5, 6]]
    p.probes.pop(0)
    p.probes.append([7, 8])
    replacement = Pair(a, sample("other", 1), points=p.probes)
    assert replacement.probes == [[3, 4], [5, 6], [7, 8]]
    replacement.probes[0][0] = -1
    assert a.raw["probes"] == [[2, 3], [3, 4]]
    assert b.raw["probes"] == [["3", "4"], [5, 6]]
    assert p.probes[0][0] == 3


def test_block_incompatible_archives():
    a = sample("a", 1)
    b = sample("b", 2)
    with pytest.raises(ValueError, match="另一个"):
        Pair(a, a)
    bad = deepcopy(b)
    bad.data["steps"][11] += 1
    with pytest.raises(ValueError, match="计算步"):
        Pair(a, bad)
    bad = deepcopy(b)
    bad.volume["faces"][:, :, 0] += 5
    with pytest.raises(ValueError, match="坐标范围"):
        Pair(a, bad)
    bad = deepcopy(b)
    bad.motion = None
    with pytest.raises(ValueError, match="旧结果"):
        Pair(a, bad)
    bad = deepcopy(b)
    bad.stats["closure"] = float("nan")
    with pytest.raises(ValueError, match="指标"):
        Pair(a, bad)
    b.kind = "slope"
    b.stats.update(factor_of_safety=1.8, stable=1.79, unstable=1.8, factor=2.0, contact=[])
    with pytest.raises(ValueError, match="类型"):
        Pair(a, b)
    a.kind = "profile"
    a.stats.update(factor_of_safety=1.7, stable=1.69, unstable=1.7, factor=3.0, contact=[])
    pair = Pair(a, b)
    a.raw["strata"] = [dict(name="夹层", cohesion=75)]
    b.raw["strata"] = [dict(name="夹层", cohesion=85)]
    assert Pair(a, b).labels == ("夹层 c=75 kPa", "夹层 c=85 kPa")
    assert "+0.10000" in pair.summary(False)
    assert "折减不同" in pair.summary(True)


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Desktop and FLAC3D required")
def test_native_pair(window, tmp_path, monkeypatch):
    from flac3d_workflow.desktop import Workbench
    from flac3d_workflow.examples import layered_case
    from flac3d_workflow.figures import export_figure, caption
    from flac3d_workflow.comparison_view import read_result

    root, errors = window
    app = Workbench(root, tmp_path / "两档顶压", os.environ["FLAC3D_CONSOLE"])
    folders = []
    for pressure in (2, 2.4):
        kind, raw = layered_case("road")
        raw.update(
            width=8,
            height=8,
            shape="圆形",
            density_level="标准",
            pressure=pressure,
            name=f"圆形巷道 · 顶压 {pressure:g} MPa",
        )
        app.form(kind, raw=raw)
        root.update()
        app.go.invoke()
        deadline = time.monotonic() + 600
        while app.busy and not errors and time.monotonic() < deadline:
            root.update()
            time.sleep(0.06)
        root.update()
        assert app.mode == 1 and not errors, (app.status["text"], errors)
        assert app.stats["final_ratio"] <= 1e-5 and app.stats["result_units"] == RESULT_UNITS
        folders.append(app.folder)
    a, b = folders
    app.load(a)
    app.mesh.set(True)
    app.show(2)
    app.set_layer(4)
    app.slider.set(19)
    app.factor.set("自动")
    app.toggle_cut()
    app.cut_axis.current(2)
    app.cut_axis.event_generate("<<ComboboxSelected>>")
    app.cut_slider.set(47)
    app.apply_cut()
    app.magnify(1.25, 310, 228)
    root.update()
    original = app.volume
    app.compare_result(a)
    assert app.pair is None and app.volume is original
    monkeypatch.setattr(
        "flac3d_workflow.comparison_view.filedialog.askdirectory", lambda **kwargs: str(b)
    )
    app.compare_result()
    root.update()
    assert app.pair and app.active_case == 1 and app.folder == b
    assert app.pair_bar.winfo_ismapped() and app.cut_bar.winfo_ismapped()
    assert app.frame == 19 and app.layer == 4 and app.mode == 2
    spec_b = app.capture()
    assert spec_b.name.startswith("B") and "Z = 18.800 m" in caption(spec_b, 19)
    assert spec_b.limits == app.pair.ranges[False]
    assert app.field_scale(app.volume)[1][1:] == spec_b.limits[4]
    assert float(app.entries["pressure"].get()) == 2.4
    pan = app.pan.copy()
    scale = app.scale
    app.pin = app.volume["cap_start"]
    app.compare_result()
    root.update()
    spec_a = app.capture()
    assert app.folder == a and app.active_case == 0 and app.pin is None
    assert spec_a.name.startswith("A") and app.frame == 19 and app.layer == 4
    assert spec_a.limits == spec_b.limits and spec_a.scale == spec_b.scale
    assert app.pan == pan and app.scale == pytest.approx(scale) and app.angle == spec_b.angle
    np.testing.assert_array_equal(app.volume["ids"], original["ids"])
    np.testing.assert_allclose(app.volume["stress"], original["stress"])
    assert not np.allclose(app.volume["stress"], spec_b.volume["stress"])
    assert float(app.entries["pressure"].get()) == 2
    app.show(1)
    app.limits[4] = (-6.0, 0.1)
    app.pair_buttons[1].invoke()
    root.update()
    assert app.mode == 1 and app.frame == -1 and app.capture().limits[4] == (-6.0, 0.1)
    assert app.capture().limits[0] == app.pair.ranges[True][0]
    assert app.magnification == min(c.motion["auto"][0] for c in app.pair.cases)
    export_figure(spec_a, tmp_path / "工况A.svg")
    assert (tmp_path / "工况A.svg").stat().st_size > 1000
    previous = app.volume
    bad = tmp_path / "损坏记录"
    bad.mkdir()
    (bad / "inputs.json").write_text("{}", encoding="utf8")
    app.compare_result(bad)
    assert app.volume is previous and app.active_case == 1 and "无法对比" in app.status["text"]
    app.end_comparison()
    root.update()
    assert not app.pair and app.folder == b and not app.pair_bar.winfo_ismapped()
    assert app.capture().limits == app.limits
    app.list_companions()
    app.compare_recent.invoke(1)
    root.update()
    assert app.folder == a and app.pair
    # A paired workspace carries both uncut volumes and its own probe list.
    app.add_point([20.0, 28.5])
    app.add_point([20.0, 29.5])
    app.point.current(0)
    app.metric.current(3)
    app.draw()
    expected = app.capture()
    archive = tmp_path / "巷道 对照.fwz"
    assert app.save_analysis(archive), app.status["text"]
    app.new("slope")
    assert app.open_project(archive), app.status["text"]
    root.update()
    assert app.active_case == 1 and app.point.current() == 0 and app.metric.current() == 3
    assert app.capture().limits == expected.limits and app.view_points == [[20, 28.5], [20, 29.5]]
    assert app.capture().pair_chart.zones == expected.pair_chart.zones
    for i in (0, 1):
        np.testing.assert_array_equal(app.capture().pair_chart.series[i], expected.pair_chart.series[i])
    np.testing.assert_array_equal(app.volume["ids"], expected.volume["ids"])
    app.compare_result()
    root.update()
    assert app.active_case == 0 and not app.raw()["probes"] and len(app.view_points) == 2
    app.show(0)
    assert app.pair is None and app.volume is not None
    assert not errors
    assert read_result(b).stats == json.loads((b / "summary.json").read_text(encoding="utf8"))
