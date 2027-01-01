"""Exercise the JSON action with actual V4 input and FLAC3D. Automate only dialog choices."""

from pathlib import Path
import json
import sys
import time
from unittest.mock import patch

import numpy as np
from PySide6 import QtCore as C, QtWidgets as W
from PySide6.QtTest import QTest
from preview import Workbench, catalog
from flac3d_workflow.comparison_view import read_result


def run():
    if sys.argv[1:] != ["--live"]:
        raise SystemExit("Pass --live to run the installed solver for the rectangular tunnel.")
    app = W.QApplication([])
    cases = catalog()
    source = Path(cases[0]["files"][0]) / "inputs.json"
    old = read_result(source.parent)
    assert old.road and old.raw == json.loads(source.read_text(encoding="utf8"))["params"]
    home = Path.home() / "FLAC3D-Workflow" / "V4工程验收" / "Qt实算"
    home.mkdir(parents=True, exist_ok=True)
    a = Workbench(cases)
    a.setWindowFlag(C.Qt.WindowTransparentForInput, True)
    a.setWindowOpacity(0.01)
    a.resize(1460, 820)
    a.show()
    a.begin()
    a.goto("求解")
    QTest.qWait(120)
    before = a.s
    solver = a.solve
    action = a.extra_actions["jsonRun"]
    assert action.isVisible() and action.isEnabled() and solver.executable
    try:
        with patch.object(W.QFileDialog, "getOpenFileName", return_value=(str(source), "")):
            for choice in (W.QMessageBox.No, W.QMessageBox.Yes):
                with patch.object(W.QMessageBox, "question", return_value=choice) as ask:
                    action.trigger()
                    ask.assert_called_once()
                assert solver.busy == (choice == W.QMessageBox.Yes) and a.s is before
        print("Input", source, "target", solver.folder, flush=True)
        start = time.monotonic()
        while solver.busy:
            QTest.qWait(100)
            if time.monotonic() - start > 600:
                raise TimeoutError(source)
        QTest.qWait(250)
        print(*solver.lines, sep="\n")
        assert solver.last == "done" and a.s is not before and a.stage == "结果"
        assert a.s.case.path == solver.folder and solver.folder != source.parent
        actual = read_result(solver.folder)
        assert actual.raw == old.raw == a.s.case.raw
        assert a.s.field == 3 and a.s.frame == -1
        metrics = ("zones", "roof", "floor", "closure", "initial_ratio", "final_ratio")
        values = {k: [old.stats[k], actual.stats[k]] for k in metrics}
        print(values)
        assert all(x == y for x, y in values.values())
        for k in ("ids", "final", "stress", "values"):
            np.testing.assert_array_equal(old.volume[k], actual.volume[k])
        assert (solver.folder / "excavated.sav").is_file()
        a.view.rw.WaitForCompletion()
        assert a.snapshot(a).save(str(home / "rect-result.png"))
        record = dict(source=str(source), path=str(solver.folder), metrics=values, messages=solver.lines)
        (home / "rect.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
        print("JSON action passed")
    finally:
        if solver.busy:
            solver.cancel()
            if solver.proc:
                solver.proc.waitForFinished(6000)
        a.close()
        app.quit()


if __name__ == "__main__":
    run()
