"""Verified thickness cuts through extruded, two-row brick meshes."""

import numpy as np

# Two XZ rings, both in positive XZ order. Each face winds outwards.
SIDES = ((0, 1, 2, 3), (4, 7, 6, 5), (0, 3, 7, 4), (1, 5, 6, 2), (0, 4, 5, 1), (3, 2, 6, 7))


def state_codes(bits):
    active = bits & 3
    return np.where(active, active + 1, (bits & 12) != 0)


def validate_bricks(m, section, surface):
    """Check paired nodes, shared faces, ownership and all 32 states."""

    def check(valid):
        if not valid:
            raise ValueError("体单元、共享节点或剖切场值与原始记录不匹配")

    xyz = m["xyz"]
    c = m["bricks"]
    n = len(m["zone_ids"])
    check(surface is not None and n > 0 and c.shape == (n, 2, 4) and c.dtype.kind in "iu")
    check(c.min() >= 0 and c.max() < len(xyz))
    check(xyz.dtype.kind == m["disp"].dtype.kind == "f")
    # Different IDs at a coincident vertex would give ambiguous cut edges.
    used = np.unique(c)
    check(len(np.unique(xyz[used], axis=0)) == len(used))
    flat = c.reshape(n, 8)
    check(np.all(np.diff(np.sort(flat.astype(np.int64), axis=1), axis=1) > 0))
    y = xyz[c, 1]
    levels = np.unique(y)
    check(len(levels) == 3 and np.all(y == y[:, :, :1]))
    lo, mid, hi = levels
    check(mid == (lo + hi) / 2)
    lower = (y[:, 0, 0] == lo) & (y[:, 1, 0] == mid)
    upper = (y[:, 0, 0] == mid) & (y[:, 1, 0] == hi)
    check(np.all(lower | upper) and np.count_nonzero(lower) * 2 == n)
    xz = xyz[c][:, :, :, [0, 2]]
    check(np.array_equal(xz[:, 0], xz[:, 1]))
    a = xz[:, 0]
    b = np.roll(a, -1, axis=1)
    check(np.all((a[:, :, 0] * b[:, :, 1] - a[:, :, 1] * b[:, :, 0]).sum(axis=1) > 0))
    check(np.array_equal(m["section_zones"], np.flatnonzero(upper)))
    check(np.array_equal(c[upper, 0], m["section_faces"]))

    # One coincident face with the same four real point indices on each side.
    def rings(values):
        return {tuple(sorted(q)) for q in values.tolist()}

    shared = rings(c[lower, 1])
    check(len(shared) == n // 2 and shared == rings(c[upper, 0]))

    faces = flat[:, SIDES].reshape(-1, 4)
    _, index, counts = np.unique(np.sort(faces, axis=1), axis=0, return_index=True, return_counts=True)
    check(max(counts) <= 2)
    outer = index[counts == 1]
    expected = {(int(k // 6), *face) for k, face in zip(outer, faces[outer].tolist())}
    actual = {(int(z), *face) for z, face in zip(m["surface_zones"], m["surface_faces"].tolist())}
    check(expected == actual and len(expected) == len(m["surface_zones"]))
    strain, bits = m["shear"], m["state_bits"]
    check(
        strain.shape == bits.shape == (32, n) and bits.dtype.kind in "iu" and strain.dtype.kind == "f"
    )
    check(np.isfinite(strain).all() and strain.min() >= 0 and bits.min() >= 0)
    states = state_codes(bits)
    for prefix, fields in (("section", section), ("surface", surface)):
        z = m[prefix + "_zones"]
        check(np.allclose(strain[:-1, z], fields["values"][:, :, 1], atol=1e-12))
        check(np.allclose(strain[-1, z], fields["final"][:, 1], atol=1e-12))
        check(np.array_equal(states[:-1, z], fields["values"][:, :, 2]))
        check(np.array_equal(states[-1, z], fields["final"][:, 2]))
    return levels


def cut_ranges(m):
    """Keep automatic color limits fixed while the cut moves."""
    ranges = {}
    for final, span in ((False, slice(0, -1)), (True, slice(-1, None))):
        disp = m["disp"][span]
        stress = m["szz"][span]
        z_peak = float(np.max(np.abs(disp[:, :, 2]))) * 1000
        ranges[final] = {
            0: (0, float(np.linalg.norm(disp, axis=2).max()) * 1000),
            1: (0, float(m["shear"][span].max())),
            3: (-z_peak, z_peak),
            4: (float(stress.min()), float(stress.max())),
        }
    return ranges


def cut_y(m, y, keep_high=True):
    """Return a closed, display-only surface. Never alter original solver arrays.

    The clipping plane is defined before deformation. Interpolate displacements
    along Y edges, while zone fields always come from the retained brick.
    """
    lo, mid, hi = m["levels"]
    if not lo < y < hi:
        raise ValueError("剖切位置必须位于模型厚度范围内")
    xyz = m["xyz"]
    c = m["bricks"]
    y0, y1 = xyz[c[:, :, 0], 1].T
    cap = np.flatnonzero(((y0 <= y) & (y < y1)) if keep_high else ((y0 < y) & (y <= y1)))
    front = c[cap, 0]
    back = c[cap, 1]
    # Replace only the removed end of each crossing edge with a cut vertex.
    ends, inside = (front, back) if keep_high else (back, front)
    outer = m["surface_faces"]
    ys = xyz[outer, 1]
    visible = ys.max(axis=1) > y if keep_high else ys.min(axis=1) < y
    cap_faces = ends if keep_high else ends[:, [0, 3, 2, 1]]
    quads = np.concatenate([outer[visible], cap_faces])
    z = np.concatenate([m["surface_zones"][visible], cap])
    start, nodes = np.unique(quads.ravel(), return_inverse=True)
    nodes = nodes.reshape(-1, 4)
    other = np.arange(len(xyz))
    other[ends.ravel()] = inside.ravel()
    end = other[start]
    ratio = np.zeros(len(start))
    moving = start != end
    src, dst = start[moving], end[moving]
    ratio[moving] = (y - xyz[src, 1]) / (xyz[dst, 1] - xyz[src, 1])
    coords = xyz[start].copy()
    coords[moving, 1] = y
    disp = m["disp"][:, start]
    disp[:, moving] += ratio[moving, None] * (m["disp"][:, dst] - m["disp"][:, src])
    faces = coords[nodes]
    values = np.empty((32, len(z), 4), dtype=float)
    values[:, :, 0] = np.linalg.norm(disp, axis=2)[:, nodes].mean(axis=2) * 1000
    values[:, :, 1] = m["shear"][:, z]
    values[:, :, 2] = state_codes(m["state_bits"][:, z])
    values[:, :, 3] = disp[:, :, 2][:, nodes].mean(axis=2) * 1000
    result = dict(
        faces=faces,
        nodes=nodes,
        centers=faces.mean(axis=1),
        ids=m["zone_ids"][z],
        stress=m["szz"][:, z],
        values=values[:-1],
        final=values[-1],
        point_disp=disp,
        source_nodes=m["point_ids"][np.column_stack((start, end))],
        weight=ratio,
        cap_start=len(z) - len(cap),
        cut_y=float(y),
        keep_high=keep_high,
    )
    if "cut_ranges" in m:
        result["cut_ranges"] = m["cut_ranges"]
    if "material" in m:
        result["material"] = m["material"][z]
    return result
