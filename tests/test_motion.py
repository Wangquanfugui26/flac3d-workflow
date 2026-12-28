"""Prove mapping, sampling and presentation without depending on the graphical desktop."""

from types import SimpleNamespace
import numpy as np
import pytest

from flac3d_workflow.motion import read_motion, displaced, folded
from flac3d_workflow.figures import caption
from flac3d_workflow.viewport import field_colors, RAMPS


def archive():
    xyz = np.array([[0, 1, 0], [1, 1, 0], [1, 1, 1], [0, 1, 1]], float)
    disp = np.zeros((32, 4, 3))
    disp[:, 2, 2] = np.arange(32) * 0.001
    # The last row represents the separate, final equilibrium calculation.
    disp[-1, 2, 2] = -0.1
    faces = np.array([[0, 1, 2, 3]])
    motion = dict(
        xyz=xyz,
        disp=disp,
        szz=-np.arange(32, dtype=float)[:, None],
        section_faces=faces,
        surface_faces=faces,
        point_ids=np.arange(11, 15),
        zone_ids=np.array([71]),
        section_zones=np.array([0]),
        surface_zones=np.array([0]),
    )
    v = np.zeros((32, 1, 4))
    v[:, 0, 3] = disp[:, 2, 2] * 250
    v[:, 0, 0] = abs(v[:, 0, 3])
    data = dict(xy=xyz[faces][:, :, [0, 2]], values=v[:-1], final=v[-1], steps=np.arange(0, 1201, 40))
    return data, motion


def test_node_mapping_and_independent_end_state(tmp_path):
    data, raw = archive()
    path = tmp_path / "motion.npz"
    assert read_motion(path, data, None, 1) is None
    np.savez(path, **raw)
    motion = read_motion(path, data, None, 1)
    assert data["ids"][0] == 71
    moved = displaced(data, motion, 30, 2)
    assert moved[0, 2, 1] == pytest.approx(1.06)
    assert displaced(data, motion, -1, 2)[0, 2, 1] == pytest.approx(0.8)
    assert data["xy"][0, 2, 1] == 1
    assert not folded(data["xy"], moved)
    assert folded(data["xy"], displaced(data, motion, -1, 11))
    spec = SimpleNamespace(
        kind="road", data=data, motion=motion, scale=11, stats={"closure": 2}, vectors=False
    )
    assert "折叠" in caption(spec, -1)
    assert "1200" in caption(spec, 30) and "折叠" not in caption(spec, 30)


@pytest.mark.parametrize(
    "error", ["negative_id", "wrong_face", "wrong_displacement", "nan", "missing_frame"]
)
def test_mismatched_results_rejected(tmp_path, error):
    data, raw = archive()
    path = tmp_path / "motion.npz"
    if error == "negative_id":
        raw["section_zones"][0] = -1
    if error == "wrong_face":
        raw["section_faces"][0, 0] = 2
    if error == "wrong_displacement":
        raw["disp"][20, 0, 2] = 0.03
    if error == "nan":
        raw["szz"][-1, 0] = float("nan")
    if error == "missing_frame":
        raw["disp"] = raw["disp"][:-1]
    np.savez(path, **raw)
    with pytest.raises(ValueError):
        read_motion(path, data, None, 1)


def test_signed_stress_and_fixed_replay_range():
    _, raw = archive()
    data = {"stress": raw["szz"]}
    keys = [field_colors(data, 4, t, {}, RAMPS["彩虹"], 12)[1] for t in (0, 15, 30, -1)]
    assert keys[0] == keys[1] == keys[2]
    assert keys[0][1:] == (-30.0, 0.0) and keys[-1][1:] == (-31.0, -31.0)
