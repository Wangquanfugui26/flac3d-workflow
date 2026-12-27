"""Process brick topology and screen shear localization in native FoS states."""
import csv
import json
import math
from pathlib import Path

import numpy as np

# Local gridpoint numbers for the FLAC3D brick, zero based, outward winding.
FACES = ((0, 1, 6, 3), (2, 5, 7, 4), (0, 3, 5, 2),
         (1, 4, 7, 6), (0, 2, 4, 1), (3, 6, 7, 5))


def surfaces(zones):
    """Separate external quads and full-face neighbors."""
    faces = {}
    neighbors = {i: set() for i in zones}
    for i, (_, _, cell) in zones.items():
        for local in FACES:
            quad = tuple(cell[k] for k in local)
            key = tuple(sorted(quad))
            if key in faces:
                j, _ = faces.pop(key)
                neighbors[i].add(j)
                neighbors[j].add(i)
            else:
                faces[key] = (i, quad)
    return list(faces.values()), neighbors


def screen(zones, neighbors, percentile):
    """Largest face-connected set with high shear strain and shear yield flags."""
    if not 0 < percentile < 100:
        raise ValueError("Percentile must lie strictly between 0 and 100")
    threshold = float(np.percentile([z[0] for z in zones.values()], percentile))
    pending = {i for i, (strain, state, _) in zones.items()
               if state & 5 and strain >= threshold and strain > 0}
    largest = set()
    while pending:
        stack = [min(pending)]
        group = set()
        while stack:
            i = stack.pop()
            if i in pending:
                pending.remove(i)
                group.add(i)
                stack.extend(neighbors[i] & pending)
        if len(group) > len(largest):
            largest = group
    return threshold, largest if len(largest) >= 2 else set()


def write_fields(output, nodes, zones, state, factor, percentile):
    from .viz.fields import render

    faces, neighbors = surfaces(zones)
    threshold, band = screen(zones, neighbors, percentile)
    x_min = min(p[0] for p in nodes.values())
    x_max = max(p[0] for p in nodes.values())
    z_min = min(p[2] for p in nodes.values())
    points = [nodes[j] for i in band for j in zones[i][2]]
    contact = [label for label, axis, bound in (
        ("left", 0, x_min), ("right", 0, x_max), ("base", 2, z_min))
        if any(p[axis] == bound for p in points)]
    summary = dict(boundary_contact=contact, state=state, trial_factor=factor, nodes=len(nodes), zones=len(zones),
                   percentile=percentile, threshold=threshold, candidate_zones=len(band),
                   shear_now=sum(bool(z[1] & 1) for z in zones.values()),
                   tension_now=sum(bool(z[1] & 2) for z in zones.values()),
                   peak_displacement_mm=max(math.dist(p[3:], (0, 0, 0)) for p in nodes.values()) * 1000,
                   peak_shear_increment=max(z[0] for z in zones.values()))
    output.mkdir(parents=True)
    with (output / "nodes.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(["node", "x_m", "y_m", "z_m", "ux_m", "uy_m", "uz_m"])
        for i, p in nodes.items():
            writer.writerow([i, *p])
    with (output / "zones.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(["zone", "shear_increment", "state_bits", "candidate",
                         "x_m", "y_m", "z_m", *[f"node_{i+1}" for i in range(8)]])
        for i, (strain, flags, cell) in zones.items():
            center = np.mean([nodes[j][:3] for j in cell], axis=0)
            writer.writerow([i, strain, flags, int(i in band), *center, *cell])
    render(output, nodes, zones, faces, band, summary)
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    return summary


def __getattr__(name):
    if name in {"parse_fields", "export_case", "EXPORT"}:
        from .solvers.flac3d import fields
        return getattr(fields, name)
    raise AttributeError(name)
