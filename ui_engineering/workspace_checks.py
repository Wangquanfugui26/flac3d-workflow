"""Native object-browser, visibility, annotation and property-table regressions."""

import numpy as np
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtGui import QFontMetrics


def exercise_workspace(a, update, shot):
    assert a.switch_source(0)
    update()
    v = a.view
    s = a.s
    grid = a.scroll
    before = a.size()
    state = {}

    def click(b):
        assert b.isVisible() and b.isEnabled(), b.toolTip()
        QTest.mouseClick(b, Qt.LeftButton)
        update()

    def item(t, o):
        if o.parent():
            o.parent().setExpanded(True)
        t.scrollToItem(o)
        update()
        rect = t.visualItemRect(o)
        assert rect.isValid() and not o.isHidden(), o.text(0)
        QTest.mouseClick(
            t.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(rect.left() + 21, rect.center().y())
        )
        update()

    def obj(kind, i=-1):
        item(a.tree, a.nodes[kind, i])

    def click3d(p):
        QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, QPoint(*p))
        update()

    def zone(j):
        return v.display_pos(s.surface()["faces"][j].mean(axis=0))

    def check_bars():
        assert a.size() == before, (a.size(), before, a.stage)
        for b in [*a.commands.values(), *[i[0] for i in a.common], *a.steps.values()]:
            if b.isVisible():
                assert b.width() >= b.minimumSizeHint().width() - 1, (
                    b.text(),
                    b.width(),
                    b.minimumSizeHint().width(),
                )
                assert b.parentWidget().rect().contains(b.geometry()), (b.text(), b.geometry())

    expected = {
        "项目": {"open", "input", "import"},
        "建模": {"geometry", "material"},
        "网格": {"density"},
        "求解": {"solve", "extra"},
        "结果": {"png"},
        "报告": {"png", "html", "extra"},
    }
    for stage, b in a.steps.items():
        click(b)
        visible = {k for k, w in a.commands.items() if w.isVisible()}
        assert (
            expected[stage] <= visible <= expected[stage] | ({"curves"} if stage == "结果" else set())
        ), (stage, visible)
        assert (a.field_box.isVisible()) == (stage == "结果")
        actions = {k for k, w in a.extra_actions.items() if w.isVisible()}
        assert actions == (
            {"study", "settings", "console", "jsonRun"}
            if stage == "求解"
            else {"zip", "classic", "csv"}
            if stage == "报告"
            else set()
        ), (stage, actions)
        if stage in ("求解", "结果"):
            assert a.stack.isVisible() == (stage == "求解")
        check_bars()
        state[stage] = sorted(visible)
    obj("body")
    assert a.stage == "建模" and "几何" in a.prophead.text() and v.preview
    click(a.findbtn)
    assert a.search.isVisible()
    a.search.setText("顶板砂岩")
    update()
    assert not a.nodes["material", 2].isHidden() and a.nodes["material", 0].isHidden()
    obj("material", 2)
    click(a.findbtn)
    assert a.search.isHidden() and not a.search.text()
    update()
    assert v.material_focus == 2 and a.context == "material"
    assert grid.values["材料参数", "名称"].text(1) == "顶板砂岩"
    assert grid.values["材料参数", "密度"].text(2) == "kg/m³"
    assert grid.values["材料参数", "弹性模量"].text(2) == "MPa"
    assert grid.values["材料参数", "泊松比"].text(2) == ""
    f = grid.font()
    f.setPixelSize(11)
    assert QFontMetrics(f).horizontalAdvance("2500     kg/m³") <= grid.columnWidth(1) - 10
    click(a.foldprops)
    assert all(not g.isExpanded() for g in grid.sections.values())
    click(a.foldprops)
    assert all(g.isExpanded() for g in grid.sections.values())
    item(grid, grid.sections["材料参数"])
    assert not grid.sections["材料参数"].isExpanded()
    click(a.meshbtn)
    assert not grid.sections["材料参数"].isExpanded()
    item(grid, grid.sections["材料参数"])
    assert grid.sections["材料参数"].isExpanded()
    click(a.foldbtn)
    assert not any(n.isExpanded() for n in a.nodes.values())
    click(a.foldbtn)
    assert all(n.isExpanded() for n in a.nodes.values() if n.childCount())
    a.tree.verticalScrollBar().setValue(0)
    a.orient("轴测")
    update()
    assert v.overlay.current_view() == "轴测"
    shot("material")
    click(a.commands["isolate"])
    assert v.filtered is not None and np.all(s.surface()["material"][v.face_map] == 2)
    assert len(v.face_map) < len(s.surface()["ids"])
    check_bars()
    click(a.commands["restore"])
    assert v.face_map is None and not v.hidden
    obj("zones")
    assert a.stage == "网格" and v.actor.GetProperty().GetEdgeVisibility()
    a.orient("正视")
    update()
    original = s.surface()["ids"].copy()
    m = s.surface()
    front = np.all(m["faces"][:, :, 1] == m["faces"][:, :, 1].min(), axis=1)

    # Sample the original front face centers of every layer after hiding another layer.
    def center(layer):
        ids = np.flatnonzero(front & (m["material"] == layer))
        return int(ids[len(ids) // 2])

    n = center(0)
    a.nodes["materials", -1].setExpanded(True)
    a.tree.scrollToItem(a.nodes["material", 0])
    update()
    click(a.eyes[0])
    assert v.hidden == {0} and "隐藏 1" in a.mode.text()
    assert v.pick(*zone(n)) == -1
    np.testing.assert_array_equal(original, s.surface()["ids"])
    np.testing.assert_array_equal(v.filtered.cell_data["zone_id"], original[v.face_map])
    filtered = []
    for k in [1, 2, 3]:
        i = center(k)
        click3d(zone(i))
        assert s.selected == i, (i, s.selected)
        filtered.append(int(original[i]))
    a.tree.scrollToItem(a.nodes["body", -1])
    update()
    click(a.eyes[-1])
    assert not v.actor.GetVisibility() and v.pick(*zone(n)) == -1
    click(a.eyes[-1])
    assert v.actor.GetVisibility() and v.pick(*zone(n)) == n
    click(a.selectbtn)
    click3d(zone(n))
    assert s.selected is None
    click(a.selectbtn)
    click3d(zone(n))
    assert s.selected == n
    assert str(original[n]) in a.coords.text()
    obj("case", 0)
    assert s.index == 0 and a.stage == "求解" and a.log.isVisible() and ".log" in a.log.toPlainText()
    assert s.case.stats["zones"] == 3128
    obj("case", 1)
    assert s.index == 1 and s.case.stats["zones"] == 3672
    obj("field", 4)
    assert a.stage == "结果" and s.field == 4 and not v.preview
    a.seek(19)
    obj("point", 0)
    assert s.cut and s.selected is not None and int(s.surface()["ids"][s.selected]) == 2531
    assert a.plot.isVisible() and a.timeline.isVisible()
    assert a.points.fontMetrics().horizontalAdvance(a.points.currentText()) <= a.points.width() - 27
    assert a.tree.currentItem() == a.probe_nodes[0] and "测点" in a.prophead.text()
    assert grid.values["竖向应力", "B  #2531"].text(2) == "MPa"
    # Verify a genuinely filtered cap keeps its original id and value.
    a.set_hidden({0})
    update()
    i = int(s.traces()[1][0])
    cap_pt = v.display_pos(s.case.data["centers"][i])
    click3d(cap_pt)
    assert s.selected >= s.surface()["cap_start"] and int(s.surface()["ids"][s.selected]) == 2531
    np.testing.assert_allclose(s.values()[s.selected], s.case.data["stress"][s.frame, i], atol=1e-12)
    a.show_layers()
    a.locate()
    update()
    old = v.cam.GetParallelScale()
    assert a.zoomin in a.view_options.actions() and a.zoomout in a.view_options.actions()
    a.zoomin.trigger()
    update()
    assert v.cam.GetParallelScale() < old
    a.zoomout.trigger()
    update()
    np.testing.assert_allclose(v.cam.GetParallelScale(), old)
    v.zoom(3.25)
    update()
    x0, y0 = v.ren.GetOrigin()
    width, height = v.ren.GetSize()
    d = v.devicePixelRatioF()
    w, h = v.rw.GetSize()
    axis = v.marker.GetRepresentation().GetRenderer()
    assert axis.GetOrigin()[0] >= x0 + width
    assert v.overlay.legend.actor.GetPosition()[0] >= x0 + width
    assert v.overlay.bar.actor.GetPosition()[1] + round(29 * d) <= y0
    hits = s.selected
    for pos in [
        (round((w - 80 * d) / d), round(h * 0.3 / d)),
        (round(width * 0.5 / d), round((h - 12 * d) / d)),
    ]:
        assert not v.in_model(*pos) and v.pick(*pos) == -1
        click3d(pos)
        assert s.selected == hits
    check_bars()
    assert "#2531" in a.prophead.text() and v.overlay.current_view() == "正视"
    assert grid.topLevelItem(0).child(0).text(0) == "竖向应力"
    assert grid.topLevelItem(0).child(0).text(1) == "-0.957531"
    assert grid.topLevelItem(0).child(0).text(2) == "MPa"
    shot("picked")
    click(a.focusbtn)
    assert a.bottom.isHidden() and a.right.isHidden() and a.left.isHidden()
    click(a.focusbtn)
    assert a.plot.isVisible() and s.selected == hits
    click(a.collapse)
    assert a.stack.isHidden() and a.timeline.isVisible()
    click(a.steps["求解"])
    assert a.log.isVisible()
    click(a.steps["结果"])
    assert a.stack.isHidden()
    check_bars()
    obj("point", 1)
    assert int(s.surface()["ids"][s.selected]) == 2448
    click(a.ab[0])
    assert s.traces()[0] is None and s.selected is None
    assert "无对应单元" in [row.text(1) for row in grid.values.values()]
    return {
        "commands": state,
        "masked_ids": filtered,
        "masked_cap": 2531,
        "viewport": [x0, y0, width, height],
        "rails": True,
        "units": True,
        "missing": True,
        "objects": True,
    }
