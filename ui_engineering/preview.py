"""Isolated desktop prototype. Run with the preview environment; never starts a solve on load."""

from pathlib import Path
import csv, json, os, sys, subprocess
from PySide6 import QtCore as C, QtWidgets as W, QtGui as G
from controls import case_id, row, text, btn, icon, combo, line, Plot, STYLE
from results import Session, key_value, label
from workflow import Workflow
from solving import Solve, recent_runs, run_item
from strength_editor import StrengthEditor
from inspector import PropertyGrid
from scene import Scene
from annotations import VIEWS
from flac3d_workflow.motion import STATE
from flac3d_workflow.study import write_atomic

STAGES = ("项目", "建模", "网格", "求解", "结果", "报告")
HOME = Path.home() / "FLAC3D-Workflow"
METRICS = {
    "总位移 · mm": 0,
    "竖向位移 · mm": 3,
    "剪应变增量": 1,
    "竖向应力 · MPa": 4,
    "水平位移 · mm": 5,
}


def panel(name, vertical=False, margin=0, gap=2):
    obj = W.QWidget()
    obj.setObjectName(name)
    lay = row(obj, margin, gap, vertical)
    return obj, lay


def add(l, *widgets):
    for v in widgets:
        if v is None:
            l.addStretch()
        else:
            l.addWidget(v)


