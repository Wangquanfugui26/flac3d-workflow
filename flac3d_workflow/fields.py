"""Extract brick topology and screen shear localization in native FoS states."""
import csv
import json
import math
from pathlib import Path
import shutil
import tempfile

import numpy as np

from .runner import FLAC3DRunner, SolverConfig

# Local gridpoint numbers for the FLAC3D brick, zero based, outward winding.
FACES = ((0, 1, 6, 3), (2, 5, 7, 4), (0, 3, 5, 2),
         (1, 4, 7, 6), (0, 2, 4, 1), (3, 6, 7, 5))
EXPORT = """model restore 'source'
[io.out('factor=' + string(global.fos))]
[io.out('nodes=' + string(gp.num))]
[io.out('zones=' + string(zone.num))]
fish define export_fields
    loop foreach local g gp.list
        local p = gp.pos(g)
        local u = gp.disp(g)
        io.out(string.build('P,%1,%2,%3,%4,%5,%6,%7',gp.id(g),p->x,p->y,p->z,u->x,u->y,u->z))
    endloop
    loop foreach local z zone.list
        local row = string.build('Z,%1,%2,%3',zone.id(z),zone.strain.shear.inc(z),zone.state(z,false))
        loop local j (1,8)
            row = row + ',' + string(gp.id(zone.gp(z,j)))
        endloop
        io.out(row)
    endloop
end
[export_fields]
program quit
"""


def parse_fields(log, expected, factor):
    """Reject incomplete or mismatched saves before drawing any results."""
    nodes, zones, meta = {}, {}, {}
    for line in log.splitlines():
        if line.startswith(("nodes=", "zones=", "factor=")):
            key, value = line.split("=", 1)
            if key in meta:
                raise ValueError("Duplicate export header")
            meta[key] = float(value)
        elif line.startswith("P,"):
            _, idx, *values = line.split(",")
            if int(idx) in nodes or len(values) != 6:
                raise ValueError("Invalid gridpoint record")
            nodes[int(idx)] = tuple(map(float, values))
        elif line.startswith("Z,"):
            _, idx, strain, state, *ids = line.split(",")
            cell = tuple(map(int, ids))
            if int(idx) in zones or len(cell) != 8 or len(set(cell)) != 8:
                raise ValueError("Invalid brick record")
            zones[int(idx)] = (float(strain), int(state), cell)
    if (not log.rstrip().endswith("flac3d>program quit") or not nodes or not zones
            or meta.get("nodes") != len(nodes) or meta.get("zones") != len(zones)
            or len(zones) != expected or meta.get("factor") != factor
            or not math.isfinite(factor) or factor <= 0):
        raise ValueError("Incomplete export or save does not match fos.json")
    if not np.isfinite(list(nodes.values())).all():
        raise ValueError("Nonfinite gridpoint value")
    for strain, state, cell in zones.values():
        if (not math.isfinite(strain) or strain < 0 or state < 0
                or not all(idx in nodes for idx in cell)):
            raise ValueError("Invalid zone data")
    return nodes, zones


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


def export_case(case, output, executable, state="unstable", percentile=85, timeout=120):
    from .viz.fields import render

    case, output = Path(case), Path(output)
    if state not in ("stable", "unstable") or timeout <= 0 or not 0 < percentile < 100:
        raise ValueError("Invalid state, timeout or percentile")
    info = json.loads((case / "fos.json").read_text(encoding="utf8"))
    if output.exists():
        raise FileExistsError("Choose a new output directory")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        shutil.copyfile(case / f"sr-{state.title()}.sav", folder / "source.sav")
        script = folder / "fields.dat"
        script.write_text(EXPORT, encoding="ascii")
        result = FLAC3DRunner(SolverConfig(str(executable), timeout_seconds=timeout)).run_script(str(script))
        if not result.success:
            raise RuntimeError(f"Field extraction failed ({result.status}): {result.log_content[-400:]}")
        nodes, zones = parse_fields(result.log_content, info["zones"], info[state])
    faces, neighbors = surfaces(zones)
    threshold, band = screen(zones, neighbors, percentile)
    x_min = min(p[0] for p in nodes.values())
    x_max = max(p[0] for p in nodes.values())
    z_min = min(p[2] for p in nodes.values())
    points = [nodes[j] for i in band for j in zones[i][2]]
    contact = [label for label, axis, bound in (
        ("left", 0, x_min), ("right", 0, x_max), ("base", 2, z_min))
        if any(p[axis] == bound for p in points)]
    summary = dict(boundary_contact=contact, state=state, trial_factor=info[state], nodes=len(nodes), zones=len(zones),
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
