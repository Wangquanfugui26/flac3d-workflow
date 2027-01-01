"""Extra check below the nominal screen size, reserving room for window chrome."""

import os, sys, ctypes, traceback

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
os.environ["QT_SCALE_FACTOR"] = str(144 / ctypes.windll.user32.GetDpiForSystem())
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from preview import Workbench, catalog, VIEWS

app = QApplication([])
errors = []
sys.excepthook = lambda *args: (traceback.print_exception(*args), errors.append(str(args[1])))
a = Workbench(catalog())
a.setWindowFlag(Qt.WindowTransparentForInput, True)
a.setWindowOpacity(0.01)
a.resize(875, 420)
a.show()
a.begin(0)


def update():
    QTest.qWait(25)
    app.processEvents()
    assert not errors, errors
    assert a.width() == 875 and a.height() == 420, (a.size(), a.stage)
    for w in [
        *a.steps.values(),
        *a.commands.values(),
        *[b for b, _ in a.common],
        a.time,
        a.stepval,
        a.side,
        a.pct,
        a.facebtn,
        a.library,
        a.points,
        a.variable,
        a.focusbtn,
        a.collapse,
    ]:
        if w.isVisible():
            assert a.rect().contains(w.mapTo(a, w.rect().bottomRight())), (
                a.stage,
                w.objectName(),
                w.geometry(),
            )
            assert w.parentWidget().rect().contains(w.geometry()), (a.stage, w.objectName(), w.geometry())


def click(b):
    assert b.isVisible() and b.isEnabled(), b.toolTip()
    QTest.mouseClick(b, Qt.LeftButton)
    update()


def key(k, mod=Qt.NoModifier):
    QTest.keyClick(a.view, k, mod)
    update()


try:
    update()
    key(Qt.Key_F, Qt.ControlModifier)
    assert a.search.isVisible()
    key(Qt.Key_F, Qt.ControlModifier)
    assert not a.search.isVisible()
    key(Qt.Key_F7)
    assert a.s.cut
    key(Qt.Key_F8)
    assert a.s.index == 0
    key(Qt.Key_F8)
    assert a.s.index == 1
    click(a.curvebtn)
    assert a.plot.isVisible()
    for command in a.view_options.actions():
        if command.text() in VIEWS:
            command.trigger()
            update()
            assert a.view.overlay.current_view() == command.text()
    for axis in range(3):
        a.ax.activated.emit(axis)
        update()
        click(a.side)
        click(a.facebtn)
    for field in range(5):
        a.field_box.activated.emit(field)
        update()
        assert a.s.field == field
        assert a.view.overlay.legend.actor.GetVisibility()
    a.seek(19)
    a.select_point(0)
    click(a.locatebtn)
    print(a.s.frame, a.prophead.text(), a.scroll.topLevelItem(0).child(0).text(1))
    assert "#2531" in a.prophead.text() and a.scroll.topLevelItem(0).child(0).text(1) == "-0.957531"
    a.set_hidden({0})
    a.locate()
    update()
    assert a.commands["restore"].isVisible() and a.probebtn.isVisible()
    for stage in a.steps.values():
        click(stage)
    click(a.steps["结果"])
    assert a.plot.isVisible()
    key(Qt.Key_F11)
    assert a.bottom.isHidden()
    key(Qt.Key_F11)
    assert a.plot.isVisible()
    print("Compact controls + 7 orientations + 5 fields + F7 F8 F11 Ctrl+F passed", a.size())
finally:
    a.close()
