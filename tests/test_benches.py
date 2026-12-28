"""Bench table, domain limits, legacy defaults and slope angle regression tests."""

from dataclasses import asdict
import math
import os

import numpy as np
import pytest

from flac3d_workflow.cases import defaults, normalize, prepare, slope_name
from flac3d_workflow.core import SlopeSpec
from flac3d_workflow.core.grid import preview
from flac3d_workflow.solvers.flac3d.model_generator import ModelGenerator


def test_face_angle_and_overall_inclination():
    raw = defaults("slope")
    spec = prepare("slope", raw)
    assert spec.overall_angle == pytest.approx(33.690067525979785)
    assert spec.bench == pytest.approx(20)
    assert spec.profile[-2] == pytest.approx((80, 60))
    assert spec.profile[-1] == pytest.approx((140, 60))
    assert len(preview(spec)) * 2 == 2760
    assert prepare("slope", dict(raw, crest=90, margin=25)).overall_angle == pytest.approx(
        spec.overall_angle
    )
    raw["benches"][0]["width"] = 12
    assert prepare("slope", raw).overall_angle < spec.overall_angle
    assert defaults("slope")["benches"][0]["width"] == 8


def test_mixed_benches():
    rows = [dict(height=8, angle=40, width=7), dict(height=12, angle=50, width=None)]
    spec = prepare("slope", dict(defaults("slope"), benches=rows, crest=32, density_level="粗"))
    assert spec.height == 20
    assert spec.overall_angle == pytest.approx(36.94, abs=0.005)
    assert len(preview(spec)) * 2 == 672
    assert spec.profile[2] == pytest.approx((20 + 8 / math.tan(math.radians(40)), 18))
    assert spec.profile[-2] == pytest.approx((spec.width - 32, 30))
    restored = SlopeSpec.from_mapping(asdict(spec))
    assert restored.profile == spec.profile
    assert ModelGenerator().set_params(**asdict(spec)).generate()
    for point in spec.profile:
        assert np.min(np.linalg.norm(preview(spec).reshape(-1, 2) - point, axis=1)) < 1e-8


@pytest.mark.parametrize("n", [1, 3, 6, 32])
def test_number_of_benches(n):
    rows = [dict(height=10, angle=45, width=6 if i < n - 1 else None) for i in range(n)]
    spec = prepare("slope", dict(defaults("slope"), benches=rows))
    assert len(spec.profile) == 2 * n + 2
    assert spec.width == pytest.approx(20 + 10 * n + 6 * (n - 1) + 60)
    assert spec.overall_angle == pytest.approx(math.degrees(math.atan2(10 * n, 10 * n + 6 * (n - 1))))
    assert preview(spec).shape[1:] == (4, 2)


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [{}],
        [dict(height=8, angle=0)],
        [dict(height="nan", angle=45)],
        [dict(height=10, angle=45, width=8)],
        [dict(height=6, angle=45)] * 2,
        [{}] * 33,
    ],
)
def test_invalid_benches(rows):
    with pytest.raises(ValueError):
        prepare("slope", dict(defaults("slope"), benches=rows))


def test_legacy_slope_keeps_custom_names_and_geometry():
    raw = dict(
        rise="9",
        angle="44",
        w1="5",
        w2="6",
        w3="7",
        w4="26",
        margin="20",
        density_level="标准",
        name="东帮 03",
    )
    new = normalize("slope", raw)
    assert new["name"] == "东帮 03"
    assert normalize("slope", new) == new
    assert new["benches"][-1]["width"] is None and float(new["crest"]) == 26.0
    assert normalize("slope", dict(raw, name="四级边坡"))["name"] == slope_name(4)
    old = dict(raw, w4="6")
    del old["density_level"]
    assert prepare("slope", old).profile == prepare("slope", raw).profile


@pytest.mark.skipif(not os.getenv("FLAC3D_CONSOLE"), reason="Requires desktop Tk")
def test_bench_editor(window, tmp_path, monkeypatch):
    from tkinter import filedialog
    from flac3d_workflow.desktop import Workbench

    root, errors = window
    app = Workbench(root, tmp_path, os.getenv("FLAC3D_CONSOLE"))
    app.examples.invoke(0)
    root.update()
    assert app.name.get() == slope_name(4)
    assert "33.69°" in app.bench_summary.get()
    app.count_box.set("2")
    app.count_box.event_generate("<<ComboboxSelected>>")
    root.update()
    assert app.count == 2 and app.name.get() == slope_name(2)
    app.bench_rows[0]["height"].set(8)
    app.bench_rows[1]["angle"].set(50)
    app.bench_rows[0]["width"].set(7)
    root.update()
    assert app.param.height == 18
    assert app.raw()["benches"][-1]["width"] is None
    app.name.set("试验边坡")
    app.resize_benches(5)
    assert app.name.get() == "试验边坡" and len(app.raw()["benches"]) == 5
    app.resize_benches(2)
    path = tmp_path / "steps.json"
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    assert app.save()
    before = app.param.profile
    app.new("road")
    app.open_project(path)
    root.update()
    assert app.count == 2 and app.param.profile == before
    assert app.name.get() == "试验边坡"
    app.convert()
    root.update()
    assert app.kind == "profile" and app.param.width == pytest.approx(before[-1][0])
    assert not errors
