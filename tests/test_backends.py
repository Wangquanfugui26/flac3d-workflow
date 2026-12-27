"""Offline isolation and extension contract checks."""
from dataclasses import FrozenInstanceError
import subprocess
import sys

import pytest

from flac3d_workflow import cli, solvers
from flac3d_workflow.core import SlopeSpec, SolverResult


def test_offline_imports():
    subprocess.run([sys.executable, "-c", """
import sys
from flac3d_workflow.core import SlopeSpec
from flac3d_workflow.solvers import available
from flac3d_workflow.fields import screen
from flac3d_workflow.cli.report import write_report
assert available() == ("flac3d",)
assert SlopeSpec().bench > 0
assert "flac3d_workflow.solvers.flac3d" not in sys.modules
"""], check=True)


def test_slope_spec():
    spec = SlopeSpec.from_mapping({"height": 20, "width": 80})
    assert spec.run == pytest.approx(20)
    assert spec.bench == pytest.approx(30)
    with pytest.raises(FrozenInstanceError):
        spec.angle = 40
    for invalid in ({"width": 10}, {"angle": True}, {"typo": 3}, {"young": float("nan")}):
        with pytest.raises(ValueError):
            SlopeSpec.from_mapping(invalid)


def test_registry(monkeypatch, tmp_path):
    monkeypatch.setattr(solvers, "_factories", solvers._factories.copy())
    with pytest.raises(ValueError):
        solvers.resolve("unknown")
    with pytest.raises(ValueError):
        solvers.register("flac3d", solvers.resolve)
    assert solvers.resolve() is solvers.resolve("flac3d")

    def record(template, params, path):
        path.write_text(template, encoding="utf8")

    def stub(script, output, executable, timeout):
        return SolverResult(script, str(output), True, status="completed")

    probe = solvers.Backend(("probe",), "probe.txt", record, stub)
    solvers.register("probe", lambda: probe)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["cli", "generate", "probe", "--solver", "probe"])
    cli.main()
    assert (tmp_path / "probe.txt").read_text() == "probe"
    with pytest.raises(ValueError):
        probe.require("generate", "slope")
    with pytest.raises(ValueError):
        probe.require("fos")
    monkeypatch.setattr(sys, "argv", ["cli", "fos", "--solver", "probe", "-c", "missing",
                                     "--output-dir", "out", "--executable", "unused"])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2
    assert not (tmp_path / "out").exists()
