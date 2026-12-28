"""Structured XZ meshes shared by preview and solver input."""

import numpy as np


def base_columns(spec):
    if spec.top_inclusive:
        return [10] + [5, 3] * (len(spec.platforms) - 1) + [5, max(2, round(spec.platforms[-1] / 2))]
    if not spec.terrain:
        return [10] + [5, 3] * len(spec.platforms) + [10]
    pts = spec.profile
    return [max(1, round((b[0] - a[0]) * 32 / spec.width)) for a, b in zip(pts, pts[1:])]


def columns(spec):
    return [max(1, round(n * (0.65, 1, 1.35)[spec.density_level])) for n in base_columns(spec)]


def mesh_size(spec, plan=None):
    if spec.terrain:
        nx, nz = sum(columns(spec)), 14
    elif spec.platforms:
        # Ten columns per margin, five per incline and three per platform.
        nx, nz = sum(columns(spec)), 20
    else:
        nx, nz = 12, 8
    if spec.terrain or spec.platforms:
        nz = round(nz * (0.7, 1, 1.3)[spec.density_level])
    if plan and plan.fitted:
        nz = sum(layer.rows for layer in plan.layers)
    return tuple(n * spec.mesh_scale for n in (nx, 2, nz))


def roadway_grid(p):
    # Anchor the opening edges, vary spacing independently inside and outside.
    w, h = p["width"] // 2, p["height"] // 2
    level = p["density_level"]
    r = p["shape"] == "圆形"

    def axis(a):
        inner = max(1, round(a * (0.75, 1, 1.5)[level]))
        if r:
            inner = max(inner, (3, 5, 7)[level])
        outer = max(6, round((20 - a) * (0.65, 1, 1.25)[level]))
        return inner + outer, inner

    nx, ix = axis(w)
    nz, iz = axis(h)
    return nx, nz, ix, iz


def preview(p, plan=None):
    """Return a mid-section in model coordinates, excluding the excavation."""
    if isinstance(p, dict):
        nx, nz, ix, iz = roadway_grid(p)

        def axis(n, i, a):
            t = np.arange(-n, n + 1)
            k = t.clip(-i, i)
            return k * (a / i) + (t - k) * (20 - a) / (n - i)

        r = p["width"] / 2
        x, z = np.meshgrid(axis(nx, ix, r), axis(nz, iz, p["height"] / 2))
        if p["shape"] == "圆形":
            rr = np.maximum(abs(x), abs(z))
            factor = 1 + (2 - rr / r).clip(0, 1) * (rr / np.maximum(np.hypot(x, z), 1e-12) - 1)
            x, z = x * factor, z * factor
        grid = np.stack([x + 20, z + 20], axis=-1)
        keep = np.ones((2 * nz, 2 * nx), bool)
        keep[nz - iz : nz + iz, nx - ix : nx + ix] = False
    else:
        nx, _, nz = mesh_size(p, plan)
        breaks = np.cumsum([0] + columns(p)) * p.mesh_scale
        x, top = [np.interp(np.arange(nx + 1), breaks, v) for v in np.array(p.profile).T]
        z = (
            plan.vertical_grid(x, top)
            if plan and plan.fitted
            else np.linspace(0, 1, nz + 1)[:, None] * top
        )
        grid = np.stack([np.broadcast_to(x, z.shape), z], axis=-1)
        keep = np.ones((nz, nx), bool)
    return np.stack([grid[:-1, :-1], grid[:-1, 1:], grid[1:, 1:], grid[1:, :-1]], axis=2)[keep]


def extrude(xz, depth, owners=False):
    front = np.insert(xz, 1, 0, axis=2)
    shift = np.array([0, depth, 0])
    edges = {}
    for i, quad in enumerate(front):
        for j in range(4):
            a, b = quad[j - 1], quad[j]
            if edges.pop((tuple(b), tuple(a)), None) is None:
                edges[tuple(a), tuple(b)] = (i, [b, a, a + shift, b + shift])
    sides, quads = zip(*edges.values())
    faces = np.concatenate([front, front[:, ::-1] + shift, quads])
    ids = np.arange(len(front))
    return (faces, np.concatenate([ids, ids, sides])) if owners else faces
