"""Exercise the native widgets and compare against the original result arrays."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from matplotlib import colormaps
from matplotlib.colors import to_hex
import numpy as np
from results import FIELDS


def legend(a):
    v = a.view
    s = a.s
    assert s.ramp == "Cividis" and s.divisions == 32 and s.field == 4
    assert FIELDS == [
        ("总位移", "mm"),
        ("剪应变增量", ""),
        ("塑性状态", ""),
        ("竖向位移", "mm"),
        ("竖向应力", "MPa"),
    ]
    img = v.image()
    d = v.devicePixelRatioF()
    w, h = img.width(), img.height()
    axis = v.marker.GetRepresentation().GetRenderer()
    above = axis.GetOrigin()[1] + axis.GetSize()[1]
    ht = min(346, int((h - above) / d) - 20)
    base = v.overlay.legend.actor.GetPosition()[1]
    assert base > above + 6 * d
    top = h - base - round(ht * d)
    assert v.overlay.legend.actor.GetVisibility()
    np.testing.assert_allclose(
        v.overlay.length / v.overlay.span, 2 * v.cam.GetParallelScale() / v.ren.GetSize()[1]
    )
    samples = []
    for i in range(32):
        x = round(w - 97 * d)
        y = int(top + d * (45 + (round((ht - 60) * i / 32) + round((ht - 60) * (i + 1) / 32)) / 2))
        value = img.pixelColor(x, y).name()
        expected = to_hex(colormaps["cividis"]((31 - i) / 31))
        assert value == expected, (i, x, y, value, expected)
        samples.append(value)
    return samples


def clicks(a, update, cut):
    s = a.s
    v = a.view
    c = s.case
    if cut:
        a.cutbtn.click()
        assert s.cut and s.axis == "Y" and s.pct == 50 and "切面" in a.prophead.text()
    else:
        a.orient("正视")
    update()
    m = s.surface()
    if cut:
        ids = c.data["ids"]
        values = c.data["stress"][19]
        points = c.data["centers"]
    else:
        faces = c.volume["faces"]
        subset = np.flatnonzero(np.all(faces[:, :, 1] == faces[:, :, 1].min(), axis=1))
        source = c.motion["surface_zones"][subset]
        ids = c.motion["zone_ids"][source]
        values = c.motion["szz"][19, source]
        points = faces[subset].mean(axis=1)
    hits = []
    events = []
    signal = v.picked.connect(events.append)
    for j in np.linspace(10, len(ids) - 11, 24, dtype=int):
        a.pick(-1)
        events.clear()
        x, y = v.display_pos(points[j])
        QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
        update()
        k = s.selected
        found = None if k is None else int(v.mesh.cell_data["zone_id"][k])
        assert found == int(ids[j]), (
            cut,
            x,
            y,
            found,
            ids[j],
            events,
            v._axis_input,
            v.pick(x, y),
            v.display_pos(points[j]),
            v.cam.GetDirectionOfProjection(),
            v.rw.GetSize(),
        )
        assert not cut or k >= m["cap_start"]
        assert "单元" in a.prophead.text()
        np.testing.assert_allclose(s.values()[k], values[j], rtol=1e-10, atol=1e-12)
        hits.append([int(ids[j]), found, float(values[j]), float(s.values()[k])])
    v.picked.disconnect(signal)
    a.pick(-1)
    return hits


def test_axes(a, update):
    v = a.view
    directions = []
    for xp, yp, expected in (
        (0.86, 0.5, (-1, 0, 0)),
        (0.5, 0.86, (0, 0, -1)),
        (0.14, 0.5, (1, 0, 0)),
        (0.5, 0.14, (0, 0, 1)),
    ):
        a.orient("正视")
        update()
        r = v.marker.GetRepresentation().GetRenderer()
        x0, y0 = r.GetOrigin()
        dw, dh = r.GetSize()
        d = v.devicePixelRatioF()
        x = round((x0 + xp * dw) / d)
        y = round((v.rw.GetSize()[1] - y0 - yp * dh) / d) - 1
        QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
        update()
        actual = v.cam.GetDirectionOfProjection()
        np.testing.assert_allclose(actual, expected, atol=1e-7)
        assert a.s.selected is None
        directions.append(actual)
    return directions


def mouse_regression(a, update):
    """Inject a button-free hover between press/release, then a real left drag."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    v = a.view
    a.face_cut()
    update()
    point = a.s.case.data["centers"][10]
    origin = QPoint(*v.display_pos(point))
    other = QPoint(v.width() // 2, v.height() // 3)
    before = v.cam.GetDirectionOfProjection()
    target = int(a.s.case.data["ids"][10])
    for button in (Qt.NoButton, Qt.LeftButton):
        a.pick(-1)
        QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, origin)
        event = QMouseEvent(
            QEvent.MouseMove,
            QPointF(other),
            QPointF(v.mapToGlobal(other)),
            Qt.NoButton,
            button,
            Qt.NoModifier,
        )
        QApplication.sendEvent(v, event)
        QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, origin if button == Qt.NoButton else other)
        update()
        after = v.cam.GetDirectionOfProjection()
        if button == Qt.NoButton:
            assert before == after and a.s.selected is not None
            assert int(a.s.surface()["ids"][a.s.selected]) == target
        else:
            assert not np.allclose(before, after) and a.s.selected is None
    a.face_cut()
    return {"hover_hit": target, "drag_rotated": True}


