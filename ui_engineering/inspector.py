"""Engineering properties, grouped by selected object. Units are separate data."""

from PySide6 import QtWidgets as W, QtGui as G, QtCore as C
from controls import case_id, combo, icon
from strength import display, layer_name, strengths
from typography import font, number, width, DATA
from results import FIELDS, SAFE_RAMPS
from flac3d_workflow.motion import STATE
from flac3d_workflow.viewport import RAMPS
from flac3d_workflow.cases import prepare
from flac3d_workflow.pair_report import results, PairReport


class PropertyDelegate(W.QStyledItemDelegate):
    """Display value and unit on a single baseline. Keep their source columns separate."""

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect
        painter.setClipRect(rect)
        hover = bool(option.state & W.QStyle.State_MouseOver)
        sel = bool(option.state & W.QStyle.State_Selected)
        is_row = index.parent().isValid()
        active = is_row and index.siblingAtColumn(0).data(C.Qt.UserRole)
        bg = "#d5eeea" if sel and is_row else "#e5ecef" if hover else "#e7f3f2" if active else "#f4f6f8"
        painter.fillRect(rect, G.QColor(bg))
        value = str(index.data() or "")
        left = C.Qt.AlignLeft | C.Qt.AlignVCenter
        if not is_row:
            if index.row():
                painter.setPen(G.QColor("#dfe6ea"))
                painter.drawLine(rect.topLeft() + C.QPoint(10, 0), rect.topRight() - C.QPoint(9, 0))
            expanded = self.parent().isExpanded(index)
            icon("down" if expanded else "chevr", "#4c6474").paint(
                painter, rect.right() - 21, rect.center().y() - 6, 13, 13
            )
            painter.setFont(index.data(C.Qt.FontRole))
            painter.setPen(G.QColor("#243b4c"))
            painter.drawText(rect.adjusted(11, 0, -24, 0), left, value)
        else:
            col = index.column()
            box = rect.adjusted(11 if not col else 0, 0, -1 if not col else -10, 0)
            if active and not col:
                painter.fillRect(rect.left(), rect.top() + 5, 2, rect.height() - 10, G.QColor("#09847b"))
            numeric = DATA.search(value)
            if col:
                unit = index.siblingAtColumn(2).data() or ""
                reserve = index.parent().data(C.Qt.UserRole + 1) or 0
                if unit:
                    painter.setFont(font(12))
                    painter.setPen(G.QColor("#435d6e"))
                    unitbox = C.QRect(box)
                    unitbox.setLeft(box.right() - reserve + 5)
                    painter.drawText(unitbox, left, unit)
                if unit or numeric:
                    box.setRight(box.right() - reserve)
            painter.setPen(G.QColor("#00685f" if active else "#172f40" if col else "#435a6b"))
            if numeric:
                parts = value.split(" → ", 1)
                if col and len(parts) == 2 and width(value) > box.width():
                    for i, v in enumerate([parts[0], "→ " + parts[1]]):
                        number(painter, C.QRectF(box.x(), box.y() + i * 18, box.width(), 18), v)
                else:
                    number(
                        painter, box, value, 13 if col else 12, C.Qt.AlignRight if col else C.Qt.AlignLeft
                    )
            else:
                painter.setFont(font(12))
                painter.drawText(
                    box,
                    (C.Qt.AlignRight if col else C.Qt.AlignLeft) | C.Qt.AlignVCenter,
                    painter.fontMetrics().elidedText(value, C.Qt.ElideRight, box.width()),
                )
        painter.restore()