class Workbench(Workflow, W.QMainWindow):
    def __init__(self, catalog):
        super().__init__()
        self.s = None
        self.stage = "结果"
        self.tab = "曲线"
        self.cap = None
        self.stratum = 0
        self.catalog = catalog
        self.context = "field"
        self.restore_layout = None
        self.panel_h = 146
        self._opening = True
        self.compact = None
        self.setWindowIcon(icon("brand", "#159b9c"))
        self.setWindowTitle("岩土工作台   /   V4 工程版")
        self.setStyleSheet(STYLE)
        self.timer = C.QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.next_frame)
        root, layout = panel("paper", True, 0, 0)
        self.setCentralWidget(root)
        self.nav, l = panel("nav", False, 0, 2)
        self.nav.setFixedHeight(32)
        self.brand = text("岩土工作台", "brand")
        logo = text("")
        logo.setPixmap(icon("brand", "#007c74").pixmap(20, 20))
        l.addSpacing(11)
        add(l, logo, self.brand)
        l.addSpacing(16)
        l.addWidget(line(True))
        l.addSpacing(4)
        self.steps = {}
        for n in STAGES:
            b = btn(n, lambda name=n: self.goto(name), name="stage", check=True)
            b.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Expanding)
            self.steps[n] = b
            l.addWidget(b)
        self.library = combo([item["name"] for item in catalog], self.switch_source)
        self.library.setObjectName("switcher")
        self.library.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.library.setMinimumContentsLength(10)
        self.library.setToolTip("切换计算项目")
        self.leftbtn = btn("", lambda: self.toggle_panel(self.left), "left", "切换工程树   Ctrl+1", "top")
        self.rightbtn = btn("", lambda: self.toggle_panel(self.right), "right", "切换属性   Ctrl+2", "top")
        self.focusbtn = btn("专注", self.focus_view, "focus", "专注模式   F11", "focus", True)
        add(l, None, self.library)
        l.addSpacing(9)
        add(l, self.leftbtn, self.rightbtn, line(True), self.focusbtn)
        l.addSpacing(7)
        self.tools, l = panel("tools", False, 3, 3)
        self.tools.setFixedHeight(30)
        self.solve = Solve(self)
        self.setup_tools(l)
        add(layout, self.nav, self.tools)
        self.vertical = W.QSplitter(C.Qt.Vertical)
        self.horizontal = W.QSplitter(C.Qt.Horizontal)
        for sp in (self.vertical, self.horizontal):
            sp.setHandleWidth(3)
            sp.setChildrenCollapsible(False)
        layout.addWidget(self.vertical, 1)
        self.vertical.addWidget(self.horizontal)

        def dock(name):
            body, content = panel("paper", True, 0, 0)
            bar, top = panel("docktitle", False, 2, 1)
            bar.setFixedHeight(33)
            heading = text(name, "heading")
            heading.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
            top.addSpacing(8)
            top.addWidget(heading, 1)
            content.addWidget(bar)
            self.horizontal.addWidget(body)
            return body, content, top, heading

        self.left, l, top, _ = dock("工程浏览器")
        self.left.setMinimumWidth(143)
        self.findbtn = btn("", self.toggle_search, "find", "筛选对象   Ctrl+F", "rowAction", True)
        self.foldbtn = btn("", self.fold_tree, "fold", "折叠或展开所有分支", "rowAction")
        add(top, self.findbtn, self.foldbtn)
        self.setup_browser(l)
        self.search.hide()
        self.center, l = panel("paper", True, 0, 0)
        self.horizontal.addWidget(self.center)
        self.center.setMinimumSize(347, 220)
        self.viewport, viewlay = panel("readout", True, 0, 0)
        self.heads, k = panel("heads", False, 3, 2)
        self.heads.setFixedHeight(28)
        self.ab = [
            btn(x, lambda i=i: self.switch_case(i), name="case", check=True) for i, x in enumerate("AB")
        ]
        self.readout = text("", "canvas")
        self.readout.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.summary = text("", "stat")
        add(k, *self.ab)
        k.addWidget(self.readout, 1)
        k.addWidget(self.summary)
        viewlay.addWidget(self.heads)
        self.clipbar, k = panel("cutbar", False, 2, 3)
        self.clipbar.setFixedHeight(25)
        self.clipbar.setMaximumWidth(480)
        k.setContentsMargins(3, 1, 4, 1)
        self.ax = combo(["X 向", "Y 向", "Z 向"], self.change_axis)
        self.side = btn("保留 +Y", self.flip, tip="切换保留侧")
        self.pct = W.QSlider(C.Qt.Horizontal)
        self.pct.setRange(1, 99)
        self.pct.setMinimumWidth(44)
        self.pct.valueChanged.connect(self.update_cut)
        self.cutpos = text("", "position")
        self.facebtn = btn("正对切面", self.face_cut)
        add(
            k,
            self.ax,
            self.side,
            self.pct,
            self.cutpos,
            self.facebtn,
        )
        self.toolbar.insertWidget(self.clip_slot, self.clipbar, 5)
        self.view = Scene(self.viewport)
        self.view.picked.connect(self.pick)
        viewlay.addWidget(self.view, 1)
        l.addWidget(self.viewport, 1)
        self.timeline, k = panel("transport", False, 2, 5)
        self.timeline.setFixedHeight(25)
        k.setContentsMargins(2, 0, 2, 0)
        self.playbtn = btn("回放", self.play, "run", "播放 / 暂停   Space")
        self.time = W.QSlider(C.Qt.Horizontal)
        self.time.setRange(0, 30)
        self.time.setMinimumWidth(40)
        self.time.valueChanged.connect(self.seek)
        self.stepval = text("", "step")
        self.stepval.setMinimumWidth(67)
        self.endbtn = btn("终态", lambda: self.seek(-1), check=True)
        add(k, self.playbtn, self.time, self.stepval, self.endbtn)
        self.right, l, top, self.prophead = dock("属性")
        self.right.setMinimumWidth(194)
        self.foldprops = btn("", self.fold_properties, "fold", "折叠或展开所有属性组", "rowAction")
        top.addWidget(self.foldprops)
        self.strength = StrengthEditor(self)
        l.addWidget(self.strength)
        self.scroll = PropertyGrid()
        l.addWidget(self.scroll, 1)
        self.horizontal.setStretchFactor(1, 1)
        self.bottom, b = panel("paper", True, 0, 0)
        self.vertical.addWidget(self.bottom)
        self.vertical.setStretchFactor(0, 1)
        self.plotbar, k = panel("plotbar", False, 2, 4)
        self.plotbar.setFixedHeight(29)
        self.curvebtn = btn("测点曲线", lambda: self.bottom_tab("曲线"), "probe", name="tab", check=True)
        self.logbtn = btn("求解日志", lambda: self.bottom_tab("日志"), "log", name="tab", check=True)
        self.points = combo([], self.select_point)
        self.points.setObjectName("probeReadout")
        self.points.setFixedWidth(170)
        self.variable = combo(list(METRICS), self.change_variable)
        self.variable.setFixedWidth(137)
        self.locatebtn = btn("定位", self.locate, "target", "在原始中剖面定位当前测点")
        self.csvbtn = btn("CSV", lambda: self.export("csv"), "save", "导出测点曲线 CSV")
        self.collapse = btn("", lambda: self.bottom_tab(self.tab), "down", "收起或展开底栏")
        add(k, self.curvebtn, self.logbtn, self.points, self.variable, self.locatebtn, self.csvbtn)
        self.dockSpace = W.QWidget()
        k.addWidget(self.dockSpace, 1)
        self.transport_rule = line(True)
        k.addWidget(self.transport_rule)
        k.addWidget(self.timeline, 2)
        k.addWidget(self.collapse)
        b.addWidget(self.plotbar)
        self.stack = W.QStackedWidget()
        self.plot = Plot()
        self.plot.seek.connect(self.seek)
        self.log = W.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setLineWrapMode(W.QPlainTextEdit.NoWrap)
        self.stack.addWidget(self.plot)
        self.stack.addWidget(self.log)
        self.stack.setMinimumHeight(77)
        b.addWidget(self.stack, 1)
        status, stat = panel("status", False, 0, 0)
        status.setFixedHeight(21)
        self.foot = text("", "foot")
        self.foot.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.coords = text("", "coords")
        self.mode = text("选择", "mode")
        add(stat, self.mode, line(True))
        stat.addWidget(self.foot, 1)
        stat.addWidget(self.coords)
        self.view.hovered.connect(self.hover)
        layout.addWidget(status)
        for key, fn in (
            ("F11", self.focus_view),
            ("F5", self.solve.current),
            ("F7", self.toggle_cut),
            ("F8", self.swap),
            ("F9", lambda: self.goto("报告")),
            ("Home", self.fit_scene),
            ("Ctrl+O", lambda: self.open_path(False)),
            ("Space", self.play),
            ("Escape", lambda: self.pick(-1)),
            ("Ctrl+1", self.leftbtn.click),
            ("Ctrl+2", self.rightbtn.click),
            ("Ctrl+3", self.collapse.click),
            ("Ctrl+F", self.toggle_search),
            ("+", lambda: self.zoom_scene(1.25)),
            ("-", lambda: self.zoom_scene(0.8)),
        ):
            G.QShortcut(G.QKeySequence(key), self).activated.connect(fn)
        self.horizontal.splitterMoved.connect(lambda *_: self.caption())
        self.vertical.splitterMoved.connect(self.remember_height)
        # Only measure essential controls before the first native resize.
        self.library.setFixedWidth(166)
        self.clipbar.hide()
        self.stack.hide()
        self.dock_pref = {}

    def toggle_search(self):
        if self.restore_layout:
            self.focus_view()
        self.left.show()
        opening = self.search.isHidden()
        self.search.setVisible(opening)
        self.update_tools()
        self.findbtn.setChecked(opening)
        if opening:
            self.search.setFocus()
            self.search.selectAll()
        else:
            self.search.clear()
            self.tree.setFocus()

    def fold_tree(self):
        branches = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        if any(n.isExpanded() for n in branches):
            self.tree.collapseAll()
        else:
            self.tree.expandAll()

    def fold_properties(self):
        if any(n.isExpanded() for n in self.scroll.sections.values()):
            self.scroll.collapseAll()
        else:
            self.scroll.expandAll()

    def remember_height(self, *_):
        if self.stack.isVisible():
            self.panel_h = self.vertical.sizes()[1]

    def begin(self, index=0):
        self.view.Initialize()
        self.adapt()
        self.switch_source(index)
        self._opening = False
        C.QTimer.singleShot(0, self.caption)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "compact") and not self._opening:
            self.adapt()

    def adapt(self):
        w, h = self.width(), self.height()
        small = w < 1160 or h < 690
        self.nav.setFixedHeight(30 if small else 32)
        # Keep both dock titles and the six stages available on a scaled laptop.
        self.brand.setVisible(w >= 838)

        self.locatebtn.setText("" if w < 900 else "定位")
        self.library.setFixedWidth(165 if w < 1060 else 220)
        self.points.setFixedWidth(161 if w < 1100 else 188)
        self.variable.setFixedWidth(120 if w < 1100 else 137)
        self.curvebtn.setText("曲线" if small else "历史曲线")
        self.logbtn.setText("日志" if small else "求解日志")
        self.playbtn.setText("" if small else ("暂停" if self.timer.isActive() else "回放"))
        self.csvbtn.setText("" if small else "CSV")
        self.stepval.setMinimumWidth(57 if small else 67)
        self.update_tools()
        if self.compact != small:
            self.compact = small
            side = 154 if small else (203 if w >= 1640 else 183)
            props = 200 if small else (258 if w >= 1640 else 232)
            self.horizontal.setSizes([side, w - side - props - 6, props])
            self.panel_h = 120 if small else (181 if h >= 970 else 143)
            self.set_bottom_size()
        C.QTimer.singleShot(0, self.caption)

    def set_bottom_size(self):
        height = self.plotbar.height() if self.stack.isHidden() else self.panel_h
        self.vertical.setSizes([max(180, self.vertical.height() - height - 4), height])

    def focus_view(self):
        if self.restore_layout is None:
            self.restore_layout = (
                [not p.isHidden() for p in (self.left, self.right, self.bottom)],
                self.horizontal.sizes(),
                self.vertical.sizes(),
            )
            for obj in (self.left, self.right, self.bottom):
                obj.hide()
        else:
            visible, h, v = self.restore_layout
            self.restore_layout = None
            for obj, vis in zip((self.left, self.right, self.bottom), visible):
                obj.setVisible(vis)
            self.horizontal.setSizes(h)
            self.vertical.setSizes(v)
        C.QTimer.singleShot(0, self.caption)
        self.focusbtn.setChecked(self.restore_layout is not None)
        self.update_tools()
        self.focusbtn.setToolTip("还原布局   F11" if self.restore_layout else "专注模式   F11")

    def toggle_panel(self, panel):
        if self.restore_layout:
            self.focus_view()
            panel.show()
            self.update_tools()
            return
        panel.setVisible(not panel.isVisible())
        self.update_tools()
        C.QTimer.singleShot(0, self.caption)

    def msg(self, t):
        self.foot.setText(t)
        self.foot.setToolTip(t)

    def menu(self, source, items):
        m = W.QMenu(self)
        for a, fn in items:
            m.addAction(a, fn)
        m.exec(source.mapToGlobal(C.QPoint(0, source.height())))

    def open_menu(self):
        self.menu(
            self.openbtn,
            [
                ("打开工作区…   Ctrl+O", lambda: self.open_path(False)),
                ("打开计算目录…", lambda: self.open_path(True)),
            ],
        )

    def view_menu(self):
        for action in self.view_options.actions():
            if action.isCheckable():
                action.setChecked(action.text() == self.view.overlay.current_view())
        self.view_options.popup(self.more.mapToGlobal(C.QPoint(0, self.more.height() + 4)))

    def open_path(self, directory):
        if self.solve.busy:
            return
        self.stop()
        name = (
            W.QFileDialog.getExistingDirectory(self, "计算目录", str(HOME))
            if directory
            else W.QFileDialog.getOpenFileName(
                self, "分析工作区", str(HOME / "projects"), "分析工作区 (*.fwz)"
            )[0]
        )
        if not name:
            return
        item = (run_item(Path(name)) if directory else None) or {"files": [name], "name": Path(name).stem}
        self.catalog.append(item)
        self.library.addItem(item["name"])
        if not self.switch_source(len(self.catalog) - 1):
            self.catalog.pop()
            self.library.removeItem(self.library.count() - 1)

    def switch_source(self, index):
        if self.solve.busy:
            return False
        self.stop()
        W.QApplication.setOverrideCursor(C.Qt.WaitCursor)
        try:
            new = Session(self.catalog[index])
            if any(
                c.road and not {"shape", "width", "height", "pressure", "ratio"} <= c.raw.keys()
                for c in new.cases
            ):
                raise ValueError("巷道断面或荷载参数缺失")
            if self.catalog[index].get("run"):
                new.field = 3 if new.case.road else 1
            new.surface()
        except Exception as exc:
            self.library.setCurrentIndex(getattr(self, "current", -1))
            self.msg("打开失败，原视图保留    ·    " + str(exc))
            return False
        finally:
            W.QApplication.restoreOverrideCursor()
        if self.s:
            self.s.release()
        if self.restore_layout:
            self.focus_view()
        self.strength.clear()
        self.current = index
        self.library.setCurrentIndex(index)
        self.s = new
        self.selectbtn.setChecked(True)
        self.view.query = True
        self.view.hidden = set()
        self.view.material_focus = None
        self.tree_key = None
        self.search.clear()
        self.scroll.closed.clear()
        self.context = "field"
        self.stratum = 0
        self.view.key = None
        self.stage = "结果"
        self.tab = "曲线"
        self.bottom.setMaximumHeight(16777215)
        self.stack.hide()
        self.dock_pref.clear()
        if self.s.field in METRICS.values():
            self.variable.setCurrentIndex(list(METRICS.values()).index(self.s.field))
            self.change_variable(self.variable.currentIndex())
        self.plot.s = self.s
        self.plot.hover = None
        self.context = "field"
        self.setWindowTitle(self.catalog[index]["name"] + "    /    岩土工作台 · V4 工程版")
        self.refresh(full=True, fit=True)
        return True

    def goto(self, name):
        self.stop()
        if self.stage != name and name in ("建模", "项目", "报告", "求解"):
            self.s.selected = None
        self.stage = name
        self.context = "field"
        if self.restore_layout and name != "结果":
            self.focus_view()
        self.default_dock(name)
        if not self.restore_layout:
            self.right.show()
        self.refresh(full=True)

    def refresh(self, full=False, fit=False):
        s = self.s
        preview = self.stage in ("建模", "网格")
        self.timeline.setVisible(self.stage == "结果")
        self.transport_rule.setVisible(self.stage == "结果")
        self.dockSpace.setVisible(self.stage != "结果")
        self.field_box.setVisible(self.stage == "结果")
        self.probebtn.setEnabled(not preview)
        self.meshbtn.setEnabled(self.stage != "网格")
        self.meshbtn.setChecked(s.edges or self.stage == "网格")
        self.cutbtn.setChecked(s.cut)
        self.clipbar.setVisible(s.cut)
        self.field_box.setCurrentIndex(s.field)
        self.endbtn.setChecked(s.frame < 0)
        with C.QSignalBlocker(self.time):
            self.time.setValue(max(s.frame, 0))
        self.stepval.setText(s.step)
        self.ax.setCurrentIndex("XYZ".index(s.axis))
        with C.QSignalBlocker(self.pct):
            self.pct.setValue(s.pct)
        self.side.setText("保留 " + ("+" if s.high else "−") + s.axis)
        if s.cut:
            self.cutpos.setText(f"{s.surface()['cut_at']:.3f} m")
        for i, b in enumerate(self.ab):
            b.setVisible(i < len(s.cases))
            if i < len(s.cases):
                b.setChecked(i == s.index)
                b.setText(case_id(s, i) + "  " + (s.pair.labels[i] if s.pair else "当前工况"))
        for n, b in self.steps.items():
            b.setChecked(n == self.stage)
        self.update_summary()
        self.summary.setVisible(True)
        if full:
            self.build_tree()
            self.props()
            self.update_bottom()
        self.render(fit)
        self.update_tools()
        self.msg(
            {
                "建模": "选择岩层或单元   ·   右侧修改强度并复制为新工况"
                if not s.case.road
                else "当前显示归档几何与材料   ·   编辑将打开独立 0.20 副本",
                "求解": "原工况保留   ·   待复制的岩层参数尚未计算"
                if self.strength.dirty and not self.solve.busy
                else "F5 用当前工况输入启动 FLAC3D   ·   新结果将另存",
                "报告": "选择输出格式   ·   PNG 包含完整视图、图例与比例尺",
                "网格": "已计算的体网格   ·   单击表面或切面查询单元",
                "项目": "只读浏览   ·   可打开工作区或已有结果目录",
            }.get(
                self.stage,
                "左键旋转    ·    中键平移    ·    滚轮缩放    ·    双击全图    |    计算步不代表物理时间",
            )
        )

    def update_summary(self):
        pending = self.strength.dirty or (self.solve.busy and self.solve.variant)
        self.summary.setText(("原结果   " if pending else "") + key_value(self.s.case))

    def render(self, fit=False):
        s = self.s
        self.stepval.setText(s.step)
        self.endbtn.setChecked(s.frame < 0)
        self.view.material_focus = (
            self.stratum if self.stage == "建模" and self.context in ("material", "cell") else None
        )
        self.view.update_field(s, self.stage, fit)
        self.hover(-1)
        self.plot.update()
        self.caption()

    def caption(self):
        if not self.s:
            return
        s = self.s
        width = self.center.width()
        for i, b in enumerate(self.ab):
            if i < len(s.cases):
                name = case_id(s, i) + "   " + (s.pair.labels[i] if s.pair else "当前工况")
                b.setText(name if width > 640 else case_id(s, i))
                b.setToolTip(name)
        self.facebtn.setText("正对切面" if self.width() >= 1170 else "正对")
        pcs = [
            (self.materials()[self.stratum]["name"] if self.context in ("material", "cell") else "断面几何")
            if self.stage == "建模"
            else "体网格"
            if self.stage == "网格"
            else label(s.field)
        ]
        if self.stage not in ("建模", "网格"):
            pcs.append(s.step)
            if s.frame >= 0 and not s.case.road:
                pcs.append(f"折减 {s.case.stats['factor']:g}")
            if s.magnification:
                pcs.append(f"变形 ×{s.magnification:g}")
        if s.cut:
            pcs.append(f"{s.axis} = {s.surface()['cut_at']:.3f} m")
        full = "   ·   ".join(pcs)
        self.readout.setToolTip(full)
        budget = (
            width
            - sum(b.sizeHint().width() + 3 for b in self.ab if not b.isHidden())
            - self.summary.sizeHint().width()
            - 32
        )
        while len(pcs) > 1 and self.readout.fontMetrics().horizontalAdvance("   ·   ".join(pcs)) > budget:
            pcs.pop()
        self.readout.setText("   ·   ".join(pcs))

    def orient(self, key):
        self.view.orient(VIEWS[key])
        self.msg("视角已切换至" + key + "   ·   正交投影")

    def pick(self, i):
        s = self.s
        s.selected = i if i >= 0 else None
        self.context = "cell" if i >= 0 else "field"
        if i >= 0 and self.stage != "结果" and self.stage not in ("建模", "网格"):
            self.goto("结果")
        if self.stage == "结果" and self.tree.currentItem() in self.probe_nodes:
            self.tree.setCurrentItem(self.fields[s.field])
        self.view.select(s.selected)
        if i >= 0:
            m = s.surface()
            summary = f"已选单元  #{m['ids'][i]}"
            if "material" in m:
                summary += "     |     " + s.case.raw["strata"][m["material"][i]]["name"]
            if self.stage == "结果":
                value = s.values()[i]
                summary += (
                    "     |     "
                    + label(s.field)
                    + "   "
                    + (STATE[int(value)] if s.field == 2 else f"{value:.6g}")
                )
            if self.stage == "建模" and "material" in m:
                self.stratum = int(m["material"][i])
            self.msg(summary)
        else:
            self.msg("单击模型查询单元   ·   结果阶段可设为中剖面测点")
        if self.stage == "建模":
            self.render()
        self.sync_tree()
        self.hover(-1)
        self.props()
        self.scroll.verticalScrollBar().setValue(0)

    def set_field(self, index):
        self.s.field = index
        if index in METRICS.values():
            self.variable.setCurrentIndex(list(METRICS.values()).index(index))
            self.change_variable(self.variable.currentIndex())
        self.goto("结果")

    def choose_material(self, i):
        if self.restore_layout:
            self.focus_view()
        self.stratum = i
        self.s.selected = None
        self.stop()
        self.right.show()
        self.default_dock("建模")
        self.context = "material"
        self.stage = "建模"
        self.view.hidden.discard(i)
        self.refresh(full=True)

    def set_color(self, name):
        self.s.ramp = name
        self.render()
        C.QTimer.singleShot(0, self.props)

    def set_factor(self, f):
        self.s.factor = f
        self.props()
        self.render()

    def toggle_mesh(self):
        self.s.edges = not self.s.edges
        self.refresh()
        self.props()

    def toggle_cut(self):
        self.stop()
        self.s.cut = not self.s.cut
        self.plane_changed()
        if self.s.cut:
            self.face_cut()

    def change_axis(self, i):
        self.s.axis = "XYZ"[i]
        self.plane_changed()
        self.face_cut()

    def flip(self):
        self.s.high = not self.s.high
        self.plane_changed()
        self.face_cut()

    def face_cut(self):
        s = self.s
        self.view.orient(
            {"X": ((-90, 0), (90, 0)), "Y": ((0, 0), (180, 0)), "Z": ((0, -90), (0, 90))}[s.axis][
                int(not s.high)
            ]
        )

        self.msg(
            f"正对切面   ·   {s.axis} = {s.surface()['cut_at']:.3f} m   ·   {self.side.text()}   ·   {self.view.overlay.current_view()}"
        )

    def update_cut(self, p):
        self.s.pct = p
        self.plane_changed()

    def plane_changed(self):
        self.s.selected = None
        self.context = (
            "material"
            if self.stage == "建模" and self.context in ("material", "cell")
            else "cut"
            if self.s.cut
            else "field"
        )
        self.sync_tree()
        try:
            self.s.surface()
        except ValueError as exc:
            self.s.cut = False
            self.refresh()
            self.msg("已恢复完整模型    " + str(exc))
            return
        self.refresh()
        self.props()
        if self.s.cut:
            self.msg(
                f"剖切   {self.s.axis} = {self.s.surface()['cut_at']:.3f} m    ·    {self.side.text()}    ·    拖动滑块移动切面"
            )
        else:
            self.msg("已关闭剖切，恢复外表面")

    def swap(self):
        if self.s.pair:
            self.switch_case(1 - self.s.index)

    def switch_case(self, i):
        if self.solve.busy:
            return
        s = self.s
        self.stop()
        if i == s.index:
            self.ab[i].setChecked(True)
            return
        if s.cut:
            s._cut(i, s.axis, s.pct, s.high)
        self.strength.clear()
        s.index = i
        self.view.hidden = set()
        s.selected = None
        self.stratum = min(self.stratum, len(self.materials()) - 1)
        if self.context == "cell":
            self.context = "material" if self.stage == "建模" else "field"
        self.refresh(full=True)
        self.msg(
            f"当前工况  {'AB'[i]}    {s.pair.labels[i]}    ·    {s.case.stats['zones']:,} 单元    ·    {s.step}    ·    已恢复全部地层"
        )

    def probe(self):
        s = self.s
        if s.selected is None:
            self.msg("请先在视窗中单击一个岩土单元，再设为测点。")
            return
        try:
            s.add_probe()
        except ValueError as exc:
            self.msg(str(exc))
            return
        self.context = "point"
        self.s.selected = None
        self.hover(-1)
        self.view.select(None)
        self.build_tree()
        self.props()
        self.bottom_tab("曲线", True)
        self.msg("已在原始中剖面按面心的 X、Z 坐标取样。切换工程前请导出要保留的测点。")

    def locate(self):
        s = self.s
        if s.probe < 0:
            return
        record = s.traces()[s.index]
        if record is None:
            self.pick(-1)
            self.msg(f"M{s.probe + 1} 在当前工况没有对应单元。未移动到其他位置。")
            return
        zone = s.case.data["ids"][record[0]]
        m = s._cut(s.index, "Y", 50, True)
        cap = m["cap_start"]
        chosen = (m["ids"][cap:] == zone).nonzero()[0]
        if len(chosen) != 1:
            self.msg("无法在中剖面唯一定位此单元")
            return
        if self.view.hidden:
            layer = int(m["material"][int(chosen[0] + cap)]) if "material" in m else 0
            self.view.hidden.discard(layer)
        s.cut, s.axis, s.pct, s.high = True, "Y", 50, True
        s.selected = None
        self.goto("结果")
        self.face_cut()
        self.pick(int(chosen[0] + cap))

    def change_variable(self, i):
        self.plot.column = list(METRICS.values())[i]
        self.plot.update()
        if self.context == "point":
            self.props()

    def select_point(self, i):
        self.s.probe = i
        self.stop()
        self.s.selected = None
        if self.stage != "结果":
            self.goto("结果")
        self.context = "point"
        self.hover(-1)
        self.view.select(None)
        self.update_bottom()
        self.props()
        if i >= 0:
            self.tree.setCurrentItem(self.probe_nodes[i])
        self.scroll.verticalScrollBar().setValue(0)

    def default_dock(self, name):
        if self.restore_layout:
            return
        tab, opened = self.dock_pref.get(name, ("日志", True) if name == "求解" else ("曲线", False))
        self.tab = tab
        self.bottom.setMaximumHeight(16777215)
        self.stack.setVisible(opened)
        self.set_bottom_size()

    def bottom_tab(self, tab, force=False):
        if self.restore_layout:
            self.focus_view()
        opened = force or self.stack.isHidden() or tab != self.tab
        self.tab = tab
        self.dock_pref[self.stage] = (tab, opened)
        self.bottom.setMaximumHeight(16777215)
        self.stack.setVisible(opened)
        if opened:
            self.set_bottom_size()
        self.update_bottom()

    def update_bottom(self):
        graph = self.tab == "曲线"
        opened = not self.stack.isHidden()
        self.stack.setCurrentIndex(0 if graph else 1)
        self.curvebtn.setChecked(graph and opened)
        self.logbtn.setChecked(not graph and opened)
        self.collapse.setIcon(icon("down" if opened else "up"))
        for w in (self.points, self.variable, self.locatebtn, self.csvbtn):
            w.setVisible(graph and opened and bool(self.s.points))
        self.update_tools()
        self.points.clear()
        for j, (x, z) in enumerate(self.s.points):
            label = f"M{j + 1}  X{x:.2f}  Z{z:.2f}"
            self.points.addItem(label)
            self.points.setItemData(j, f"M{j + 1}    X {x:g} m    Z {z:g} m", C.Qt.ToolTipRole)
        self.points.setCurrentIndex(self.s.probe)
        self.plot.update()
        if not graph and opened:
            self.log.setPlainText(self.solve.transcript())
            if self.solve.busy:
                self.log.moveCursor(G.QTextCursor.End)
        if not opened:
            height = self.plotbar.height()
            self.bottom.setMaximumHeight(height)
            self.vertical.setSizes([self.height(), height])
        else:
            self.bottom.setMaximumHeight(16777215)
            if self.vertical.sizes()[1] < 100:
                self.set_bottom_size()

    def stop(self):
        self.timer.stop()
        self.playbtn.setIcon(icon("run"))
        self.playbtn.setText("" if self.compact else "回放")

    def play(self):
        if self.timer.isActive():
            self.stop()
            return
        if self.stage != "结果":
            self.goto("结果")
        if self.s.frame < 0 or self.s.frame >= 30:
            self.seek(0)
        self.playbtn.setIcon(icon("pause"))
        self.playbtn.setText("" if self.compact else "暂停")
        self.timer.start()

    def next_frame(self):
        self.seek(min(30, self.s.frame + 1))
        if self.s.frame >= 30:
            self.stop()

    def seek(self, i):
        if i < 0:
            self.stop()
        s = self.s
        if self.stage in ("建模", "网格"):
            self.goto("结果")
        changed = (s.frame < 0) != (i < 0)
        s.frame = i
        with C.QSignalBlocker(self.time):
            self.time.setValue(max(0, i))
        self.render()
        if self.context == "point":
            self.props()
        elif s.selected is not None:
            before = self.scroll.verticalScrollBar().value()
            self.pick(s.selected)
            self.scroll.verticalScrollBar().setValue(before)
        elif changed:
            self.props()

    def export(self, ext):
        self.stop()
        default = HOME / "V4工程验收" / "出图"
        default.mkdir(parents=True, exist_ok=True)
        path = W.QFileDialog.getSaveFileName(
            self,
            "导出",
            str(default / ("工况" + case_id(self.s, self.s.index) + "-" + self.s.step + "." + ext)),
            f"{ext.upper()} (*.{ext})",
        )[0]
        if not path:
            return
        try:
            self.write_file(Path(path), ext)
            self.msg("已导出    " + path)
        except Exception as exc:
            self.msg("导出失败    " + str(exc))

    def write_file(self, path, ext):
        if path.suffix.lower() != "." + ext:
            raise ValueError("请使用 ." + ext + " 后缀")
        if ext == "png":
            if not self.snapshot(self.viewport).save(str(path), "PNG"):
                raise OSError("无法写入图片")
        elif ext == "csv" and not self.s.pair:
            rec = self.s.traces()[0]
            if not rec:
                raise ValueError("当前测点无对应单元")
            idx, ar = rec

            def emit(f):
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "point",
                        "step",
                        "zone_id",
                        "x_m",
                        "z_m",
                        "disp_mm",
                        "shear_increment",
                        "state",
                        "disp_z_mm",
                        "stress_zz_MPa",
                        "disp_x_mm",
                    ]
                )
                for j, v in enumerate(ar):
                    writer.writerow(
                        [
                            f"M{self.s.probe + 1}",
                            self.s.case.data["steps"][j],
                            self.s.case.data["ids"][idx],
                            *self.s.points[self.s.probe],
                            *v,
                        ]
                    )

            write_atomic(path, emit, encoding="utf-8-sig")
        else:
            self.s.export(path)

    def snapshot(self, container):
        # Native VTK child windows are absent from QWidget.grab on Windows.
        image = container.grab().toImage()
        painter = G.QPainter(image)
        painter.drawImage(
            C.QRect(self.view.mapTo(container, C.QPoint(0, 0)), self.view.size()), self.view.image()
        )
        painter.end()
        return image

    def bridge(self, action):
        self.stop()
        if action == "import":
            filename = ""
        elif action == "export" and self.s.workspace:
            filename = self.s.source["files"][0]
            action = "workspace"
        elif action == "export":
            filename = str(self.s.case.path)
        else:
            directory = HOME / "V4工程验收" / "输入副本"
            directory.mkdir(parents=True, exist_ok=True)
            filename = str(directory / (C.QUuid.createUuid().toString(C.QUuid.WithoutBraces) + ".json"))
            self.s.export(Path(filename))
        try:
            bridge(action, filename)
            self.msg("已打开独立的 Tk 0.20 窗口。编辑不会覆盖本次结果，原版出图请在该窗口选择视图。")
        except OSError as exc:
            self.msg("无法打开 Tk 0.20    " + str(exc))

    def closeEvent(self, e):
        if self.solve.busy:
            e.ignore()
            self.solve.confirm_stop()
            return
        self.stop()
        if self.s:
            self.s.release()
        self.view.cursor_timer.stop()
        self.view.marker.EnabledOff()
        self.view.Finalize()
        super().closeEvent(e)


