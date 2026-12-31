"""Portable, versioned post-processing workspace. No solver or native save files."""

import json
import math
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import numpy as np

from .bookmarks import bounds, same_bounds, validate as validate_camera
from .comparison_view import read_result
from .core.comparison import Pair
from .core.section import cut_axis
from .cut_view import plane_coordinate
from .inspection import FACTORS
from .monitor import METRICS
from .viewport import DASH, DIVISIONS, LAYERS, RAMPS

# Only the arrays needed to reconstruct a full, uncut result are stored.
ARRAYS = {
    "section.npz": ("xy", "steps", "values", "final"),
    "surface.npz": ("faces", "values", "final"),
    "motion.npz": (
        "xyz",
        "point_ids",
        "zone_ids",
        "disp",
        "szz",
        "section_faces",
        "surface_faces",
        "section_zones",
        "surface_zones",
        "bricks",
        "state_bits",
        "shear",
    ),
    "strata.npz": ("zones", "labels"),
}
FLAGS = ("grid", "mesh", "vectors", "outline", "picking", "compare")
# Size bound on expansion, including both cases. The inner NPZ files use stored arrays.
MAX_BYTES = 1024**3


def require(ok, field):
    if not ok:
        raise ValueError("工作区数据无效 · " + field)


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate_state(state, records):
    """Perform all fallible checks before the current document is replaced."""
    require(state.get("format") == "flac3d-workflow/1", "版本")
    require(
        len(records) in (1, 2) and type(state["count"]) is int and state["count"] == len(records),
        "工况数",
    )
    for case in records:
        case.check()
    for key, choices in (
        ("active", range(len(records))),
        ("mode", (1, 2)),
        ("frame", range(31)),
        ("layer", range(len(LAYERS))),
        ("divisions", DIVISIONS),
    ):
        require(type(state[key]) is int and state[key] in choices, key)
    require(all(type(state[k]) is bool for k in FLAGS), "显示选项")
    require(state["factor"] in FACTORS and state["metric"] in METRICS, "测点或变形倍数")
    require(state["ramp"] in (*RAMPS, "自定义") and state["pattern"] in DASH, "色阶或网格")
    colors = (*state["colors"], *state["custom"], state["mesh_color"])
    require(
        len(state["colors"]) == 3
        and 2 <= len(state["custom"]) <= 24
        and all(isinstance(c, str) and re.fullmatch("#[0-9a-fA-F]{6}", c) for c in colors),
        "颜色",
    )
    for layer, (a, b) in state["limits"].items():
        require(
            layer in ("0", "1", "3", "4")
            and number(a)
            and number(b)
            and a < b
            and math.isfinite(b - a),
            "色阶范围",
        )
    probes = state["probes"]
    require(
        isinstance(probes, list)
        and all(isinstance(p, list) and len(p) == 2 and all(map(number, p)) for p in probes),
        "测点",
    )
    selected = state["point"]
    require(
        type(selected) is int and (0 <= selected < len(probes) if probes else selected == -1),
        "当前测点",
    )
    view = state["camera"]
    validate_camera({"工作区": view})
    if "cut" in view:
        require(
            all(same_bounds(view["cut"]["bounds"], bounds(r.volume)) for r in records), "切面坐标范围"
        )
    if len(records) == 2:
        pair = Pair(*records)
        pair.probes = probes
        return pair
    require(records[0].raw.get("probes", []) == probes, "当前工况测点")


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf8")


def save_workspace(path, state, records):
    """Always stage in the destination filesystem. A failed write preserves the old file."""
    path = Path(path)
    require(path.suffix.lower() == ".fwz", "文件名应以 .fwz 结尾")
    validate_state(state, records)
    with TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "workspace.fwz"
        block = Path(tmp) / "block.npz"
        with ZipFile(stage, "w", compression=ZIP_DEFLATED, compresslevel=2) as archive:
            archive.writestr("workspace.json", _json(state))
            for letter, case in zip("AB", records):
                prefix = letter + "/"
                archive.writestr(prefix + "inputs.json", _json({"kind": case.kind, "params": case.raw}))
                archive.writestr(prefix + "summary.json", _json(case.stats))
                fields = {
                    "section.npz": case.data,
                    "surface.npz": case.volume,
                    "motion.npz": case.motion,
                }
                if case.raw.get("strata"):
                    fields["strata.npz"] = {
                        "zones": case.motion["zone_ids"],
                        "labels": case.motion["material"],
                    }
                for name, source in fields.items():
                    arrays = {k: source[k] for k in ARRAYS[name]}
                    require(all(v.dtype.kind in "iuf" for v in arrays.values()), name)
                    np.savez(block, **arrays)
                    archive.write(block, prefix + name)
            require(sum(item.file_size for item in archive.infolist()) <= MAX_BYTES, "展开后超过 1 GiB")
        os.replace(stage, path)


def read_workspace(path):
    """Read only known filenames into a private staging directory, then release it."""
    path = Path(path)
    cases = []
    with ZipFile(path) as archive, TemporaryDirectory() as tmp:
        members = archive.infolist()
        require(
            len(members) == len(set(archive.namelist()))
            and sum(m.file_size for m in members) <= MAX_BYTES,
            "文件目录或容量",
        )
        state = json.loads(archive.read("workspace.json"))
        count = state["count"]
        require(type(count) is int and count in (1, 2), "工况数")
        wanted = {"workspace.json"}
        for letter in "AB"[:count]:
            root = Path(tmp) / letter
            root.mkdir()
            names = ["inputs.json", "summary.json", "motion.npz", "surface.npz", "section.npz"]
            if letter + "/strata.npz" in archive.namelist():
                names.append("strata.npz")
            for name in names:
                key = letter + "/" + name
                wanted.add(key)
                # Names are constants above, never paths supplied by the archive.
                with archive.open(key) as src, (root / name).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                if name in ARRAYS:
                    with ZipFile(root / name) as block:
                        expected = sorted(k + ".npy" for k in ARRAYS[name])
                        require(
                            sorted(block.namelist()) == expected
                            and all(m.compress_type == ZIP_STORED for m in block.infolist()),
                            name,
                        )
            result = read_result(root)
            require(bool(result.raw.get("strata")) == ("strata.npz" in names), "材料记录")
            result.path = path / ("工况 " + letter)
            cases.append(result)
        require(wanted == set(archive.namelist()), "工作区文件列表")
    pair = validate_state(state, cases)
    # Check that the active cut can be reconstructed before replacing the open document.
    cut = state["camera"].get("cut")
    if cut:
        case = cases[state["active"]]
        pos = plane_coordinate(case.volume, case.motion, cut["axis"], cut["percent"])
        cut_axis(case.motion, cut["axis"], pos, cut["keep_high"])
    return state, cases, pair
