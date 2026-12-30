"""Check Y-cut geometry and all sampled fields in existing workbench results."""

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from flac3d_workflow.core.section import cut_y
from flac3d_workflow.motion import read_motion
from flac3d_workflow.viewport import read_volume

POSITIONS = (1, 25, 49, 50, 51, 75, 99)


def check_cut(m, data, percent, high):
    lo, mid, hi = m["levels"]
    y = lo + (hi - lo) * percent / 100
    result = cut_y(m, y, high)
    cap = slice(result["cap_start"], None)
    q = result["nodes"]
    edges = Counter(zip(q.ravel(), np.roll(q, -1, axis=1).ravel()))
    if not all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()):
        raise ValueError("Non-manifold cut or reversed winding")
    ys = result["faces"][:, :, 1]
    np.testing.assert_allclose([ys.min(), ys.max()], [y, hi] if high else [lo, y])
    np.testing.assert_allclose(ys[cap], y)

    # Independently choose the retained row using the original cell centers.
    cells = m["bricks"]
    centers = m["xyz"][cells, 1].mean(axis=(1, 2))
    upper = percent > 50 or (percent == 50 and high)
    selected = centers > mid if upper else centers < mid
    np.testing.assert_array_equal(result["ids"][cap], m["zone_ids"][selected])
    np.testing.assert_array_equal(result["stress"][:, cap], m["szz"][:, selected])
    values = np.concatenate((result["values"], result["final"][None]))[:, cap]
    np.testing.assert_array_equal(values[:, :, 1], m["shear"][:, selected])
    bits = m["state_bits"][:, selected]
    expected = np.where(bits & 3, (bits & 3) + 1, (bits & 12) > 0)
    np.testing.assert_array_equal(values[:, :, 2], expected)

    f = (y - mid) / (hi - mid) if upper else (y - lo) / (mid - lo)
    for t, motion in enumerate(m["disp"]):
        front, back = np.moveaxis(motion[cells[selected]], 1, 0)
        vectors = (1 - f) * front + f * back
        np.testing.assert_allclose(
            values[t, :, 0], np.linalg.norm(vectors, axis=-1).mean(axis=1) * 1000, atol=1e-10
        )
        np.testing.assert_allclose(values[t, :, 3], vectors[:, :, 2].mean(axis=1) * 1000, atol=1e-10)
    if percent == 50 and high:
        np.testing.assert_array_equal(result["ids"][cap], data["ids"])
        np.testing.assert_array_equal(result["stress"][:, cap], data["stress"])
        np.testing.assert_allclose(values[:-1], data["values"], atol=1e-10)
        np.testing.assert_allclose(values[-1], data["final"], atol=1e-10)


def verify(path):
    stats = json.loads((path / "summary.json").read_text(encoding="utf8"))
    with np.load(path / "section.npz", allow_pickle=False) as src:
        data = dict(src)
    vol = read_volume(path / "surface.npz")
    m = read_motion(path / "motion.npz", data, vol, stats["zones"])
    if m is None or "bricks" not in m:
        raise ValueError("Recalculate this example with workbench version 0.14 or later")
    for pct in POSITIONS:
        for high in (True, False):
            check_cut(m, data, pct, high)
    print(f"{path.name}: {stats['zones']} zones, {2 * len(POSITIONS)} cuts, 32 states OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="+", type=Path)
    for folder in parser.parse_args().results:
        verify(folder)
