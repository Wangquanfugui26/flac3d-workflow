"""Windows Qt acceptance against the existing 3-layer slope. Explicit --live starts one solver."""

import ctypes
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import traceback

import numpy as np
from PySide6 import QtWidgets as W, QtCore as C
from PySide6.QtTest import QTest
from preview import Workbench, catalog
from solving import run_item
from strength import strengths, COMPARISON


def run():
    if len(sys.argv) != 3 or sys.argv[1] not in ("--live", "--check", "--reopen", "--profile"):
        raise SystemExit("Use --live, --profile, --check or --reopen and a new output directory")
    mode = sys.argv[1]
    output = Path(sys.argv[2]).resolve()
    output.mkdir(exist_ok=True, parents=True)
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    dpi = int(os.getenv("CHECK_DPI", "125"))
    os.environ["QT_SCALE_FACTOR"] = str(0.96 * dpi / ctypes.windll.user32.GetDpiForSystem())
    errors = []
    sys.excepthook = lambda *v: (traceback.print_exception(*v), errors.append(str(v[1])))
    app = W.QApplication([])
    items = catalog()
    a = Workbench(items)
    a.bridge = lambda *args: errors.append("unexpected classic editor")
    a.setWindowFlag(C.Qt.WindowTransparentForInput, True)
    a.setWindowOpacity(0.01)
    a.resize(*((911, 512) if dpi == 150 else (1440, 820)))
    a.show()
    solve = a.solve

    def wait(ms=90):
        QTest.qWait(ms)
        app.processEvents()
        assert not errors, errors

    def click(b):
        assert b.isVisible() and b.isEnabled(), b.text()
        QTest.mouseClick(b, C.Qt.LeftButton)
        wait()

    def shot(name):
        wait()
        a.view.rw.WaitForCompletion()
        assert a.snapshot(a).save(str(output / (name + ".png")))

    def change(editor, val):
        editor.setFocus()
        editor.selectAll()
        QTest.keyClicks(editor, val)

    def select(i):
        node = a.nodes["material", i]
        node.parent().setExpanded(True)
        a.tree.scrollToItem(node)
        wait()
        QTest.mouseClick(a.tree.viewport(), C.Qt.LeftButton, pos=a.tree.visualItemRect(node).center())
        wait()
        assert a.stratum == i and a.strength.isVisible()

    def compare():
        assert a.stage == "结果" and a.s.index == 1 and a.s.pair and a.s.strength_layer == 1
        x, y = a.s.cases
        assert x.raw == old and strengths(y.raw, 1) == (70.0, 20.0)
        assert x.value() == 2.00781 and x.value() != y.value()
        assert int(y.stats["strata_si"]["layers"][1]["rock"]["cohesion"]) == 70000
        assert y.stats["strata_si"]["layers"][1]["rock"]["friction"] == 20
        for j in (0, 2):
            assert x.raw["strata"][j] == y.raw["strata"][j]
        assert a.s.field == 1 and a.s.frame == -1
        assert np.array_equal(a.s.values(), y.volume["final"][:, 1])
        print("A/B", x.value(), y.value(), a.s.pair.summary(False), flush=True)
        shot("result-B")
        scale = a.s.scale()
        camera = a.view.cam.GetPosition(), a.view.cam.GetParallelScale()
        click(a.ab[0])
        assert (a.view.cam.GetPosition(), a.view.cam.GetParallelScale()) == camera
        assert a.s.case is x and a.s.scale() == scale
        assert np.array_equal(a.s.values(), x.volume["final"][:, 1])
        assert not np.array_equal(x.volume["final"][:, 1], y.volume["final"][:, 1])
        shot("result-A")
        click(a.ab[1])
        a.write_file(output / "comparison.html", "html")
        assert (output / "comparison.html").stat().st_size > 1000

    try:
        if mode == "--profile":
            a.begin(next(i for i, item in enumerate(items) if item["name"] == "边坡 · 粗细网格对比"))
            wait(350)
            click(a.ab[0])
            first = a.s.case
            old = deepcopy(first.raw)
            assert (
                first.kind == "profile" and strengths(old, 0) == (118.0, 28.0) and first.value() == 2.64844
            )
            points = deepcopy(a.s.points)
            select(0)
            change(a.strength.edits[0], "100")
            change(a.strength.edits[1], "26")
            click(a.steps["求解"])
            click(a.commands["solve"])
            assert a.strength.dialog and not solve.busy
            click(a.strength.calculate)
            assert solve.busy and a.s.case is first
            print("profile", solve.folder, flush=True)
            start = time.monotonic()
            while solve.busy:
                wait(160)
                if time.monotonic() - start > 1200:
                    raise TimeoutError()
            wait(200)
            print(solve.last, a.foot.text(), flush=True)
            assert solve.last == "done" and a.s.index == 1 and a.s.strength_layer == 0
            assert a.s.cases[0].raw == first.raw == old and a.s.points == points
            assert (
                a.s.case.stats["inputs"]["cohesion"] == 100000.0
                and a.s.case.stats["inputs"]["friction"] == 26.0
            )
            assert a.s.case.value() != first.value()
            print("A/B", first.value(), a.s.case.value())
            shot("profile")
            for j in range(len(points)):
                a.select_point(j)
                assert len(a.s.traces()) == 2
            assert a.switch_source(next(i for i, v in enumerate(a.catalog) if v == run_item(solve.folder)))
            assert a.s.strength_layer == 0 and a.s.points == points
            print("profile passed")
            return
        idx = next(i for i, item in enumerate(items) if item["name"] == "台阶边坡 · 三层岩体")
        a.begin(idx)
        wait(360)
        origin = Path(a.s.source["files"][0])
        checksum = hashlib.sha256(origin.read_bytes()).hexdigest()
        print("source", checksum, flush=True)
        first = a.s.case
        old = deepcopy(first.raw)
        assert first.kind == "slope" and strengths(old, 1) == (85.0, 22.0) and first.value() == 2.00781
        if mode == "--reopen":
            path = Path(os.environ["CHECK_RESULT"])
            index = next(i for i, t in enumerate(items) if t["files"] == [str(path / COMPARISON)])
            assert a.switch_source(index)
            wait()
            compare()
            print("reopen passed")
            return
        select(1)
        panel = a.strength
        c, phi = panel.edits
        assert [c.text(), phi.text()] == ["85", "22"] and not panel.copy.isEnabled()
        change(c, "0")
        click(panel.copy)
        assert panel.dialog is None and not solve.busy and first.raw == old
        change(c, "70")
        change(phi, "20")
        shot("editor")
        click(panel.copy)
        assert panel.dialog and not solve.busy
        panel.dialog.grab().save(str(output / "review.png"))
        panel.dialog.reject()
        wait()
        assert first.raw == old and not solve.busy and panel.dirty
        if mode == "--check":
            click(panel.reset)
            assert not panel.dirty and not panel.copy.isEnabled()
            select(2)
            assert c.text() == "150" and phi.text() == "30"
            print("edit and validation passed")
            return
        click(panel.copy)
        click(panel.calculate)
        assert solve.busy and a.s.case is first and first.raw == old, a.foot.text()
        print("job", solve.folder, flush=True)
        start = time.monotonic()
        count = 0
        captured = False
        while solve.busy:
            wait(150)
            if len(solve.lines) != count:
                print(*solve.lines[count:], sep="\n", flush=True)
                count = len(solve.lines)
            if not captured and count >= 5:
                shot("solving")
                captured = True
            if time.monotonic() - start > 1200:
                raise TimeoutError()
        wait(240)
        print(solve.last, a.foot.text(), flush=True)
        assert solve.last == "done" and first.raw == old
        assert checksum == hashlib.sha256(origin.read_bytes()).hexdigest()
        assert run_item(solve.folder)["comparison"]
        assert (solve.folder / "case/sr-Unstable.sav").is_file()
        compare()
        x, y = a.s.cases
        summary = dict(
            path=str(solve.folder),
            hash=checksum,
            seconds=time.monotonic() - start,
            original=x.value(),
            new=y.value(),
            delta=y.value() - x.value(),
            layer=1,
        )
        (output / "check.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
        print("live passed")
    finally:
        if solve.busy:
            solve.cancel()
            if solve.proc:
                solve.proc.waitForFinished(6500)
        a.close()
        app.quit()


if __name__ == "__main__":
    run()
