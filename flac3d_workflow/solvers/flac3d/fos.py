"""Native FLAC3D 7 strength reduction for homogeneous and layered slopes."""

import json
import math
from pathlib import Path
import re

from ...core.slope import SlopeSpec
from .model_generator import ModelGenerator, mesh_size
from .runner import FLAC3DRunner, SolverConfig
from .summary import read_metrics
from .strata import audit


def reduction_script(ratio, resolution):
    return f"""model restore 'gravity/slope'
[io.out('restored_zones=' + string(zone.num))]
model factor-of-safety ratio-average {ratio} resolution {resolution} filename 'sr'
[io.out('workflow_fos=' + string(global.fos))]
model restore 'sr-Stable'
[io.out('stable=' + string(global.fos))]
model restore 'sr-Unstable'
[io.out('unstable=' + string(global.fos))]
program quit
"""


def parse_bounds(log, resolution):
    """Read full FISH output lines only. The native estimate can be an endpoint."""
    values = {}
    for key in ("workflow_fos", "stable", "unstable"):
        matches = re.findall(rf"^{key}=([^\r\n]*)$", log, re.M)
        if len(matches) != 1:
            raise ValueError(f"Expected one {key} marker")
        value = float(matches[0])
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid {key}")
        values[key] = value
    fos, low, high = values["workflow_fos"], values["stable"], values["unstable"]
    if not low <= fos <= high or not 0 < high - low <= resolution + 1e-10:
        raise ValueError("Invalid or unresolved strength reduction bracket")
    displayed = re.findall(r"^--- Factor of Safety is\s*:\s*([\d.]+)\s*$", log, re.M)
    if len(displayed) != 1 or abs(float(displayed[0]) - fos) > 0.0051:
        raise ValueError("Native summary missing or inconsistent with FISH")
    if not log.rstrip().endswith("flac3d>program quit"):
        raise ValueError("Incomplete reduction log")
    return fos, low, high


def run_fos(params, output_dir, executable, resolution=0.01, timeout=600, *, plan=None):
    """Run gravity first. Never reduce a failed case or reuse an old save."""
    if not isinstance(params, dict) or not params or not all(isinstance(k, str) for k in params):
        raise ValueError("Provide a nonempty slope configuration")
    if type(resolution) not in (int, float) or not 0.001 <= resolution <= 0.05:
        raise ValueError("Resolution must be between 0.001 and 0.05")
    if type(timeout) is not int or timeout <= 0:
        raise ValueError("Timeout must be a positive integer")
    spec = SlopeSpec.from_mapping(params)
    model = ModelGenerator(template="slope").set_params(**params).generate(plan)
    root = Path(output_dir).resolve()
    root.mkdir(parents=True, exist_ok=False)
    gravity = root / "gravity"
    gravity.mkdir()
    model.save(str(gravity / "slope.dat"))
    runner = FLAC3DRunner(SolverConfig(flac3d_path=str(executable), timeout_seconds=timeout))
    base = runner.run_script(str(gravity / "slope.dat"))
    if base.status != "converged" or not (gravity / "slope.sav").is_file():
        raise RuntimeError(f"Gravity stage: {base.status}. Reduction skipped. {base.error_message}")
    ratio = spec.converge_ratio
    zones = math.prod(mesh_size(spec, plan))
    audit(base.log_content, plan, zones)
    if read_metrics(base.log_content).get("zones") != zones or not 0 <= base.ratio <= ratio:
        raise ValueError("Unexpected gravity mesh or force ratio")
    script = root / "reduction.dat"
    script.write_text(reduction_script(ratio, resolution), encoding="ascii")
    result = runner.run_script(str(script))
    if not result.success:
        raise RuntimeError(f"Reduction failed: {result.error_message}")
    if re.findall(r"^restored_zones=(\d+)$", result.log_content, re.M) != [str(zones)]:
        raise ValueError("Restored mesh could not be verified")
    for state in ("Init", "Stable", "Unstable"):
        save = root / f"sr-{state}.sav"
        if not save.is_file() or not save.stat().st_size:
            raise ValueError(f"Missing or empty {save.name}")
    fos, low, high = parse_bounds(result.log_content, resolution)
    report = dict(
        factor_of_safety=fos,
        stable=low,
        unstable=high,
        resolution=resolution,
        zones=zones,
        gravity_ratio=base.ratio,
        inputs=params,
        method="FLAC3D 7 model factor-of-safety",
        scope="Teaching model only. No engineering safety assessment.",
    )
    if plan:
        from dataclasses import asdict

        report["strata_si"] = asdict(plan)
    (root / "fos.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )
    return report
