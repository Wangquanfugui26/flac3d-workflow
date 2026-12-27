"""Tests for runner module — FLAC3D execution and batch solving."""

import pytest
import tempfile
from pathlib import Path

from flac3d_workflow.runner import FLAC3DRunner, SolverConfig, BatchSolver, SolverResult


class TestFLAC3DRunner:
    """Test FLAC3D execution control."""

    def test_solver_config_defaults(self):
        """Test default solver configuration."""
        config = SolverConfig()

        assert config.flac3d_path == "flac3d.exe"
        assert config.timeout_seconds == 3600
        assert config.memory_gb == 4.0
        assert config.threads == 4

    def test_run_script_nonexistent_file(self):
        """Test running with non-existent script file."""
        runner = FLAC3DRunner()
        result = runner.run_script("nonexistent_script.fis")

        assert not result.success
        assert "not found" in result.error_message.lower()

    def test_solver_result_dataclass(self):
        """Test SolverResult dataclass."""
        result = SolverResult(
            script_path="/path/to/script.fis",
            output_dir="/path/to/output",
            success=True,
            exit_code=0,
            duration_seconds=12.5,
        )

        assert result.success
        assert result.duration_seconds == 12.5
        assert result.exit_code == 0


class TestBatchSolver:
    """Test batch solving."""

    def test_add_model(self):
        """Test adding models to batch."""
        solver = BatchSolver()
        solver.add_model("/path/to/model1.fis", {"cohesion": 25e3})
        solver.add_model("/path/to/model2.fis", {"cohesion": 30e3})

        assert len(solver._models) == 2

    def test_batch_summary_empty(self):
        """Test summary with no results."""
        solver = BatchSolver()
        summary = solver.summary()

        assert summary["total"] == 0
        assert summary["success"] == 0
        assert summary["failure"] == 0

    def test_batch_solver_init(self):
        """Test batch solver initialization."""
        solver = BatchSolver(flac3d_path="C:/FLAC3D/flac3d.exe", max_workers=2)

        assert solver.config.flac3d_path == "C:/FLAC3D/flac3d.exe"
        assert solver.max_workers == 2