def exercise(a, update, shot):
    results = {}
    assert a.switch_source(1)
    a.set_field(4)
    a.seek(19)
    a.meshbtn.click()
    a.set_factor(-1)
    a.orient("轴测")
    update()
    assert "MPa" in a.readout.text() and "2.52344" in a.summary.text()
    assert a.s.case.stats["zones"] == 1656
    results["profile_legend"] = legend(a)
    results["profile_canvas"] = list(a.view.rw.GetSize())
    shot("profile")
    a.set_factor(0)
    results["axes"] = test_axes(a, update)
    results["profile_pick"] = clicks(a, update, False)
    results["profile_cut"] = clicks(a, update, True)
    results["pointer"] = mouse_regression(a, update)
    a.pct.setValue(56)
    a.orient("轴测")
    update()
    shot("section")
    a.focusbtn.click()
    update()
    assert a.left.isHidden() and a.right.isHidden() and a.bottom.isHidden()
    shot("focus")
    a.focusbtn.click()
    update()
    assert a.switch_source(0)
    a.set_field(4)
    a.seek(19)
    a.meshbtn.click()
    a.bottom_tab("曲线", True)
    a.select_point(0)
    update()
    assert a.plot.isVisible() and "测点" in a.prophead.text()
    px = round(78 + (a.plot.width() - 280) * 0.4)
    QTest.mouseClick(a.plot, Qt.LeftButton, Qt.NoModifier, QPoint(px, 32))
    update()
    assert a.s.frame == 12 and "480" in a.stepval.text()
    a.seek(19)
    assert a.s.case.stats["zones"] == 3672
    a.locatebtn.click()
    update()
    assert "单元" in a.prophead.text() and "760" in a.stepval.text()
    results["road_legend"] = legend(a)
    results["road_canvas"] = list(a.view.rw.GetSize())
    assert a.s.surface()["ids"][a.s.selected] == 2531
    shot("road")
    a.view.cam.Zoom(2.9)
    a.view.fitted = False
    a.view.rw.Render()
    update()
    assert a.view.overlay.badge.actor.GetVisibility()
    shot("detail")
    a.orient("背视")
    update()
    assert not a.view.overlay.badge.actor.GetVisibility()
    a.face_cut()
    a.select_point(0)
    update()
    a.view.fit()
    a.orient("轴测")
    update()
    shot("probes")
    before = a.horizontal.sizes()
    for button, side in ((a.leftbtn, a.left), (a.rightbtn, a.right)):
        width = a.view.width()
        QTest.mouseClick(button, Qt.LeftButton)
        update()
        assert side.isHidden() and a.view.width() > width
        QTest.mouseClick(button, Qt.LeftButton)
        update()
        assert side.isVisible()
    for dock in (a.horizontal, a.vertical):
        widths = dock.sizes()
        new = widths.copy()
        new[0] += 14 if dock == a.horizontal else -14
        new[1] -= 14 if dock == a.horizontal else -14
        dock.setSizes(new)
        update()
        assert dock.sizes()[0] != widths[0], (widths, dock.sizes())
        dock.setSizes(widths)
        update()
    height = a.view.height()
    a.collapse.click()
    update()
    assert a.stack.isHidden() and a.view.height() > height
    a.collapse.click()
    update()
    assert a.plot.isVisible()
    a.logbtn.click()
    update()
    assert a.log.isVisible() and a.log.toPlainText()
    shot("log")
    results["layout"] = [before, a.horizontal.sizes()]
    results["checks"] = ["units", "scale", "properties", "plot", "docks", "splitters", "log", "probe"]
    return results
