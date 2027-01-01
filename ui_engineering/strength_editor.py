"""Qt edit buffer and explicit review of a new, unsolved slope case."""

from PySide6 import QtCore as C, QtWidgets as W, QtGui as G
from controls import btn, case_id, text
from strength import duplicate, display, strengths

STYLE = """
QLineEdit#strengthValue {font: 13px "Consolas"; padding: 3px 5px; min-height: 18px;
  border:1px solid #c2d2dc; background:white; border-radius:4px; color:#173547;}
QLineEdit#strengthValue:focus {border-color:#008478;}
QLabel#strengthHint {font-size:12px; color:#426173;}
QLabel#strengthError {font-size:12px; color:#9c391e;}
QLabel#strengthNumber {font:13px "Consolas";color:#10334a;}
QPushButton#strengthPrimary {background:#006f68;color:white;padding:4px 8px; border-radius:4px;}
QPushButton#strengthPrimary:hover {background:#005c56;}
QPushButton#strengthPrimary:disabled {background:#e0e8ec;color:#526777;}
"""


class StrengthEditor(W.QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.target = None
        self.dialog = None
        self.setStyleSheet(STYLE)
        layout = W.QGridLayout(self)
        layout.setContentsMargins(10, 5, 9, 7)
        layout.setHorizontalSpacing(5)
        layout.setVerticalSpacing(5)
        layout.setColumnStretch(1, 1)
        self.reset = btn("还原", self.restore, tip="恢复所选岩层的原始强度")
        layout.addWidget(text("强度参数", "heading"), 0, 0, 1, 2)
        layout.addWidget(self.reset, 0, 2, 1, 2, C.Qt.AlignRight)
        self.edits = []
        for i, (title, unit) in enumerate([("黏聚力", "kPa"), ("内摩擦角", "°")], 1):
            box = W.QLineEdit()
            box.setAccessibleName(title + " " + unit)
            box.setObjectName("strengthValue")
            box.setAlignment(C.Qt.AlignRight)
            box.setMinimumWidth(0)
            box.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
            box.textChanged.connect(self.changed)
            layout.addWidget(text(title), i, 0)
            layout.addWidget(box, i, 1, 1, 2)
            layout.addWidget(text(unit, "muted"), i, 3)
            self.edits.append(box)
        self.hint = text("", "strengthHint")
        self.hint.setWordWrap(True)
        self.hint.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        layout.addWidget(self.hint, 3, 0, 1, 4)
        self.copy = btn("复制为新工况", self.review, name="strengthPrimary")
        layout.addWidget(self.copy, 4, 0, 1, 4)
        self.hide()

    def bind(self):
        a = self.host
        show = not a.s.case.road and a.stage == "建模" and a.context in ("material", "cell")
        if show and not a.s.case.raw.get("strata") and not {"cohesion", "friction"} <= a.s.case.raw.keys():
            a.msg("原工况未记录完整强度参数，无法复制")
            show = False
        if show and (not self.target or self.target[0] is not a.s.case or self.target[1] != a.stratum):
            self.target = (a.s.case, a.stratum)
            self.restore()
        self.setVisible(show)
        self.setEnabled(not a.solve.busy)

    def clear(self):
        self.target = None
        self.hide()

    def restore(self):
        record, index = self.target
        self.initial = [display(v) for v in strengths(record.raw, index)]
        for box, val in zip(self.edits, self.initial):
            with C.QSignalBlocker(box):
                box.setText(val)
            box.setToolTip("原值 " + val)
        self.changed()

    @property
    def dirty(self):
        return bool(
            self.target
            and self.target[0] is self.host.s.case
            and [e.text().strip() for e in self.edits] != self.initial
        )

    def note(self, message, error=False):
        self.hint.setObjectName("strengthError" if error else "strengthHint")
        self.hint.style().unpolish(self.hint)
        self.hint.style().polish(self.hint)
        self.hint.setText(message)
        self.hint.setToolTip(message)

    def changed(self):
        self.reset.setEnabled(self.dirty)
        self.copy.setEnabled(self.dirty)
        if self.dirty:
            self.note(f"原值  {self.initial[0]} kPa  /  {self.initial[1]}°")
        else:
            self.note("修改后复制，原结果保留")
        a = self.host
        if a.s and not a.solve.busy:
            a.update_summary()
            a.caption()
            a.msg(
                "强度参数已编辑   ·   复制为新工况后计算，当前仍显示原结果"
                if self.dirty
                else "选择岩层或单元   ·   右侧修改强度并复制为新工况"
            )

    def focus_layer(self):
        a = self.host
        if a.solve.busy:
            return
        if a.s.case.road:
            a.bridge("rock")
            return
        a.choose_material(a.stratum)
        if self.isVisible():
            self.edits[0].setFocus()
            self.edits[0].selectAll()

    def review(self):
        a = self.host
        if a.solve.busy or not self.dirty or self.dialog is not None:
            return
        source, index = self.target
        if self.isHidden() or a.right.isHidden() or a.stratum != index:
            a.choose_material(index)
        try:
            v = duplicate(source.kind, source.raw, index, *(b.text() for b in self.edits))
        except (ValueError, TypeError, KeyError) as exc:
            self.note(str(exc), True)
            a.msg("未复制工况   ·   " + str(exc))
            return
        d = self.dialog = W.QDialog(a)
        d.setWindowTitle("新工况  ·  强度折减")
        d.setObjectName("strengthReview")
        d.setStyleSheet(STYLE + "QDialog {background:#f4f6f8;}")
        d.setMinimumWidth(388)
        d.setAttribute(C.Qt.WA_DeleteOnClose)
        d.finished.connect(self.closed)
        grid = W.QGridLayout(d)
        grid.setContentsMargins(19, 16, 19, 16)
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(15)
        title = text(v.name + "   /   Mohr-Coulomb", "heading")
        grid.addWidget(title, 0, 0, 1, 3)
        for j, label in enumerate(("参数", "A  原工况", "B  新工况")):
            grid.addWidget(text(label, "muted"), 1, j, C.Qt.AlignRight if j else C.Qt.AlignLeft)
        for i, prop in enumerate(("黏聚力  (kPa)", "内摩擦角  (°)")):
            grid.addWidget(text(prop), i + 2, 0)
            for j, values in enumerate((v.before, v.after)):
                grid.addWidget(text(display(values[i]), "strengthNumber"), i + 2, j + 1, C.Qt.AlignRight)
        grid.addWidget(text("安全系数 Fs"), 4, 0)
        grid.addWidget(text(f"{source.value():.5f}", "strengthNumber"), 4, 1, C.Qt.AlignRight)
        grid.addWidget(text("待计算", "muted"), 4, 2, C.Qt.AlignRight)
        info = text(
            f"原工况取自当前选中的 {case_id(a.s, a.s.index)}。几何、网格和其他材料不变。\n"
            "计算完成后自动打开 A/B 云图，并保存对比工作区。",
            "strengthHint",
        )
        grid.addWidget(info, 5, 0, 1, 3)
        cancel = btn("返回修改", d.reject)
        self.calculate = btn("计算并对比", lambda: self.submit(source, v, info), name="strengthPrimary")
        self.calculate.setDefault(True)
        grid.addWidget(cancel, 6, 1)
        grid.addWidget(self.calculate, 6, 2)
        G.QShortcut(G.QKeySequence("F5"), d).activated.connect(self.calculate.click)
        d.open()

    def closed(self, *_):
        self.dialog = None

    def submit(self, source, variant, info):
        a = self.host
        if source is not a.s.case or a.solve.busy:
            self.dialog.reject()
            return
        if a.solve.start(source.kind, variant.raw, variant.description, a.s.points, "B", variant):
            self.dialog.accept()
        else:
            info.setText(a.foot.text())
            info.setWordWrap(True)