class PropertyGrid(W.QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("inspector")
        self.setHeaderLabels(["名称", "数值", "单位"])
        self.setRootIsDecorated(False)
        self.setHeaderHidden(True)
        self.setColumnHidden(2, True)
        self.setMouseTracking(True)
        self.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.setIndentation(0)
        self.setItemDelegate(PropertyDelegate(self))
        self.header().setDefaultAlignment(C.Qt.AlignCenter)
        self.setIconSize(C.QSize(13, 13))
        self.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.setFocusPolicy(C.Qt.StrongFocus)
        self.header().setStretchLastSection(False)
        self.header().setSectionsMovable(False)
        for j in [0, 2]:
            self.header().setSectionResizeMode(j, W.QHeaderView.Fixed)
        self.header().setSectionResizeMode(1, W.QHeaderView.Stretch)
        self.header().setMinimumSectionSize(30)
        self.setExpandsOnDoubleClick(False)
        self.itemClicked.connect(self.toggle)
        self.setMinimumWidth(0)
        self.page = None
        self.closed = set()
        self.sections = {}
        self.values = {}
        self.itemExpanded.connect(lambda row: self.closed.discard((self.page, self.group_key(row.text(0)))))
        self.itemCollapsed.connect(lambda row: self.closed.add((self.page, self.group_key(row.text(0)))))
        self.itemDoubleClicked.connect(self.copy_cell)

    def copy_cell(self, row, col):
        if row.parent() is not None:
            W.QApplication.clipboard().setText(row.data(1, C.Qt.UserRole) or row.text(1))

    def toggle(self, row, col):
        if row.parent() is None and self.visualItemRect(row).isValid():
            row.setExpanded(not row.isExpanded())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        width = self.viewport().width()
        self.setColumnWidth(0, max(78, min(114, int(width * 0.419))))

    @staticmethod
    def group_key(name):
        return name.split("   ")[0]

    def group(self, name):
        group = W.QTreeWidgetItem(self, [name])
        self.sections[name] = group
        group.setFirstColumnSpanned(True)
        group.setFont(0, font(12, heading=True))
        group.setForeground(0, G.QColor("#354b61"))
        group.setToolTip(0, name)
        group.setSizeHint(0, C.QSize(0, 32))
        group.setExpanded((self.page, self.group_key(name)) not in self.closed)
        self.section = group

    def row(self, name, value, unit="", raw=None):
        val = str(value)
        row = W.QTreeWidgetItem(self.section, [name, val, unit])
        row.setTextAlignment(1, C.Qt.AlignRight | C.Qt.AlignVCenter)
        row.setTextAlignment(2, C.Qt.AlignCenter)
        row.setForeground(2, G.QColor("#536b7f"))
        row.setForeground(1, G.QColor("#142e45"))
        if unit:
            reserve = self.section.data(0, C.Qt.UserRole + 1) or 0
            self.section.setData(0, C.Qt.UserRole + 1, max(reserve, round(width(unit, 12, False)) + 7))
        row.setSizeHint(0, C.QSize(0, 37 if " → " in val else 27))
        exact = val if raw is None else str(raw)
        row.setData(1, C.Qt.UserRole, exact)
        row.setData(0, C.Qt.UserRole, name in self.highlights)
        tip = f"{name}   {exact} {unit}".strip() + "\n双击复制数值"
        for i in range(3):
            row.setToolTip(i, tip)
        self.values[self.section.text(0), name] = row
        return row

    def option(self, key, names, idx, fn):
        row = self.row(key, names[idx])
        row.setSizeHint(0, C.QSize(0, 29))
        widget = combo(names, fn)
        widget.setCurrentIndex(idx)
        widget.setObjectName("option")
        widget.setMinimumContentsLength(1)
        widget.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        widget.setMinimumWidth(0)
        widget.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        widget.setToolTip(names[idx])
        self.setItemWidget(row, 1, widget)

    def populate(self, a):
        s = a.s
        c = s.case
        data, raw, m = c.stats, c.raw, s.surface()
        kind = a.stage
        selected = s.selected if a.context != "point" else None
        point = kind == "结果" and a.context == "point" and s.probe >= 0
        mat = kind == "建模" and a.context == "material"
        cut = kind == "结果" and a.context == "cut" and s.cut
        focus = (
            "单元"
            if selected is not None
            else "测点"
            if point
            else "切面"
            if cut
            else "材料"
            if mat
            else "几何"
            if kind == "建模"
            else FIELDS[s.field][0]
            if kind == "结果"
            else kind
        )
        title = "属性   /   " + focus
        if selected is not None:
            title = f"单元   #{m['ids'][selected]}"
        if point:
            title = f"测点   M{s.probe + 1}"
        if mat and selected is None:
            title = "材料   /   " + (raw["strata"][a.stratum]["name"] if raw.get("strata") else "均质材料")
        role = "idTitle" if selected is not None or point else "heading"
        if a.prophead.objectName() != role:
            a.prophead.setObjectName(role)
            a.prophead.style().unpolish(a.prophead)
            a.prophead.style().polish(a.prophead)
        a.prophead.setText(title)
        a.prophead.setToolTip(title)
        self.highlights = {"安全系数 Fs", "顶底移近", FIELDS[s.field][0] if kind == "结果" else "名称"}
        key = (kind, focus)
        pos = self.verticalScrollBar().value() if self.page == key else 0
        self.page = key
        self.setUpdatesEnabled(False)
        with C.QSignalBlocker(self):
            self.clear()
            self.sections.clear()
            self.values.clear()
            add = self.row
            group = self.group

            def bounds():
                group("模型范围")
                lo, hi = c.bounds()
                for j, ax in enumerate("XYZ"):
                    add(ax + " 轴", f"{lo[j]:g} ~ {hi[j]:g}", "m")

            def mesh():
                group("网格统计")
                add("密度", raw.get("density_level", "未记录"))
                add("体单元", f"{data['zones']:,}", raw=data["zones"])
                add("节点", f"{len(c.motion['point_ids']):,}")
                add("中剖面", f"{len(c.data['xy']):,}")
                add("表面及切面", f"{len(m['ids']):,}")

            def summary():
                group("开挖平衡" if c.road else "强度折减")
                if c.road:
                    for k, f in (("顶板下沉", "roof"), ("底板隆起", "floor"), ("顶底移近", "closure")):
                        add(k, f"{data[f]:.3f}", "mm", data[f])
                else:
                    for k, f in (
                        ("安全系数 Fs", "factor_of_safety"),
                        ("稳定端", "stable"),
                        ("失稳端", "unstable"),
                    ):
                        add(k, f"{data[f]:.5f}", raw=data[f])
                    add("回放折减", data["factor"])
                    add(
                        "候选带触边",
                        next(v for (_, k, _), v in results(c).items() if k == "候选带触及边界"),
                    )

            if (
                kind == "结果"
                and s.strength_layer is not None
                and selected is None
                and not point
                and not cut
            ):
                first, second = s.cases
                idx = s.strength_layer
                group("强度对比   ·   A → B")
                add("A  原工况 Fs", f"{first.value():.5f}", raw=first.value())
                add("B  新工况 Fs", f"{second.value():.5f}", raw=second.value())
                delta = second.value() - first.value()
                add("Fs 变化", f"{delta:+.5f}", raw=delta)
                if first.value() > 0:
                    add("相对变化", f"{delta / first.value():+.2%}")
                add("岩层", layer_name(first.raw, idx))
                for j, (title0, unit) in enumerate((("黏聚力", "kPa"), ("内摩擦角", "°"))):
                    add(title0, " → ".join(display(strengths(case.raw, idx)[j]) for case in s.cases), unit)
            if selected is not None:
                i = selected
                if kind == "结果":
                    group("单元结果   ·   " + s.step)
                    vals = m["final"][i] if s.frame < 0 else m["values"][s.frame, i]
                    for k in dict.fromkeys([s.field, 0, 3, 4, 1, 2]):
                        val = m["stress"][s.frame, i] if k == 4 else vals[k]
                        add(FIELDS[k][0], STATE[int(val)] if k == 2 else f"{val:.6g}", FIELDS[k][1], val)
                group("位置与归属")
                add("工况", case_id(s, s.index))
                if "material" in m:
                    add("地层", raw["strata"][m["material"][i]]["name"])
                for axis, v in zip("XYZ", m["centers"][i]):
                    add("面心 " + axis, f"{v:.4f}", "m", v)
            if kind == "项目":
                group("工程信息")
                add("来源", "工作区" if s.workspace else "计算目录")
                add("模型", "地下巷道" if c.road else "边坡")
                add("当前工况", case_id(s, s.index))
                add("工况数", len(s.cases))
                add("归档帧", len(c.data["steps"]))
                bounds()
                mesh()
            elif kind == "建模":
                if mat or selected is not None:
                    layers = raw.get("strata") or [raw]
                    material = layers[a.stratum]
                    group("材料参数" if c.road else "当前材料 · 已归档")
                    add("名称", material.get("name", "均质") if raw.get("strata") else "均质材料")
                    add("本构", material.get("law", "Mohr-Coulomb"))
                    for field, title, u in (
                        ("density", "密度", "kg/m³"),
                        ("young", "弹性模量", "MPa"),
                        ("poisson", "泊松比", ""),
                        ("cohesion", "黏聚力", "kPa"),
                        ("friction", "内摩擦角", "°"),
                        ("dilation", "剪胀角", "°"),
                        ("tension", "抗拉强度", "MPa"),
                    ):
                        if field in material and (
                            field in ("density", "young", "poisson") or material.get("law") != "弹性"
                        ):
                            add(title, material[field], u)
                    add("显示", "隐藏" if a.stratum in a.view.hidden else "可见")
                group("断面几何" if c.road else "边坡剖面")
                if c.road:
                    add("形状", raw["shape"])
                    circular = raw["shape"] == "圆形"
                    add("直径" if circular else "净宽", raw["width"], "m")
                    if not circular:
                        add("净高", raw["height"], "m")
                else:
                    spec = prepare(c.kind, raw)
                    add("坡高", f"{spec.height:g}", "m")
                    add("类型", "自由折点" if c.kind == "profile" else "台阶边坡")
                bounds()
            elif kind == "网格":
                mesh()
                bounds()
                if data.get("strata_counts"):
                    group("分层单元数")
                    for name, n in data["strata_counts"].items():
                        add(name, f"{n:,}")
            elif kind == "求解":
                if a.solve.busy and a.solve.variant:
                    v = a.solve.variant
                    group("新工况   ·   计算中")
                    add("岩层", v.name)
                    add("黏聚力", display(v.after[0]), "kPa")
                    add("内摩擦角", display(v.after[1]), "°")
                    add("安全系数 Fs", "待计算")
                    group("原结果   ·   仅供对照")
                else:
                    group("工况   " + case_id(s, s.index))
                add("求解器", "FLAC3D 7")
                add("类型", "开挖" if c.road else "强度折减")
                if c.road:
                    add("顶部压力", raw["pressure"], "MPa")
                    add("侧压系数", raw["ratio"])
                for k, name in (
                    ("initial_ratio", "初始平衡比"),
                    ("final_ratio", "开挖平衡比"),
                    ("gravity_ratio", "重力平衡比"),
                ):
                    if k in data:
                        add(name, f"{data[k]:.5g}", raw=data[k])
                summary()
            elif kind == "报告":
                summary()
                if s.pair:
                    report = PairReport(s.pair, s.frame)
                    group("工况对照   A → B")
                    for r in report.changes[:10]:
                        _, name, u, x, y = r.cells()
                        add(name, x + " → " + y, u or "")
                mesh()
            else:
                if point and selected is None:
                    group(f"监测点   M{s.probe + 1}   ·   中剖面")
                    for axis, v in zip("XZ", s.points[s.probe]):
                        add("局部 " + axis, f"{v:.4f}", "m", v)
                    add("计算步", int(c.data["steps"][s.frame]))
                    group(a.variable.currentText().split(" · ")[0])
                    col = a.plot.column
                    unit = {0: "mm", 3: "mm", 4: "MPa", 5: "mm"}.get(col, "")
                    for j, rec in enumerate(s.traces()):
                        if rec is None:
                            add(case_id(s, j), "无对应单元")
                        else:
                            value = rec[1][s.frame, col]
                            add(
                                case_id(s, j) + "  #" + str(s.cases[j].data["ids"][rec[0]]),
                                f"{value:.6g}",
                                unit,
                                value,
                            )
                elif cut:
                    group("三维剖切")
                    add("局部 " + s.axis, f"{m['cut_at']:.4f}", "m", m["cut_at"])
                    add("保留侧", ("+" if s.high else "−") + s.axis)
                    add("切面数", len(m["ids"]) - m["cap_start"])
                elif selected is None:
                    summary()
                group("视图显示")
                ramps = [*SAFE_RAMPS, "工程谱", *RAMPS]
                if hasattr(s, "custom"):
                    ramps.append("自定义")
                if s.field != 2:
                    self.option("色阶", ramps, ramps.index(s.ramp), lambda i: a.set_color(ramps[i]))
                    add("分级数", s.divisions)
                factors = [0.0, -1.0, 1.0, 5.0, 10.0, 50.0, 100.0]
                if s.factor not in factors:
                    factors.append(s.factor)
                self.option(
                    "变形",
                    ["原形", "自动"] + [f"× {v:g}" for v in factors[2:]],
                    factors.index(s.factor),
                    lambda i: a.set_factor(factors[i]),
                )
                if s.magnification:
                    add("显示倍数", f"× {s.magnification:g}")
                if s.pair and s.strength_layer is None:
                    group("工况对比   ·   " + ("移近量" if c.road else "Fs"))
                    for j, case in enumerate(s.cases):
                        add(
                            case_id(s, j) + f"   {case.stats['zones']:,}",
                            f"{case.value():.3f}" if c.road else f"{case.value():.5f}",
                            "mm" if c.road else "",
                            case.value(),
                        )
                    delta = s.cases[1].value() - s.cases[0].value()
                    add(
                        "B − A",
                        f"{delta:+.3f}" if c.road else f"{delta:+.5f}",
                        "mm" if c.road else "",
                        delta,
                    )
                if selected is None:
                    mesh()
        self.setUpdatesEnabled(True)
        self.verticalScrollBar().setValue(pos)
