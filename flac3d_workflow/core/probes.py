"""Sample the undeformed XZ section of each case independently."""

import csv

import numpy as np


def locate(quads, x, z):
    """First containing convex face in archive order, including its edges."""
    delta = np.roll(quads, -1, axis=1) - quads
    offset = np.array([x, z]) - quads
    cross = delta[:, :, 0] * offset[:, :, 1] - delta[:, :, 1] * offset[:, :, 0]
    found = np.flatnonzero((cross.min(axis=1) >= -1e-8) | (cross.max(axis=1) <= 1e-8))
    if len(found):
        return int(found[0])


def sample(data, motion, point):
    """Return the face index and replay columns, excluding the separate end state."""
    idx = locate(data["xy"], *point)
    if idx is None:
        return None
    values = data["values"][:, idx]
    if motion:
        nodes = data["nodes"][idx]
        horizontal = motion["disp"][:-1, nodes, 0].mean(axis=1) * 1000
        values = np.column_stack((values, data["stress"][:-1, idx], horizontal))
    return idx, values


def paired_samples(pair, index):
    target = pair.probes[index]
    return tuple(sample(c.data, c.motion, target) for c in pair.cases)


def write_pair_csv(stream, pair, index):
    """Emit both series, preserving gaps and the actual cell selected in each mesh."""
    out = csv.writer(stream)
    out.writerow(
        [
            "point",
            "case",
            "step",
            "x_m",
            "z_m",
            "replay_factor",
            "status",
            "zone_id",
            "face_x_m",
            "face_y_m",
            "face_z_m",
            "disp_mm",
            "disp_z_mm",
            "shear_increment",
            "stress_zz_MPa",
            "disp_x_mm",
        ]
    )
    samples = paired_samples(pair, index)
    for j, step in enumerate(pair.cases[0].data["steps"]):
        for label, case, record in zip("AB", pair.cases, samples):
            factor = "" if case.road else case.stats["factor"]
            row = [f"M{index + 1}", label, step, *pair.probes[index], factor]
            if record is None:
                out.writerow(row + ["no_cell"] + [""] * 9)
                continue
            idx, values = record
            face = case.data["centers"][idx]
            v = values[j]
            out.writerow(row + ["ok", case.data["ids"][idx], *face, v[0], v[3], v[1], v[4], v[5]])
