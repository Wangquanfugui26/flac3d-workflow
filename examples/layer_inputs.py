"""Generate editable classroom comparisons plus an original three-line DXF."""

import json
from pathlib import Path
import sys

import ezdxf

from flac3d_workflow.cases import defaults, prepare
from flac3d_workflow.examples import layered_case


def generate(directory):
    directory.mkdir(parents=True, exist_ok=False)
    for key in ("base", "equal", "weak", "fitted", "refined", "weathered", "road"):
        if key == "base":
            kind, raw = "slope", dict(defaults("slope"), name="四台阶均质对照", density_level="粗")
        else:
            kind, raw = layered_case(key)
        prepare(kind, raw)
        (directory / (key + ".json")).write_text(
            json.dumps(dict(kind=kind, params=raw), ensure_ascii=False, indent=2), encoding="utf8"
        )
    doc = ezdxf.new()
    doc.units = 6
    for name, pts in [
        ("Surface", [(500, 100), (519, 119), (530, 119), (551, 140), (560, 140)]),
        ("Bedrock", [(480, 87), (580, 117)]),
        ("Seam", [(480, 90), (580, 120)]),
    ]:
        doc.layers.add(name)
        doc.modelspace().add_lwpolyline(pts, dxfattribs={"layer": name})
    doc.saveas(directory / "profile-09.dxf")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python examples/layer_inputs.py NEW_DIRECTORY")
    generate(Path(sys.argv[1]))
