"""Native strength reduction acceptance criteria, including failed gravity."""
import csv
import json
import math
import re
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from flac3d_workflow.fos import parse_bounds, run_fos
from flac3d_workflow.runner.status import classify_log


LOG = """flac3d>[io.out('stable=' + string(global.fos))]
--- Factor of Safety is : 2.46
workflow_fos=2.46094
stable=2.45313
unstable=2.46094
flac3d>program quit
"""
ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "examples/slope_config.yaml"
SOLVER = os.environ.get("FLAC3D_CONSOLE")
live = pytest.mark.skipif(not SOLVER, reason="Set FLAC3D_CONSOLE for native FoS tests")


def test_native_endpoint_and_restore_banner():
    assert parse_bounds(LOG, 0.01) == (2.46094, 2.45313, 2.46094)
    assert classify_log("***************\n" + LOG, 0)[0] == "completed"
    assert classify_log("*** Bad conversion\n" + LOG, 0)[0] == "solver_error"


@pytest.mark.parametrize("before,after", [
    ("stable=2.45313", "stable=2.45313\nstable=2.45313"),
    ("stable=2.45313", "stable=nan"),
    ("stable=2.45313", "stable=2.3"),
    ("stable=2.45313", "stable=2.49"),
    ("unstable=2.46094", ""),
    ("workflow_fos=2.46094", "workflow_fos=2.462"),
    ("2.46\n", "2.49\n"),
    ("flac3d>program quit", ""),
])
def test_reject_invalid_log(before, after):
    with pytest.raises(ValueError):
        parse_bounds(LOG.replace(before, after), 0.01)


@pytest.mark.parametrize("resolution", [0, float("nan"), 1, True])
def test_invalid_resolution(tmp_path, resolution):
    with pytest.raises(ValueError):
        run_fos({"angle": 45}, tmp_path / "case", "unused", resolution)


def test_no_reuse(tmp_path):
    with pytest.raises(FileExistsError):
        run_fos({"angle": 45}, tmp_path, "unused")


@live
def test_fos_console(tmp_path):
    case = tmp_path / "fos case"
    proc = subprocess.run(
        [sys.executable, "-m", "flac3d_workflow.cli.main", "fos",
         "-c", str(CONFIG), "--output-dir", str(case), "--flac3d-path", SOLVER,
         "--timeout", "120"], cwd=ROOT, capture_output=True, text=True, timeout=255)
    assert proc.returncode == 0, proc.stderr
    report = json.loads((case / "fos.json").read_text("utf8"))
    assert report["zones"] == 192 and report["gravity_ratio"] <= 1e-5
    assert 2.40 < report["stable"] <= report["factor_of_safety"] <= report["unstable"] < 2.52
    assert 0 < report["unstable"] - report["stable"] <= 0.01
    for state in ("Init", "Stable", "Unstable"):
        assert (case / f"sr-{state}.sav").stat().st_size > 0

    # Independently restore each state and check the material in a representative
    # zone of this homogeneous model, not just the summary printed by FLAC3D.
    check = case / "audit.dat"
    check.write_text("".join(
        f"""model restore 'sr-{state}'
[io.out('check_f=' + string(global.fos))]
[io.out('check_c=' + string(zone.prop(zone.head,'cohesion')))]
[io.out('check_phi=' + string(zone.prop(zone.head,'friction')))]
""" for state in ("Init", "Stable", "Unstable")
    ) + "program quit\n", encoding="ascii")
    audit = subprocess.run([SOLVER, check.name], cwd=case, input=b"",
                           capture_output=True, timeout=30, check=True)
    values = [float(x) for x in re.findall(rb"^check_\w+=(\S+)", audit.stdout, re.M)]
    assert len(values) == 9
    assert values[1:3] == [150000, 30]
    for key, (factor, cohesion, phi) in zip(("stable", "unstable"),
                                             (values[3:6], values[6:9])):
        assert factor == report[key]
        assert cohesion * factor == pytest.approx(values[1], rel=2e-5)
        assert math.tan(math.radians(phi)) * factor == pytest.approx(
            math.tan(math.radians(values[2])), rel=2e-5)

    # Exercise both exported states against fresh native saves.
    for state in ("stable", "unstable"):
        out = tmp_path / state
        run = subprocess.run(
            [sys.executable, "-m", "flac3d_workflow.cli.main", "fields", str(case),
             "--state", state, "--flac3d-path", SOLVER, "--output-dir", str(out)],
            capture_output=True, text=True, cwd=ROOT, timeout=90)
        assert run.returncode == 0, run.stderr
        stats = json.loads((out / "summary.json").read_text("utf8"))
        assert stats["trial_factor"] == report[state]
        assert stats["zones"] == 192 and stats["nodes"] == 351
        with (out / "zones.csv").open(encoding="utf8") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 192
        assert sum(int(r["candidate"]) for r in rows) == stats["candidate_zones"]
        assert max(float(r["shear_increment"]) for r in rows) == stats["peak_shear_increment"] > 0
        assert (out / "section.png").read_bytes().startswith(b"\x89PNG")
        html = (out / "model.html").read_text("utf8")
        assert "Plotly.newPlot" in html and "Plastic state" in html
        assert '<script src=' not in html


@live
def test_no_reduction_after_cycle_limit(tmp_path):
    params = yaml.safe_load(CONFIG.read_bytes())
    params["max_steps"] = 20
    case = tmp_path / "limit"
    with pytest.raises(RuntimeError, match="cycle_limit"):
        run_fos(params, case, SOLVER, timeout=30)
    assert (case / "gravity/solver.log").is_file()
    assert not (case / "reduction.dat").exists()
    assert not (case / "fos.json").exists()
