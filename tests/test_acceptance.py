"""Regression tests plus opt-in FLAC3D 7 console acceptance tests."""
import csv
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from flac3d_workflow.core import ModelGenerator
from flac3d_workflow.runner import FLAC3DRunner, SolverConfig
from flac3d_workflow.runner.status import classify_log
from flac3d_workflow.runner.summary import read_metrics

ROOT = Path(__file__).resolve().parents[1]
SOLVER = os.environ.get("FLAC3D_CONSOLE")
live = pytest.mark.skipif(not SOLVER, reason="Set FLAC3D_CONSOLE for real solver tests")
START = "flac3d>model solve ratio-average 1e-05 cycles 10000\n"
STOP = "--- Limit ratio-average of 1.0000e-05 met in process(es): mech Zone Main (9.8549e-06)\n"
QUIT = "flac3d>program quit\n"


@pytest.mark.parametrize("tail, expected", [
    (QUIT, "converged"),
    ("", "incomplete"),
    (START + QUIT, "incomplete"),
    (START + "--- Global cycle limit of 20 met.\n" + QUIT, "cycle_limit"),
    ("*** Bad conversion\n" + QUIT, "solver_error"),
])
def test_final_stage(tail, expected):
    assert classify_log(START + STOP + tail, 0)[0] == expected


def test_metrics_ignore_echo_and_bad_numbers():
    assert read_metrics("flac3d>zones=1\nzones=192\ncrest_z_m=nan\nstop_cycle=x") == {"zones": 192}


@pytest.mark.parametrize("scale", [0, 1.5, 4, True])
def test_bad_scale(scale):
    with pytest.raises(ValueError):
        ModelGenerator().set_params(mesh_scale=scale).generate()


def batch(config, output):
    return subprocess.run(
        [sys.executable, "-m", "flac3d_workflow.cli.main", "batch", "-t", "slope",
         "-p", str(config), "--flac3d-path", SOLVER, "--output-dir", str(output),
         "--timeout", "90"], cwd=ROOT, capture_output=True, text=True, timeout=300)


def records(output):
    with (output / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


@live
def test_refinement(tmp_path):
    config = ROOT / "examples/refinement.yaml"
    result = batch(config, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    rows = records(tmp_path)
    assert len(rows) == 3
    for row, count in zip(rows, [192, 1536, 5184]):
        assert row["status"] == "converged"
        assert int(row["zones"]) == count
        assert 0 <= float(row["ratio_average"]) <= 1e-5
        assert "crest=(45,10,45)" in (tmp_path / row["log"]).read_text("utf8")
        folder = tmp_path / row["case"]
        assert (folder / "slope.sav").stat().st_size > 0
        last = (folder / "crest.his").read_text().splitlines()[-1].split()
        assert 0 <= int(row["stop_cycle"]) - float(last[0]) < 10
        assert float(row["crest_z_m"]) == pytest.approx(float(last[1]), abs=1e-4)
    assert batch(config, tmp_path).returncode != 0
    assert records(tmp_path) == rows


@live
def test_mixed_batch(tmp_path):
    data = yaml.safe_load((ROOT / "examples/slope_config.yaml").read_bytes())
    data["max_steps"] = [20, 10000]
    config = tmp_path / "mixed.yaml"
    config.write_text(yaml.safe_dump(data), encoding="utf8")
    assert batch(config, tmp_path).returncode == 1
    limit, ok = records(tmp_path)
    assert limit["status"] == "cycle_limit" and limit["stop_cycle"] == "20"
    assert not limit["ratio_average"]
    assert ok["status"] == "converged"


@live
def test_invalid_script(tmp_path):
    path = tmp_path / "broken.dat"
    path.write_text("model new\ninvalidcommand\nprogram quit\n")
    result = FLAC3DRunner(SolverConfig(SOLVER, timeout_seconds=5)).run_script(str(path))
    assert not result.success and result.status == "solver_error"
    assert "***" in (tmp_path / "solver.log").read_text("utf8")


@live
def test_backend_console(tmp_path):
    """Exercise explicit dispatch and the portable executable option end to end."""
    cmd = [sys.executable, "-m", "flac3d_workflow.cli.main"]
    script = tmp_path / "input.dat"
    output = tmp_path / "output"
    subprocess.run(cmd + ["generate", "slope", "--solver", "flac3d", "-c",
                          "examples/slope_config.yaml", "-o", str(script)], cwd=ROOT, check=True)
    proc = subprocess.run(cmd + ["solve", str(script), "--solver", "flac3d",
                                 "--executable", SOLVER, "--output-dir", str(output),
                                 "--timeout", "90"], cwd=ROOT, capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == 0 and "converged" in proc.stdout, proc.stderr
    log = (output / "solver.log").read_text(encoding="utf8")
    status, ratio = classify_log(log, 0)
    assert status == "converged" and 0 <= ratio <= 1e-5
    assert read_metrics(log)["zones"] == 192
    assert (output / "slope.sav").stat().st_size > 0
    assert (output / "crest.his").stat().st_size > 0
