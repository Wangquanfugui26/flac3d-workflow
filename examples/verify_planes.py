"""Check X/Z clipping on workbench archives without running the solver."""

import argparse
import json
from pathlib import Path

import numpy as np

from flac3d_workflow.core.section import cut_axis
from flac3d_workflow.motion import read_motion
from flac3d_workflow.viewport import read_volume


def volume(faces):
    # Signed volume of the tetrahedra spanned by each oriented fan and the origin.
    return np.einsum("ij,ikj->", faces[:, 0], np.cross(faces[:, 1:-1], faces[:, 2:])) / 6


def check_edges(q):
    # Ignore terminal padding. A tangent through a hole may touch along an edge.
    a, b = q.ravel(), np.roll(q, -1, axis=1).ravel()
    base = int(q.max()) + 1
    edges = a != b
    np.testing.assert_array_equal(np.sort((a * base + b)[edges]), np.sort((b * base + a)[edges]))


def verify(path, positions):
    stats = json.loads((path / "summary.json").read_text(encoding="utf8"))
    with np.load(path / "section.npz", allow_pickle=False) as src:
        data = dict(src)
    full = read_volume(path / "surface.npz")
    m = read_motion(path / "motion.npz", data, full, stats["zones"])
    cells = m["bricks"]
    ref = volume(full["faces"])
    if ref <= 0:
        raise ValueError("Expected an outward surface")
    sizes = set()
    cuts = 0
    for axis in "XZ":
        dim = "XYZ".index(axis)
        low, high = m["xyz"][:, dim].min(), m["xyz"][:, dim].max()
        xyz = m["xyz"][cells[:, 0], dim]
        for pct in positions:
            at = low + (high - low) * (pct / 100)
            total = 0
            for keep in (True, False):
                result = cut_axis(m, axis, at, keep)
                faces = result["faces"]
                start = result["cap_start"]
                cap = faces[start:, :4]
                check_edges(result["nodes"])
                np.testing.assert_allclose(cap[:, :, dim], at, atol=1e-8)
                normals = np.cross(cap[:, 1] - cap[:, 0], cap[:, 2] - cap[:, 0])
                if not np.all(normals[:, dim] * (-1 if keep else 1) > 0):
                    raise ValueError("Cap facing the wrong way")
                distance = (xyz - at) * (1 if keep else -1)
                distance[np.abs(distance) < (high - low) * 1e-12] = 0
                expected = (distance.max(axis=1) > 0) & (
                    (distance.min(axis=1) < 0) | ((distance == 0).sum(axis=1) >= 2)
                )
                np.testing.assert_array_equal(result["ids"][start:], m["zone_ids"][expected])
                np.testing.assert_array_equal(result["stress"][:, start:], m["szz"][:, expected])
                np.testing.assert_array_equal(result["values"][:, start:, 1], m["shear"][:-1, expected])
                np.testing.assert_array_equal(result["final"][start:, 1], m["shear"][-1, expected])
                total += volume(faces)
                sizes.update(np.unique(result.get("counts", [4])).tolist())
                cuts += 1
            np.testing.assert_allclose(total, ref, rtol=1e-9, atol=1e-9)
    print(
        path.name,
        stats["zones"],
        "zones",
        cuts,
        "cuts, polygon sizes",
        sorted(sizes),
        "volume",
        round(ref, 6),
        "OK",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--all", action="store_true", help="Check all 99 slider positions")
    args = parser.parse_args()
    positions = range(1, 100) if args.all else (1, 25, 40, 49, 50, 51, 60, 75, 99)
    for path in args.folders:
        verify(path, positions)
