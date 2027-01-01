"""Opt-in real native FLAC3D runs. The selected cases are copied, never overwritten."""

import sys, json, time, traceback, os, ctypes
from pathlib import Path
import numpy as np

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
os.environ["QT_SCALE_FACTOR"] = str(120 / ctypes.windll.user32.GetDpiForSystem())
from PySide6 import QtCore as C, QtWidgets as W
from PySide6.QtTest import QTest
from preview import Workbench, catalog
from flac3d_workflow.comparison_view import read_result


def run():
    if (
        len(sys.argv) < 3
        or sys.argv[1] != "--live"
        or any(n not in ("road", "slope", "cancel") for n in sys.argv[2:])
    ):
        raise SystemExit("Pass --live followed by road / slope / cancel to invoke FLAC3D.")
    errors = []
    sys.excepthook = lambda *v: (traceback.print_exception(*v), errors.append(str(v[1])))
    app = W.QApplication([])
    a = Workbench(catalog())
    a.setWindowFlag(C.Qt.WindowTransparentForInput, True)
    a.setWindowOpacity(0.01)
    a.resize(1536, 864)
    a.show()
    a.begin()
    solve = a.solve
    home = Path.home() / "FLAC3D-Workflow" / "V4工程验收" / "Qt实算"
    home.mkdir(exist_ok=True, parents=True)

    def wait(ms=40):
        QTest.qWait(ms)
        app.processEvents()
        assert not errors, errors

    def click(b):
        assert b.isVisible() and b.isEnabled()
        QTest.mouseClick(b, C.Qt.LeftButton)
        wait()

    def shot(k):
        wait()
        a.view.rw.WaitForCompletion()
        assert a.snapshot(a).save(str(home / f"{name}-{k}.png"))

    try:
        for name in sys.argv[2:]:
            assert a.switch_source(0 if name in ("road", "cancel") else 1)
            wait()
            prev = a.s
            case = prev.case
            original = case.path
            assert prev.index == 1
            click(a.steps["求解"])
            print("Starting", name, solve.executable, original, flush=True)
            if name == "slope":
                app.setActiveWindow(a)
                print("Qt target active", app.activeWindow() is a, flush=True)
                QTest.keyClick(a.view, C.Qt.Key_F5)
                wait()
            else:
                click(a.commands["solve"])
            assert solve.busy, (a.foot.text(), solve.last)
            proc = solve.proc
            started = time.monotonic()
            assert a.log.isVisible() and a.s is prev
            solve.current()
            a.swap()
            assert prev.index == 1 and solve.proc is proc and not a.library.isEnabled()
            print("target", solve.folder, flush=True)
            count = 0
            captured = False
            while solve.busy:
                wait(100)
                if count != len(solve.lines):
                    print(*solve.lines[count:], sep="\n", flush=True)
                    count = len(solve.lines)
                if not captured and solve.folder.exists() and len(solve.lines) >= 5:
                    captured = True
                    shot("running")
                if name == "cancel" and captured and solve.busy:
                    wait(600)
                    solve.cancel()
                if time.monotonic() - started > 1600:
                    raise TimeoutError(name)
            wait(200)
            print(solve.last, a.foot.text(), flush=True)
            assert a.library.isEnabled()
            if name == "cancel":
                assert (
                    solve.last == "cancelled"
                    and a.s is prev
                    and not (solve.folder / "summary.json").exists()
                )
                continue
            assert solve.last == "done" and a.s is not prev and a.stage == "结果", solve.lines
            result = a.s.case
            assert result.path.resolve() == solve.folder.resolve() and result.path != original
            assert result.raw == case.raw and a.s.field == (3 if case.road else 1)
            assert a.ab[0].text().startswith("B") and a.nodes["case", 0].text(0).startswith("B")
            assert any(x.get("origin") == "B" and x["files"] == [str(solve.folder)] for x in catalog())
            disk = read_result(solve.folder)
            assert disk.stats == result.stats
            assert result.stats["zones"] == case.stats["zones"]
            np.testing.assert_array_equal(result.motion["zone_ids"], case.motion["zone_ids"])
            np.testing.assert_array_equal(result.data["steps"], case.data["steps"])
            np.testing.assert_array_equal(result.data["xy"], case.data["xy"])
            np.testing.assert_array_equal(result.volume["ids"], case.volume["ids"])
            for field in ("values", "final"):
                np.testing.assert_array_equal(result.volume[field], disk.volume[field])
                np.testing.assert_array_equal(result.data[field], disk.data[field])
            metrics = (
                ("roof", "floor", "closure", "initial_ratio", "final_ratio")
                if case.road
                else ("factor_of_safety", "gravity_ratio", "stable", "unstable")
            )
            report = {k: [case.stats[k], result.stats[k]] for k in metrics}
            print("reference / live", report, flush=True)
            assert (solve.folder / ("excavate.log" if case.road else "bound.log")).is_file()
            assert (solve.folder / ("excavated.sav" if case.road else "case/sr-Unstable.sav")).is_file()
            assert len(result.data["steps"]) == 31 and a.s.frame == -1
            assert a.s.points == prev.points
            a.orient("轴测")
            shot("result")
            a.set_field(4)
            a.seek(19)
            a.bottom_tab("曲线", True)
            a.select_point(0)
            click(a.locatebtn)
            idx = a.s.selected
            assert idx is not None
            hit = int(a.s.surface()["ids"][idx])
            ref = prev.traces()[prev.index][0]
            assert hit == int(case.data["ids"][ref])
            val = float(a.s.values()[idx])
            np.testing.assert_allclose(val, disk.data["stress"][19, ref], rtol=0, atol=1e-12)
            np.testing.assert_array_equal(a.view.mesh.cell_data["zone_id"], a.s.surface()["ids"])
            assert f"#{hit}" in a.prophead.text()
            if case.road:
                a.view.zoom(2.9)
            shot("probe")
            a.write_file(home / f"{name}-probe.csv", "csv")
            a.write_file(home / f"{name}-plot.png", "png")
            click(a.logbtn)
            assert ".log" in a.log.toPlainText()
            shot("log")
            record = dict(
                path=str(result.path),
                reference=str(original),
                console=str(solve.executable),
                metrics=report,
                zones=result.stats["zones"],
                probe=hit,
                stress=val,
                referenceStress=float(case.data["stress"][19, ref]),
                messages=solve.lines,
                seconds=round(time.monotonic() - started, 2),
            )
            (home / f"{name}.json").write_text(
                json.dumps(record, indent=2, ensure_ascii=False), encoding="utf8"
            )
            print(name, "validated", hit, val, flush=True)
        print("all passed")
    finally:
        if solve.busy:
            solve.cancel()
            if solve.proc:
                solve.proc.waitForFinished(6000)
            app.processEvents()
        a.close()
        app.processEvents()


if __name__ == "__main__":
    run()
