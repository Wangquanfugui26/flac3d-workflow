"""Extract brick topology and screen shear localization in native FoS states."""
import json
import math
from pathlib import Path
import shutil
import tempfile

import numpy as np

from .runner import FLAC3DRunner, SolverConfig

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
    nodes, zones, meta = parse_records(log)
    if (not log.rstrip().endswith("flac3d>program quit")
            or meta.get("nodes") != len(nodes) or meta.get("zones") != len(zones)
            or len(zones) != expected or meta.get("factor") != factor
            or not math.isfinite(factor) or factor <= 0):
        raise ValueError("Incomplete export or save does not match fos.json")
    return nodes, zones


def parse_records(log):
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
    if not nodes or not zones:
        raise ValueError("Incomplete export or save does not match fos.json")
    if not np.isfinite(list(nodes.values())).all():
        raise ValueError("Nonfinite gridpoint value")
    for strain, state, cell in zones.values():
        if (not math.isfinite(strain) or strain < 0 or state < 0
                or not all(idx in nodes for idx in cell)):
            raise ValueError("Invalid zone data")
    return nodes, zones, meta


def export_case(case, output, executable, state="unstable", percentile=85, timeout=120):
    from ...fields import write_fields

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
    return write_fields(output, nodes, zones, state, info[state], percentile)
