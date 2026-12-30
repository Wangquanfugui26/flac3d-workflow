"""Map native point and zone identifiers to display faces, in original sample order."""

import numpy as np

from .core.section import validate_bricks, cut_ranges

STATE = ("弹性", "曾屈服", "剪切", "拉伸", "剪拉")


def read_motion(path, data, volume, nz):
    if not path.is_file():
        return None
    with np.load(path, allow_pickle=False) as src:
        m = {
            k: src[k]
            for k in (
                "xyz",
                "point_ids",
                "zone_ids",
                "disp",
                "szz",
                "section_faces",
                "surface_faces",
                "section_zones",
                "surface_zones",
            )
        }
        extra = ("bricks", "state_bits", "shear")
        if any(key in src.files for key in extra):
            if not all(key in src.files for key in extra):
                raise ValueError("剖切所需的体单元记录不完整")
            m.update({key: src[key] for key in extra})
    n = len(m["xyz"])

    def check(ok):
        if not ok:
            raise ValueError("节点位移或应力记录与网格不匹配")

    for k, shape in (("xyz", (n, 3)), ("disp", (32, n, 3)), ("szz", (32, nz))):
        check(m[k].shape == shape and np.isfinite(m[k]).all())
    for k, size in (("point_ids", n), ("zone_ids", nz)):
        check(m[k].shape == (size,) and m[k].dtype.kind in "iu" and len(np.unique(m[k])) == size)
    for prefix, fields in (("section", data), ("surface", volume)):
        if fields is None:
            continue
        size = len(fields["final"])
        q = m[prefix + "_faces"]
        ids = m[prefix + "_zones"]
        for arr, shape, limit in ((q, (size, 4), n), (ids, (size,), nz)):
            check(
                arr.shape == shape and arr.dtype.kind in "iu" and arr.min() >= 0 and arr.max() < limit
            )
        xyz = m["xyz"][q]
        if prefix == "section":
            check(np.array_equal(xyz[:, :, [0, 2]], data["xy"]))
        else:
            check(np.array_equal(xyz, volume["faces"]))
        fields["nodes"] = q
        fields["ids"] = m["zone_ids"][ids]
        fields["stress"] = m["szz"][:, ids]
        fields["centers"] = xyz.mean(axis=1)
        for step, u in enumerate(m["disp"]):
            values = fields["final"] if step == 31 else fields["values"][step]
            check(np.allclose(u[q, 2].mean(axis=1) * 1000, values[:, 3], atol=1e-6))
            check(
                np.allclose(np.linalg.norm(u[q], axis=2).mean(axis=1) * 1000, values[:, 0], atol=1e-6)
            )
    if "bricks" in m:
        m["levels"] = validate_bricks(m, data, volume)
        m["cut_ranges"] = cut_ranges(m)
    # A single scale for all frames keeps the view still through the replay.
    span = min(np.ptp(m["xyz"][:, [0, 2]], axis=0))
    peak = np.linalg.norm(m["disp"], axis=2).max(axis=1)

    def scale(v):
        return float(f"{min(1000, span * 0.04 / v):.3g}") if v else 1.0

    def safe_scale(val, frames):
        # Check all corners, including the corners of quads along the opening.
        for _ in range(20):
            if not any(folded(data["xy"], displaced(data, m, j, val)) for j in frames):
                return val
            val /= 2
        return 0.0

    m["auto"] = (safe_scale(scale(peak[-1]), [-1]), safe_scale(scale(peak[:-1].max()), range(31)))
    edges = np.stack([data["nodes"], np.roll(data["nodes"], -1, axis=1)], axis=-1).reshape(-1, 2)
    unique, count = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    m["outline"] = m["xyz"][unique[count == 1]][:, :, [0, 2]]
    return m


def displaced(fields, motion, frame, scale):
    """Negative frame selects the separately computed end state, never replay step 1200."""
    surface = "faces" in fields
    base = fields["faces"] if surface else fields["xy"]
    if not scale or motion is None:
        return base
    delta = fields.get("point_disp", motion["disp"])[frame][fields["nodes"]]
    return base + scale * (delta if surface else delta[:, :, [0, 2]])


def arrows(data, motion, frame, scale):
    # Pick actual nodes on a sparse, fixed lattice in the undeformed section.
    ids = np.unique(data["nodes"])
    points = motion["xyz"][ids][:, [0, 2]]
    pitch = max(np.ptp(points, axis=0)) / 24
    _, keep = np.unique(np.round(points / pitch), axis=0, return_index=True)
    delta = motion["disp"][frame][ids[keep]][:, [0, 2]] * scale
    return points[keep], delta


def projected(faces, basis, counts=None):
    pts = faces @ basis.T
    normal = np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0])
    ids = np.flatnonzero(normal[:, 2] > 1e-9)
    depth = pts[ids, :, 2]
    if counts is None:
        mean = depth.mean(axis=1)
    else:
        size = counts[ids]
        mean = (depth.sum(axis=1) - depth[:, -1] * (depth.shape[1] - size)) / size
    ids = ids[np.argsort(mean)]
    return pts, normal, ids


def folded(original, moved):
    def corners(quads):
        a = np.roll(quads, -1, axis=1) - quads
        b = np.roll(quads, 1, axis=1) - quads
        return a[:, :, 0] * b[:, :, 1] - a[:, :, 1] * b[:, :, 0]

    return bool(np.any(corners(original) * corners(moved) <= 0))
