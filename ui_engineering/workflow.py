"""Phase-specific commands and synchronized scene objects. No solver dispatch here."""

from PySide6 import QtCore as C, QtWidgets as W, QtGui as G
from typography import font
from controls import case_id, btn, icon, combo, line
from results import FIELDS, label
from annotations import VIEWS


class ObjectTree(W.QTreeWidget):
    """Keyboard movement selects the same engineering objects as a mouse click."""

    def keyPressEvent(self, event):
        previous = self.currentItem()
        super().keyPressEvent(event)
        current = self.currentItem()
        if (
            current is not None
            and current is not previous
            and event.key()
            in (
                C.Qt.Key_Up,
                C.Qt.Key_Down,
                C.Qt.Key_Home,
                C.Qt.Key_End,
                C.Qt.Key_Left,
                C.Qt.Key_Right,
                C.Qt.Key_PageUp,
                C.Qt.Key_PageDown,
            )
        ):
            self.itemActivated.emit(current, 0)


class Workflow:
    def setup_tools(self, bar):
        self.commands = {}
        self.groups = {}
        self.tool_titles = {}
        self.toolbar = bar
        bar.setContentsMargins(8, 2, 8, 2)
        bar.setSpacing(2)

        def command(key, title, fn, glyph, stages, tip):
            b = btn(title, fn, glyph, tip)
            self.commands[key] = b
            self.groups[key] = stages.split()
            self.tool_titles[key] = title
            bar.addWidget(b)
            b.hide()
            return b

        self.openbtn = command("open", "打开", self.open_menu, "folder", "项目", "工作区或计算目录")
        command("import", "导入剖面", lambda: self.bridge("import"), "xsec", "项目", "通过 0.20 导入剖面")
        command("input", "保存输入", lambda: self.export("json"), "save", "项目", "另存输入 JSON")
        command(
            "geometry",
            "编辑几何",
            lambda: self.bridge("geometry"),
            "edit",
            "建模",
            "在 0.20 打开输入副本",
        )
        command(
            "material",
            "材料赋参",
            lambda: self.strength.focus_layer(),
            "layers",
            "建模",
            "在 0.20 编辑材料副本",
        )
        command("isolate", "仅显此层", self.isolate, "isolate", "建模", "隔离当前材料表面")
        command(
            "density", "网格设置", lambda: self.bridge("solve"), "mesh", "网格", "在 0.20 设置网格与求解"
        )
        command("solve", "开始计算", self.solve.activate, "run", "求解", "用 FLAC3D 计算当前工况   F5")
        self.field_box = combo([label(i) for i in range(5)], self.set_field)
        self.field_box.setFixedWidth(136)
        self.field_box.setToolTip("当前结果场")
        bar.addWidget(self.field_box)
        self.probebtn = command(
            "probe", "设为测点", self.probe, "target", "结果", "按原始面心 X、Z 投影到中剖面"
        )
        self.shotbtn = command(
            "png", "出图", lambda: self.export("png"), "camera", "结果 报告", "导出视窗 PNG"
        )
        command("html", "对比报告", lambda: self.export("html"), "report", "报告", "导出两工况对比 HTML")
        command(
            "restore",
            "全部显示",
            self.show_layers,
            "eye",
            "项目 建模 网格 求解 结果 报告",
            "恢复隐藏的地层",
        )
        self.extra = command("extra", "更多", self.show_extras, "dots", "报告 求解", "当前阶段的其他操作")
        self.extra_menu = W.QMenu(self)
        self.extra_actions = {}
        for key, title, glyph, fn in [
            ("jsonRun", "从工程输入计算…", "run", self.solve.file),
            ("console", "选择 FLAC3D 控制台…", "folder", self.solve.configure),
            ("settings", "求解设置  ·  0.20", "inspect", lambda: self.bridge("solve")),
            ("study", "高级研究  ·  0.20", "field", lambda: self.bridge("study")),
            ("zip", "保存复算包 ZIP", "project", lambda: self.export("zip")),
            ("classic", "原版出图  ·  0.20", "xsec", lambda: self.bridge("export")),
            ("csv", "导出测点 CSV", "save", lambda: self.export("csv")),
        ]:
            self.extra_actions[key] = self.extra_menu.addAction(icon(glyph), title, fn)
        bar.addWidget(line(True))
        self.common = []

        def view(title, fn, glyph, tip, check=False):
            b = btn(title, fn, glyph, tip, check=check)
            self.common.append((b, title))
            bar.addWidget(b)
            return b

        self.selectbtn = view("选择", self.selection_mode, "pointer", "单击查询单元   ·   拖动旋转", True)
        self.selectbtn.setChecked(True)
        self.meshbtn = view("边线", self.toggle_mesh, "mesh", "显示网格边线", True)
        self.cutbtn = view("剖切", self.toggle_cut, "clip", "切换三维剖切   F7", True)
        self.clip_slot = bar.count()
        bar.addStretch()
        self.more = view("视角", self.view_menu, "viewMenu", "标准视角与缩放")
        self.fitbtn = view("全图", self.fit_scene, "fit", "全图   Home")
        self.view_options = W.QMenu(self)
        for name in VIEWS:
            action = self.view_options.addAction(
                icon("cube" if name == "轴测" else "axis"),
                name,
                lambda checked=False, n=name: self.orient(n),
            )
            action.setCheckable(True)
        self.view_options.addSeparator()
        self.zoomin = self.view_options.addAction(
            icon("zoomIn"), "放大    +", lambda: self.zoom_scene(1.25)
        )
        self.zoomout = self.view_options.addAction(
            icon("zoomOut"), "缩小    −", lambda: self.zoom_scene(0.8)
        )

    def show_extras(self):
        self.extra_menu.popup(self.extra.mapToGlobal(C.QPoint(0, self.extra.height() + 4)))

    def fit_scene(self):
        self.view.fit()
        self.msg("已适配完整模型   ·   滚轮缩放，中键平移")

    def zoom_scene(self, k):
        self.view.zoom(k)
        self.msg(("放大" if k > 1 else "缩小") + "视图   ·   按 Home 恢复全图")

    def update_tools(self):
        if not self.s:
            return
        s = self.s
        small = self.width() < 1080
        tight = small and s.cut
        self.field_box.setVisible(self.stage == "结果")
        self.meshbtn.setVisible(self.stage != "网格")
        for b, title in self.common:
            b.setText("" if tight and b in (self.meshbtn, self.selectbtn, self.fitbtn) else title)
        for key, b in self.commands.items():
            visible = self.stage in self.groups[key]
            if key == "html":
                visible &= bool(s.pair)
            if key == "probe":
                visible &= s.selected is not None and self.context != "point"
            if key == "restore":
                visible &= bool(self.view.hidden)
            if key == "isolate":
                visible &= (
                    self.context in ("cell", "material")
                    and len(self.materials()) > 1
                    and not self.view.hidden
                )
            b.setVisible(visible)
            b.setText(
                ""
                if (small and key in ("extra", "png", "restore"))
                or (tight and key in ("geometry", "material", "import", "input", "probe"))
                else self.tool_titles[key]
            )
        for key, action in self.extra_actions.items():
            action.setVisible(
                (self.stage == "求解" and key in ("study", "jsonRun", "console", "settings"))
                or (
                    self.stage == "报告"
                    and (
                        key == "classic"
                        or (key == "zip" and bool(s.pair))
                        or (key == "csv" and s.probe >= 0 and not self.csvbtn.isVisible())
                    )
                )
            )
        self.extra.setToolTip("从输入计算、控制台与高级研究" if self.stage == "求解" else "更多导出选项")
        material = self.commands["material"]
        material.setToolTip("在 0.20 编辑材料副本" if s.case.road else "选中岩层，编辑黏聚力与内摩擦角")
        material.setAccessibleName(material.toolTip())
        if not s.case.road and material.text():
            material.setText("编辑强度")
        self.solve.sync()
        self.coords.setVisible(self.width() > 800)
        self.mode.setText(
            ("选择" if self.view.query else "浏览")
            + (f"   ·   隐藏 {len(self.view.hidden)} 层" if self.view.hidden else "")
        )
        self.focusbtn.setText(
            ("退出专注" if self.restore_layout else "专注") if self.width() >= 980 else ""
        )
        self.focusbtn.setIcon(icon("exitFocus" if self.restore_layout else "focus", "#006760"))
        for b, side, glyph in [(self.leftbtn, self.left, "left"), (self.rightbtn, self.right, "right")]:
            b.setIcon(icon(glyph, "#325365" if not side.isHidden() else "#81919b"))

    def selection_mode(self):
        self.view.query = self.selectbtn.isChecked()
        self.update_tools()
        self.msg(
            "单击面查询单元   ·   左键拖动旋转"
            if self.view.query
            else "浏览模式   ·   再按「选择」启用单元查询"
        )

    def hover(self, index):
        if self.s is None:
            return
        i = self.s.selected if index < 0 else index
        if i is None or i < 0 or i >= len(self.s.surface()["ids"]):
            self.coords.setText("局部坐标系    X  /  Y  /  Z     m")
        else:
            m = self.s.surface()
            x, y, z = m["centers"][i]
            self.coords.setText(f"#{m['ids'][i]}    面心    X  {x:.4f}    Y  {y:.4f}    Z  {z:.4f}   m")

    def materials(self):
        return self.s.case.raw.get("strata") or [dict(name="均质材料", color="#419aa8")]

    def setup_browser(self, layout):
        self.pre_filter = {}
        self.search = W.QLineEdit()
        self.search.setObjectName("filter")
        self.search.setPlaceholderText("筛选对象")
        palette = self.search.palette()
        palette.setColor(G.QPalette.PlaceholderText, G.QColor("#526776"))
        self.search.setPalette(palette)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("find", "#6a7e92"), W.QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.filter_nodes)
        layout.addWidget(self.search)
        self.tree = t = ObjectTree()
        t.setObjectName("objects")
        t.setHeaderHidden(True)
        t.setColumnCount(2)
        t.header().setStretchLastSection(False)
        t.header().setMinimumSectionSize(18)
        t.header().setSectionResizeMode(0, W.QHeaderView.Stretch)
        t.header().setSectionResizeMode(1, W.QHeaderView.Fixed)
        t.setColumnWidth(1, 27)
        t.setIndentation(12)
        t.setMouseTracking(True)
        t.setContentsMargins(3, 0, 3, 0)
        t.fusion = W.QStyleFactory.create("Fusion")
        t.setStyle(t.fusion)
        t.setIconSize(C.QSize(15, 15))
        t.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        t.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        t.setExpandsOnDoubleClick(False)
        t.itemClicked.connect(self.tree_action)
        t.itemActivated.connect(self.tree_action)
        layout.addWidget(t, 1)
        self.nodes = {}
        self.tree_key = None
        self.eyes = {}

    def filter_nodes(self, pattern):
        pattern = pattern.strip().casefold()
        if pattern and not self.pre_filter:
            self.pre_filter = {
                key: node.isExpanded() for key, node in self.nodes.items() if node.childCount()
            }
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            match = pattern in parent.text(0).casefold()
            count = 0
            for j in range(parent.childCount()):
                child = parent.child(j)
                good = match or pattern in child.text(0).casefold()
                child.setHidden(not good)
                count += good
            parent.setHidden(not (match or count))
            if pattern and count:
                parent.setExpanded(True)
        if not pattern and self.pre_filter:
            for key, expanded in self.pre_filter.items():
                if key in self.nodes:
                    self.nodes[key].setExpanded(expanded)
            self.pre_filter.clear()

    def build_tree(self):
        s = self.s
        c = s.case
        t = self.tree
        key = (id(s), s.index, len(s.points))
        if key != self.tree_key:
            expanded = (
                {key0: v.isExpanded() for key0, v in self.nodes.items() if v.childCount()}
                if self.tree_key and self.tree_key[0] == key[0]
                else {}
            )
            self.tree_key = key
            t.clear()
            self.nodes = {}
            self.eyes = {}

            def node(parent, name, glyph, typ, i=-1, tint="#526d82", default=True):
                o = W.QTreeWidgetItem(parent, [name])
                o.setIcon(0, icon(glyph, tint))
                o.setData(0, C.Qt.UserRole, (typ, i))
                o.setToolTip(0, name)
                o.setSizeHint(0, C.QSize(0, 28 if parent == t else 26))
                if typ in ("point", "case", "zones"):
                    o.setFont(0, font(12, mono=True))
                if parent == t:
                    o.setFont(0, font(12))
                    o.setExpanded(expanded.get((typ, i), default))
                self.nodes[typ, i] = o
                if typ in ("body", "material"):
                    eye = btn("", lambda k=i: self.toggle_layer(k), "eye", "切换显示", "eye")
                    t.setItemWidget(o, 1, eye)
                    self.eyes[i] = eye
                else:
                    o.setFirstColumnSpanned(True)
                return o

            node(t, "地下巷道工程" if c.road else "边坡工程", "project", "project")
            geo = node(t, "几何", "cube", "geometry")
            description = c.raw["shape"] + "巷道" if c.road else "边坡剖面"
            node(geo, description, "road" if c.road else "slope", "body")
            layers = self.materials()
            mats = node(
                t,
                "材料",
                "layers",
                "materials",
                default=self.stage == "建模" or self.height() >= 800,
            )
            for i, layer in enumerate(layers):
                node(mats, layer["name"], "material", "material", i, layer.get("color", "#4f8692"))
            mesh = node(t, "网格", "mesh", "mesh", default=self.height() >= 680)
            node(mesh, f"体单元   {c.stats['zones']:,}", "grid", "zones")
            cases = node(t, "工况", "cases", "cases")
            for i, case in enumerate(s.cases):
                label0 = s.pair.labels[i] if s.pair else ("开挖" if case.road else "强度折减")
                node(
                    cases,
                    case_id(s, i) + "    " + label0,
                    "active" if i == s.index else "inactive",
                    "case",
                    i,
                    "#008984" if i == s.index else "#7790a4",
                )
            fields = node(t, "结果", "field", "results", default=self.stage == "结果")
            self.fields = [
                node(
                    fields,
                    title,
                    ("displace", "strain", "state", "vertical", "stress")[i],
                    "field",
                    i,
                    "#39798b",
                )
                for i, (title, _) in enumerate(FIELDS)
            ]
            probes = node(t, "监测点", "target", "probes", default=self.height() >= 720)
            self.probe_nodes = [
                node(probes, f"M{i + 1}  {x:.2f}, {z:.2f}", "probe", "point", i)
                for i, (x, z) in enumerate(s.points)
            ]
            node(t, "分析报告", "report", "report")
            self.filter_nodes(self.search.text())
        self.sync_tree()

    def sync_tree(self):
        s = self.s
        if not self.nodes:
            return
        current = {
            "项目": ("project", -1),
            "建模": ("material", self.stratum) if self.context in ("material", "cell") else ("body", -1),
            "网格": ("zones", -1),
            "求解": ("case", s.index),
            "结果": ("point", s.probe) if self.context == "point" and s.probe >= 0 else ("field", s.field),
            "报告": ("report", -1),
        }[self.stage]
        obj = self.nodes[current]
        if self.tree.currentItem() != obj:
            if obj.isHidden() and self.search.text():
                self.search.clear()
            self.tree.setCurrentItem(obj)
            if obj.parent():
                obj.parent().setExpanded(True)
        self.sync_eyes()
        self.update_tools()

    def sync_eyes(self):
        for k, b in self.eyes.items():
            hidden = k in self.view.hidden if k >= 0 else len(self.view.hidden) == len(self.materials())
            what = self.nodes[("body" if k < 0 else "material"), k].text(0)
            b.setToolTip(("显示 " if hidden else "隐藏 ") + what)
            b.setAccessibleName(b.toolTip())
            b.setIcon(
                icon(
                    "hidden" if hidden else "eyePart" if k < 0 and self.view.hidden else "eye",
                    "#687d88" if hidden else "#536e79",
                )
            )
            self.nodes[("body" if k < 0 else "material"), k].setForeground(
                0, G.QColor("#617483" if hidden else "#2b3b49")
            )

    def tree_action(self, obj, col):
        if col != 0:
            return
        typ, i = obj.data(0, C.Qt.UserRole)
        if typ == "project":
            self.goto("项目")
        elif typ in ("geometry", "body"):
            self.s.selected = None
            if len(self.view.hidden) == len(self.materials()):
                self.view.hidden = set()
            self.goto("建模")
        elif typ in ("materials", "material"):
            self.choose_material(self.stratum if i < 0 else i)
        elif typ in ("mesh", "zones"):
            self.s.selected = None
            self.goto("网格")
        elif typ in ("cases", "case"):
            if self.solve.busy:
                self.sync_tree()
                self.solve.status()
                return
            self.s.selected = None
            if i >= 0 and i != self.s.index:
                self.switch_case(i)
            self.goto("求解")
            self.msg(
                f"工况 {case_id(self.s, self.s.index)}   ·   {self.s.case.stats['zones']:,} 单元    ·    {self.s.step}   ·   已完成计算记录"
            )
        elif typ in ("results", "field"):
            self.s.selected = None
            self.set_field(self.s.field if i < 0 else i)
        elif typ == "point":
            self.select_point(i)
            self.bottom_tab("曲线", True)
            self.locate()
            self.context = "point"
            self.sync_tree()
            self.props()
        elif typ == "probes":
            self.goto("结果")
            self.bottom_tab("曲线", True)
        elif typ == "report":
            self.s.selected = None
            self.goto("报告")

    def toggle_layer(self, k):
        hidden = set(self.view.hidden)
        if k < 0:
            all_ids = set(range(len(self.materials())))
            hidden = set() if hidden == all_ids else all_ids
        else:
            hidden.symmetric_difference_update({k})
        self.set_hidden(hidden)

    def isolate(self):
        self.set_hidden(set(range(len(self.materials()))) - {self.stratum})

    def show_layers(self):
        self.set_hidden(set())

    def set_hidden(self, hidden):
        self.view.hidden = hidden
        self.s.selected = None
        if self.context == "cell":
            self.context = "material" if self.stage == "建模" else "field"
        self.sync_tree()
        self.render()
        self.props()
        self.hover(-1)
        self.msg(
            f"已隐藏 {len(hidden)} 个材料分区   ·   仅过滤现有表面与切面，计算结果保持不变"
            if hidden
            else "已恢复全部材料分区"
        )

    def props(self):
        self.strength.bind()
        self.scroll.populate(self)
        self.update_tools()
