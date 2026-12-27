from pathlib import Path
from subprocess import CompletedProcess

import pytest
from flac3d_workflow.core import ModelGenerator
from flac3d_workflow.runner import FLAC3DRunner, SolverConfig
from flac3d_workflow.cli.report import write_report

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "crest.his"


@pytest.mark.parametrize("params", [
    {"angle": 0}, {"angle": 90}, {"width": 10}, {"height": float("nan")},
    {"max_steps": 1.2}, {"poisson": .5}, {"cohesion": -1}, {"angl": 50},
])
def test_invalid_slope(params):
    with pytest.raises(ValueError):
        ModelGenerator().set_params(**params).generate()


def test_angle_changes_grid():
    def shape(angle):
        lines = ModelGenerator().set_params(angle=angle).generate().commands
        return next(line for line in lines if "gp.pos.x(g) =" in line)
    assert shape(35) != shape(55)


@pytest.mark.parametrize("fmt", ["html", "markdown"])
def test_report(tmp_path, fmt):
    output = tmp_path / ("report.md" if fmt == "markdown" else "report.html")
    write_report(EXAMPLE, output, fmt)
    body = output.read_text(encoding="utf8")
    assert "68 samples" in body and "680" in body
    if fmt == "html":
        assert "data:image/png;base64," in body
    else:
        assert output.with_suffix(".png").is_file()


def test_reject_cycle_limit_with_zero_exit(tmp_path, monkeypatch):
    source = tmp_path / "example.dat"
    source.write_text("model solve ratio-average 1e-5 cycles 1")
    def run(cmd, **kwargs):
        assert Path(cmd[1]).parent == tmp_path / "case"
        return CompletedProcess(cmd, 0, "model solve ratio-average 1e-5\n--- Limit cycles", "")
    monkeypatch.setattr("subprocess.run", run)
    result = FLAC3DRunner(SolverConfig("flac3d700_console.exe")).run_script(
        str(source), str(tmp_path / "case"))
    assert not result.success
    assert (tmp_path / "case" / "solver.log").is_file()
