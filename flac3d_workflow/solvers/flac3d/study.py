"""FLAC3D study adapter. Recheck archived inputs and logs without running saved scripts."""

from dataclasses import asdict
import json
import math
import re
from pathlib import Path
import shutil
import tempfile

from ...core.grid import mesh_size
from .fos import run_fos, reduction_script, parse_bounds
from .model_generator import ModelGenerator
from .status import classify_log
from .strata import audit
from .summary import read_metrics


def study_case(spec, plan, path, executable, resolution, *, restore=False):
    params = asdict(spec)
    if not restore:
        # The version 7 console can replace non-ASCII command-line paths with '?'.
        # Preserve the original scripts and logs even when a solve fails.
        with tempfile.TemporaryDirectory(prefix="fw-") as tmp:
            case = Path(tmp) / "run"
            try:
                return run_fos(params, case, executable, resolution, 1800, plan=plan)
            except RuntimeError as exc:
                raise RuntimeError(str(exc).replace(str(case), str(path))) from exc
            finally:
                if case.exists():
                    shutil.copytree(case, path)

    def text(name):
        return (path / name).read_text(encoding="utf8")

    saved = json.loads(text("fos.json"))
    zones = math.prod(mesh_size(spec, plan))
    script = ModelGenerator("slope").set_params(**params).generate(plan).to_string()
    if (
        text("gravity/slope.dat").strip() != script.strip()
        or text("reduction.dat").strip() != reduction_script(spec.converge_ratio, resolution).strip()
        or saved.get("inputs") != json.loads(json.dumps(params))
        or saved.get("strata_si") != (json.loads(json.dumps(asdict(plan))) if plan else None)
        or saved.get("zones") != zones
        or saved.get("resolution") != resolution
    ):
        raise ValueError(f"{path.name} 的工程、分区、网格或求解精度与当前方案不符")
    base = text("gravity/solver.log")
    status, ratio = classify_log(base, 0)
    if (
        status != "converged"
        or not 0 <= ratio <= spec.converge_ratio
        or saved.get("gravity_ratio") != ratio
        or read_metrics(base).get("zones") != zones
    ):
        raise ValueError(f"{path.name} 的平衡日志未通过复核")
    audit(base, plan, zones)
    log = text("solver.log")
    if (
        classify_log(log, 0)[0] != "completed"
        or re.findall(r"^restored_zones=(\d+)$", log, re.M) != [str(zones)]
        or parse_bounds(log, resolution)
        != tuple(saved.get(k) for k in ("factor_of_safety", "stable", "unstable"))
    ):
        raise ValueError(f"{path.name} 的强度折减日志与记录不符")
    return saved
