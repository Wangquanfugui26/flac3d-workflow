"""Adapter for a separately installed FLAC3D console."""

from pathlib import Path
from typing import Iterable, Optional

from .. import Backend
from .model_generator import ModelGenerator
from .runner import BatchSolver, FLAC3DRunner, SolverConfig, SolverResult
from .fos import run_fos
from .study import study_case


def generate(template: str, params: dict, output: Path) -> None:
    ModelGenerator(template).set_params(**params).generate().save(str(output))


def solve(script: str, output: Path, executable: Optional[str], timeout: int) -> SolverResult:
    config = SolverConfig(executable or SolverConfig.flac3d_path, timeout_seconds=timeout)
    return FLAC3DRunner(config).run_script(script, str(output))


def batch(
    template: str, cases: Iterable[dict], root: Path, executable: Optional[str], timeout: int
) -> dict:
    if root.exists() and (any(root.glob("model_*")) or (root / "summary.csv").exists()):
        raise ValueError("Existing batch files found. Choose a new --output-dir.")
    solver = BatchSolver(executable or SolverConfig.flac3d_path)
    solver.config.timeout_seconds = timeout
    root.mkdir(parents=True, exist_ok=True)
    for idx, params in enumerate(cases):
        script = root / f"model_{idx:03d}.dat"
        generate(template, params, script)
        solver.add_model(str(script), params)
    solver.run(root)
    return solver.summary()


def export_fields(case, output, executable, state, percentile, timeout):
    from .fields import export_case

    return export_case(case, output, executable, state, percentile, timeout)


def workstation(*args, **kwargs):
    from .workstation import run

    return run(*args, **kwargs)


backend = Backend(
    tuple(ModelGenerator.SUPPORTED_TEMPLATES),
    "model.dat",
    generate,
    solve,
    batch,
    run_fos,
    export_fields,
    workstation,
    study_case,
)
