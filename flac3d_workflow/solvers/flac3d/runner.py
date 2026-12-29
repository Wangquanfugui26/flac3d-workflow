"""FLAC3D execution control and batch solving."""

import subprocess
import tempfile
from contextlib import contextmanager
import shutil
import time
from dataclasses import dataclass
from typing import Any, Optional
from pathlib import Path

from ...core.result import SolverResult
from .status import classify_log
from .summary import write_summary


@dataclass
class SolverConfig:
    """Configuration for FLAC3D solver execution."""

    flac3d_path: str = "flac3d.exe"
    working_dir: str = "."
    timeout_seconds: int = 3600
    memory_gb: float = 4.0
    threads: int = 4
    save_interval: int = 100
    log_level: str = "info"


class FLAC3DRunner:
    """Execute FLAC3D simulations."""

    def __init__(self, config: Optional[SolverConfig] = None) -> None:
        self.config = config or SolverConfig()

    def run_script(self, script_path: str, output_dir: Optional[str] = None) -> SolverResult:
        """Execute a single FLAC3D script."""
        script_path = Path(script_path).resolve()
        if not script_path.exists():
            return SolverResult(
                script_path=str(script_path),
                output_dir=output_dir or str(script_path.parent),
                success=False,
                error_message=f"Script not found: {script_path}",
            )

        output_dir = Path(output_dir or script_path.parent)
        output_dir.mkdir(parents=True, exist_ok=True)

        local = output_dir.resolve() / script_path.name
        if local != script_path:
            shutil.copyfile(script_path, local)
        start_time = time.time()

        try:
            with self._script_argument(local) as argument:
                result = subprocess.run(
                    self._build_command(argument, output_dir),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    capture_output=True,
                    text=True,
                    errors="replace",
                    stdin=subprocess.DEVNULL,
                    timeout=self.config.timeout_seconds,
                    cwd=str(output_dir),
                )
            duration = time.time() - start_time

            log = result.stdout + result.stderr
            (output_dir / "solver.log").write_text(log, encoding="utf8")
            status, ratio = classify_log(log, result.returncode)
            ok = status in ("converged", "completed")
            return SolverResult(
                script_path=str(script_path),
                output_dir=str(output_dir),
                success=ok,
                exit_code=result.returncode,
                duration_seconds=duration,
                log_content=log,
                status=status,
                ratio=ratio,
                error_message="" if ok else f"{status} (see {output_dir / 'solver.log'})",
            )

        except subprocess.TimeoutExpired as exc:
            log = "".join(
                part.decode("utf8", errors="replace") if isinstance(part, bytes) else part
                for part in (exc.stdout, exc.stderr)
                if part
            )
            (output_dir / "solver.log").write_text(log, encoding="utf8")
            status = "solver_error" if classify_log(log, 0)[0] == "solver_error" else "timeout"
            return SolverResult(
                script_path=str(script_path),
                output_dir=str(output_dir),
                success=False,
                exit_code=-1,
                log_content=log,
                status=status,
                error_message=f"{status} after {self.config.timeout_seconds}s (see solver.log)",
                duration_seconds=time.time() - start_time,
            )
        except FileNotFoundError:
            return SolverResult(
                script_path=str(script_path),
                output_dir=str(output_dir),
                success=False,
                error_message=f"FLAC3D executable not found: {self.config.flac3d_path}",
            )

    @contextmanager
    def _script_argument(self, local: Path):
        # The V7 console loses non-ASCII command-line characters. Python already
        # sets the working directory with Unicode APIs, so only pass a basename.
        if str(local).isascii() or "console" not in Path(self.config.flac3d_path).stem.lower():
            yield local
        elif local.name.isascii():
            yield Path(local.name)
        else:
            suffix = local.suffix if local.suffix.isascii() else ".dat"
            with tempfile.NamedTemporaryFile(
                dir=local.parent, prefix="fw-", suffix=suffix, delete=False
            ) as f:
                temp = Path(f.name)
            try:
                shutil.copyfile(local, temp)
                yield Path(temp.name)
            finally:
                temp.unlink(missing_ok=True)

    def _build_command(self, script_path: Path, output_dir: Path) -> list[str]:
        """Build FLAC3D command line arguments."""
        if "console" in Path(self.config.flac3d_path).stem.lower():
            return [self.config.flac3d_path, str(script_path)]
        cmd = [
            self.config.flac3d_path,
            str(script_path),
            f"-m{self.config.memory_gb}",
            f"-t{self.config.threads}",
        ]
        if self.config.log_level != "info":
            cmd.append(f"-{self.config.log_level[0]}")
        return cmd


class BatchSolver:
    """Batch solve multiple FLAC3D models with parameter variations."""

    def __init__(self, flac3d_path: str = "flac3d.exe", max_workers: int = 1) -> None:
        self.config = SolverConfig(flac3d_path=flac3d_path)
        self.runner = FLAC3DRunner(self.config)
        self.max_workers = max_workers
        self._models: list[tuple[str, dict[str, Any]]] = []
        self._results: list[SolverResult] = []

    def add_model(self, script_path: str, param_set: Optional[dict] = None) -> "BatchSolver":
        """Add a model to the batch queue."""
        self._models.append((script_path, param_set or {}))
        return self

    def run(self, root="batch_results") -> list[SolverResult]:
        """Execute models sequentially and write a summary including failed cases."""
        self._results = []

        for idx, (script_path, params) in enumerate(self._models):
            output_dir = str(Path(root) / f"model_{idx:03d}")
            result = self.runner.run_script(script_path, output_dir)
            self._results.append(result)

        write_summary(root, self._models, self._results)
        return self._results

    @property
    def results(self) -> list[SolverResult]:
        return self._results

    @property
    def success_count(self) -> int:
        return sum(1 for r in self._results if r.success)

    @property
    def failure_count(self) -> int:
        return sum(1 for r in self._results if not r.success)

    def summary(self) -> dict[str, Any]:
        """Generate batch solve summary."""
        return {
            "total": len(self._results),
            "success": self.success_count,
            "failure": self.failure_count,
            "total_duration": sum(r.duration_seconds for r in self._results),
            "results": [
                {
                    "script": r.script_path,
                    "success": r.success,
                    "duration": r.duration_seconds,
                    "error": r.error_message,
                }
                for r in self._results
            ],
        }
