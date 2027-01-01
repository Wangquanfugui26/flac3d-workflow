"""GUI smoke test of the local prototype on the three registered real projects."""

import sys, traceback, json, csv
from zipfile import ZipFile
from pathlib import Path
import numpy as np
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication
from preview import Workbench, catalog, STAGES
from flac3d_workflow.cases import prepare
from flac3d_workflow.motion import displaced
from flac3d_workflow.viewport import rgb
from results import STATE_RGB
from PIL import Image

app = QApplication([])
errors = []
sys.excepthook = lambda *args: (traceback.print_exception(*args), errors.append(str(args[1])))
w = Workbench(catalog())
w.setWindowFlag(Qt.WindowTransparentForInput, True)
w.setWindowOpacity(0.01)
w.resize(1392, 810)
w.show()
w.begin()
base = Path(sys.argv[1])
base.mkdir(parents=True, exist_ok=True)


def tick():
    app.processEvents()
    QTest.qWait(35)
    assert not errors, errors


def click(b):
    assert b.isVisible() and b.isEnabled()
    QTest.mouseClick(b, Qt.LeftButton)
    tick()


def shot(key):
    tick()
    assert w.snapshot(w).save(str(base / (key + ".png")))


def verify():
    tick()
    s = w.s
    np.testing.assert_array_equal(s.surface()["ids"], np.asarray(w.view.mesh.cell_data["zone_id"]))
    if w.stage in ("建模", "网格"):
        return
    np.testing.assert_allclose(
        w.view.mesh.points,
        displaced(s.surface(), s.case.motion, s.frame, s.magnification).reshape(-1, 3),
    )
    ramp, limits = s.scale()
    if s.field == 2:
        expected = np.asarray(STATE_RGB)[s.values().astype(int)]
    else:
        lo, hi = limits
        ids = np.clip((s.values() - lo) * len(ramp) / (hi - lo), 0, len(ramp) - 1).astype(int)
        expected = np.array(ramp)[ids]
    np.testing.assert_array_equal(w.view.mesh.cell_data["RGB"], np.asarray([rgb(x) for x in expected]))


try:
    for i in range(3):
        if i:
            w.library.activated.emit(i)
        tick()
        s = w.s
        print("project", w.catalog[i]["name"], s.case.stats["zones"])
        for stage in STAGES:
            click(w.steps[stage])
            assert w.stage == stage
            if stage == "求解":
                assert w.log.isVisible() and ".log" in w.log.toPlainText()
            if (i, stage) in [(1, "结果"), (2, "建模"), (0, "报告")]:
                shot(str(i) + stage)
        click(w.steps["结果"])
        click(w.curvebtn)
        if w.stack.isHidden():
            click(w.curvebtn)
        assert w.plot.isVisible()
        before = w.view.height()
        click(w.collapse)
        assert w.stack.isHidden() and w.view.height() > before + 50
        click(w.collapse)
        assert w.plot.isVisible()
        for j in range(5):
            obj = w.fields[j]
            w.tree.scrollToItem(obj)
            pos = w.tree.visualItemRect(obj).center()
            QTest.mouseClick(w.tree.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
            tick()
            assert w.s.field == j, (j, w.s.field)
            verify()
        click(w.meshbtn)
        w.time.setValue(19)
        tick()
        assert s.frame == 19
        w.set_factor(-1)
        click(w.cutbtn)
        for n in range(3):
            w.ax.activated.emit(n)
            w.pct.setValue(56)
            verify()
            click(w.side)
            verify()
        w.locatebtn.click()
        tick()
        assert s.selected is not None
        assert s.surface()["ids"][s.selected] == s.case.data["ids"][s.traces()[s.index][0]]
        click(w.cutbtn)
        w.orient("正视")
        tick()
        x, y = w.view.display_pos(
            w.view.mesh.get_cell(
                int(np.flatnonzero(np.all(s.surface()["faces"][:, :, 1] == 0, axis=1))[35])
            ).center
        )
        QTest.mouseClick(w.view, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
        tick()
        assert s.selected is not None
        old = len(s.points)
        click(w.probebtn)
        assert len(s.points) == old + 1
        w.points.activated.emit(0)
        w.orient("轴测")
        tick()
        for suffix in ["json", "csv", "png", "html", "zip"] if s.pair else ["json", "csv", "png"]:
            file = base / (str(i) + "." + suffix)
            w.write_file(file, suffix)
            assert file.is_file() and file.stat().st_size > 100
            if suffix == "json":
                doc = json.loads(file.read_text(encoding="utf8"))
                prepare(doc["kind"], doc["params"])
            elif suffix == "csv":
                rows = list(csv.DictReader(file.open(encoding="utf-8-sig")))
                assert len(rows) == (62 if s.pair else 31)
                for j, a in enumerate(s.traces()):
                    np.testing.assert_allclose(
                        [float(row["stress_zz_MPa"]) for row in rows[j :: len(s.cases)]], a[1][:, 4]
                    )
            elif suffix == "zip":
                with ZipFile(file) as z:
                    assert {"report.html", "inputs.csv", "A.json", "B.json", "M1.csv"} <= set(
                        z.namelist()
                    )
            elif suffix == "png":
                im = Image.open(file)
                a = np.array(im)
                assert np.std(a[:, :, :3]) > 12
        click(w.playbtn)
        QTest.qWait(380)
        click(w.playbtn)
        print("checked playback", s.frame)
        assert 20 <= s.frame <= 29
        click(w.endbtn)
        assert s.frame == -1
        click(w.focusbtn)
        assert w.bottom.isHidden()
        click(w.focusbtn)
        assert not w.bottom.isHidden()
        if i == 0:
            w.points.activated.emit(1)
            click(w.ab[0])
            click(w.locatebtn)
            assert s.selected is None and "没有对应" in w.foot.text()
            click(w.ab[1])
            click(w.locatebtn)
            assert s.surface()["ids"][s.selected] == 2448
        if i == 1:
            shot("slope")
    before = w.s
    bad = base / "corrupt.fwz"
    bad.write_bytes(b"broken file")
    w.catalog.append(dict(name="damaged", files=[str(bad)]))
    assert not w.switch_source(len(w.catalog) - 1)
    assert w.s is before
    assert not errors
    print("all passed")
finally:
    w.close()
