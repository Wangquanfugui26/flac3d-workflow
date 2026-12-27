from dataclasses import dataclass
from typing import Optional


@dataclass
class SolverResult:
    """Result from a single solve run."""
    script_path: str
    output_dir: str
    success: bool
    exit_code: int = 0
    duration_seconds: float = 0.0
    log_content: str = ""
    error_message: str = ""
    status: str = "solver_error"
    ratio: Optional[float] = None