def bridge(action, filename):
    executable = Path(os.environ["LOCALAPPDATA"]) / "Flac3dWorkflow/0.20.0/Scripts/pythonw.exe"
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    subprocess.Popen(
        [str(executable), str(Path(__file__).with_name("classic.py")), action, filename],
        cwd=HOME,
        env=env,
    )


def catalog():
    path = HOME / "原型" / "catalog.json"
    items = json.loads(path.read_text(encoding="utf8")) if path.is_file() else []
    for f in sorted((HOME / "projects").glob("*.fwz")):
        if not any(item["files"] == [str(f)] for item in items):
            items.append(dict(name=f.stem, files=[str(f)]))
    return items + recent_runs()


if __name__ == "__main__":
    app = W.QApplication(sys.argv)
    items = catalog()
    if not items:
        p = W.QFileDialog.getOpenFileName(None, "选择已有工作区", str(HOME), "分析工作区 (*.fwz)")[0]
        if not p:
            sys.exit(0)
        items = [{"name": Path(p).stem, "files": [p]}]
    window = Workbench(items)
    window.resize(
        min(1510, app.primaryScreen().availableGeometry().width() - 36),
        min(910, app.primaryScreen().availableGeometry().height() - 70),
    )
    window.show()
    window.begin()
    sys.exit(app.exec())
