"""Original Qt controls; all plot samples come from 0.20 monitor arrays."""

from PySide6 import QtWidgets as W, QtCore as C, QtGui as G
from PySide6.QtSvg import QSvgRenderer
import numpy as np
from functools import lru_cache
from visual import STYLE as STYLE
from typography import font, number

SHAPES = {
    "project": "M2 6h7l2 2h11v12H2z M2 11h20",
    "model": "M2 9l10-5 10 5-10 5z M2 13l10 5 10-5 M2 17l10 5 10-5",
    "mesh": "M3 3h18v18H3z M9 3v18 M15 3v18 M3 9h18 M3 15h18",
    "stop": "M5 5h14v14H5z",
    "run": "M6 4l14 8-14 8z",
    "pause": "M7 5h3v14H7z M15 5h3v14h-3z",
    "field": "M3 19V4 M3 19h18 M6 14l4-6 5 4 6-7",
    "report": "M5 2h10l4 4v16H5z M9 10h6 M9 14h6 M9 18h4",
    "clip": "M4 3l12 4v14L4 17z M2 13l19-6 M2 17l19-6",
    "target": "M12 2v5 M12 17v5 M2 12h5 M17 12h5 M12 5a7 7 0 1 1-.1 0 M12 10a2 2 0 1 1-.1 0",
    "focus": "M3 8V3h5 M16 3h5v5 M3 16v5h5 M16 21h5v-5",
    "fit": "M3 9V3h6 M15 3h6v6 M3 15v6h6 M15 21h6v-6 M8 8h8v8H8z",
    "cube": "M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10",
    "down": "M5 9l7 7 7-7",
    "up": "M5 15l7-7 7 7",
    "save": "M12 2v13 M7 10l5 5 5-5 M3 15v5h18v-5",
    "edit": "M4 16l-1 5 5-1L21 7l-4-4z M14 6l4 4",
    "log": "M3 4h18v16H3z M7 9l3 3-3 3 M13 15h4",
    "left": "M3 4h18v16H3z M9 4v16",
    "right": "M3 4h18v16H3z M15 4v16",
    "swap": "M3 7h17l-4-4 M21 17H4l4 4",
    "probe": "M3 17l5-7 8 4 5-9 M7 10a1.4 1.4 0 1 1 .1 0 M16 14a1.4 1.4 0 1 1 .1 0",
    "add": "M12 4v16 M4 12h16",
    "road": "M4 20V11a8 8 0 0 1 16 0v9z M8 20v-9a4 4 0 0 1 8 0v9",
    "slope": "M2 18h4l4-5h4l4-6h4 M2 21h20",
    "close": "M5 5l14 14 M5 19L19 5",
    "camera": "M2 7h6l2-3h4l2 3h6v13H2z M12 10a3.5 3.5 0 1 1-.1 0",
}


SHAPES.update(
    {
        "brand": "M2 9l10-6 10 6-10 6z M2 13l10 6 10-6 M2 17l10 6 10-6",
        "folder": "M2 18V5h7l2 3h9v3 M2 19l3-8h17l-3 8z",
        "inspect": "M3 5h18M3 12h18M3 19h18 M9 2v6 M15 9v6 M8 16v6",
        "tree": "M3 3h6v5H3z M6 8v11h6 M6 12h6 M12 10h8v4h-8z M12 17h8v4h-8z",
        "xsec": "M3 20V4h18v16z M3 11h4l4-4 5 6 5-3",
        "panels": "M3 4h18v16H3z M3 14h18",
        "axis": "M4 20V4M4 20h16M4 20L17 7M13 7h4v4",
        "displace": "M3 20h18 M5 15l6-6 4 3 6-8 M15 4h6v6",
        "strain": "M2 19l5-14h15l-5 14z M5 12h14 M13 5l-5 14",
        "state": "M3 3h8v8H3z M14 3h7v8h-7z M3 14h8v7H3z M14 14h7v7h-7z",
        "vertical": "M7 8l5-5 5 5 M12 3v18 M7 16l5 5 5-5",
        "stress": "M12 2v6 M8 5l4 4 4-4 M12 22v-6 M8 19l4-4 4 4 M3 12h18",
        "chevl": "M14 6l-6 6 6 6",
        "chevr": "M10 6l6 6-6 6",
        "dots": "M5 12h1 M12 12h1 M19 12h1",
        "scale": "M4 4h16v16H4zM4 9h16M4 15h16",
        "layers": "M2 7l10-4 10 4-10 4z M2 12l10 4 10-4 M2 17l10 4 10-4",
        "grid": "M3 8h18 M3 16h18 M8 3v18 M16 3v18",
    }
)


SHAPES.update(
    {
        "eye": "M2 12Q12 -2 22 12Q12 26 2 12z M15 12a3 3 0 1 1 -6 0a3 3 0 1 1 6 0",
        "hidden": "M3 3l18 18M3 10l-1 2q5 7 12 6M8 6q8 -2 14 6l-3 4",
        "pointer": "M5 3l15 10-7 1 4 6-3 2-4-7-5 5z",
        "zoomIn": "M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0M15 15l6 6 M7 10h6M10 7v6",
        "zoomOut": "M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0M15 15l6 6 M7 10h6",
        "find": "M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0M15 15l6 6",
        "isolate": "M4 9V4h5 M15 4h5v5M4 15v5h5M15 20h5v-5M8 8h8v8H8z",
        "material": "M3 5h18v14H3z M3 12l7-7 M4 19L18 5 M12 19l9-9",
        "cases": "M4 4h6v6H4z M14 14h6v6h-6z M7 10v7h7M10 7h7v7",
        "active": "M21 12a9 9 0 1 1-18 0a9 9 0 1 1 18 0M8 12l3 3 5-6",
        "inactive": "M21 12a9 9 0 1 1-18 0a9 9 0 1 1 18 0",
    }
)


SHAPES.update(
    {
        "exitFocus": "M3 8h5V3 M16 3v5h5 M3 16h5v5 M16 21v-5h5",
        "fold": "M5 10l7-6 7 6M5 14l7 6 7-6",
        "eyePart": "M2 12Q12 -2 22 12Q12 26 2 12zM8 12h8",
        "viewMenu": "M3 7l7-4 7 4-7 4-7-4v9l7 4 7-4V7M10 11v9M18 20l2 2 3-4",
        "brand": "M2 8l10-5 10 5-10 5-10-5z M2 12l10 5 10-5 M2 16l10 5 10-5",
    }
)


@lru_cache(maxsize=160)
def icon(key, color="#43586d"):
    d = SHAPES[key]
    svg = QSvgRenderer(
        C.QByteArray(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{d}" stroke="{color}" stroke-width="1.75" stroke-linejoin="round" fill="none" stroke-linecap="round"/></svg>'.encode()
        )
    )
    pix = G.QPixmap(64, 64)
    pix.fill(C.Qt.transparent)
    p = G.QPainter(pix)
    svg.render(p)
    p.end()
    return G.QIcon(pix)


def btn(text, fn, glyph=None, tip="", name="action", check=False):
    b = W.QPushButton(text)
    b.setObjectName(name)
    if glyph:
        b.setIcon(icon(glyph, "#435d6d"))
    b.setCheckable(check)
    b.setCursor(C.Qt.PointingHandCursor)
    b.setIconSize(C.QSize(16, 16))
    b.setAccessibleName(tip or text)
    b.setToolTip(tip or text)
    b.clicked.connect(lambda checked=False: fn())
    return b


def line(v=False):
    l = W.QFrame()
    l.setFrameShape(W.QFrame.VLine if v else W.QFrame.HLine)
    l.setStyleSheet("border:0; background:#d5dfe8")
    if v:
        l.setFixedSize(1, 17)
    else:
        l.setFixedHeight(1)
    return l


def row(parent=None, margin=0, gap=4, vertical=False):
    x = (W.QVBoxLayout if vertical else W.QHBoxLayout)(parent)
    x.setContentsMargins(margin, margin, margin, margin)
    x.setSpacing(gap)
    return x


def text(t, style=""):
    x = W.QLabel(t)
    x.setTextFormat(C.Qt.PlainText)
    x.setObjectName(style)
    return x


class DropDown(W.QComboBox):
    def paintEvent(self, e):
        super().paintEvent(e)
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        p.setPen(G.QPen(G.QColor("#526978"), 1.5))
        x = self.width() - 12
        y = self.height() / 2
        p.drawPolyline(
            G.QPolygonF([C.QPointF(x - 4, y - 2), C.QPointF(x, y + 2), C.QPointF(x + 4, y - 2)])
        )


def combo(items, fn=None):
    x = DropDown()
    x.addItems(items)
    if fn:
        x.activated.connect(fn)
    return x


def case_id(session, index):
    """A standalone re-run of B still belongs to the original B case."""
    return "AB"[index] if session.pair else session.source.get("origin", "A")


class Plot(W.QWidget):
    seek = C.Signal(int)

    def __init__(self):
        super().__init__()
        self.s = None
        self.column = 0
        self.setMinimumHeight(77)
        self.setCursor(C.Qt.CrossCursor)
        self.setMouseTracking(True)
        self.hover = None

    def frame_at(self, p):
        if self.s and self.s.probe >= 0 and 75 <= p.x() <= self.width() - 199:
            return round(
                np.clip((p.x() - 78) / max(self.width() - 280, 1), 0, 1)
                * (len(self.s.case.data["steps"]) - 1)
            )

    def mousePressEvent(self, e):
        f = self.frame_at(e.position())
        if f is not None:
            self.seek.emit(f)

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mouseMoveEvent(self, e):
        self.hover = self.frame_at(e.position())
        self.update()
        if self.hover is not None and e.buttons() & C.Qt.LeftButton:
            self.seek.emit(self.hover)

    def paintEvent(self, e):
        s = self.s
        if s is None:
            return
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        p.fillRect(self.rect(), G.QColor("#fcfdfe"))
        p.setPen(G.QColor("#48637c"))
        samples = s.traces()
        data = [rec[1][:, self.column] for rec in samples if rec is not None]
        if not data:
            p.drawText(
                self.rect(),
                C.Qt.AlignCenter,
                "当前坐标没有对应单元" if samples else "单击实体单元，选择「设为测点」查看中剖面曲线",
            )
            return
        steps = s.case.data["steps"]
        last = len(steps) - 1
        x0, y0 = 78, 12
        w, h = max(50, self.width() - 280), self.height() - 34
        lo, hi = float(np.min(data)), float(np.max(data))
        if hi == lo:
            delta = max(abs(lo) * 0.01, 1e-6)
            lo -= delta
            hi += delta
        n = 4 if h > 92 else 2
        p.setFont(font(12, mono=True))
        for j in range(n + 1):
            y = round(y0 + h * j / n)
            p.setPen(G.QColor("#e6ebef"))
            p.drawLine(x0, y, x0 + w, y)
            p.setPen(G.QColor("#475e70"))
            number(
                p,
                C.QRectF(1, y - 9, x0 - 10, 18),
                f"{hi - (hi - lo) * j / n:.4g}",
            )
        for i in range(7):
            x = round(x0 + w * i / 6)
            p.setPen(G.QColor("#eff3f5"))
            p.drawLine(x, y0, x, y0 + h)
            p.setPen(G.QColor("#475e70"))
            number(
                p,
                C.QRectF(x - 27, y0 + h + 2, 54, 18),
                str(int(steps[round(i * last / 6)])),
                12,
                C.Qt.AlignHCenter,
            )
        xleg = x0 + w + 24
        p.setPen(G.QColor("#e6ebef"))
        p.drawLine(xleg - 10, 8, xleg - 10, self.height() - 7)
        active = s.frame if self.hover is None else self.hover
        p.setFont(font(12, mono=True))
        p.setPen(G.QColor("#475e75"))
        p.drawText(
            xleg,
            20,
            (f"回放末步   {int(steps[-1]):,}" if active < 0 else f"回放第 {int(steps[active]):,} 步"),
        )
        if active >= 0:
            x = round(x0 + w * active / last)
            p.setPen(G.QPen(G.QColor("#52677b"), 1, C.Qt.DotLine))
            p.drawLine(x, y0 - 4, x, y0 + h + 3)
        for i, rec in enumerate(samples):
            col = G.QColor(("#066fa0", "#ad521c")[i])
            pen = G.QPen(col, 2)
            if i:
                pen.setDashPattern([4, 2])
            p.setPen(pen)
            msg = "无对应单元"
            if rec is not None:
                values = rec[1][:, self.column]
                pts = [
                    C.QPointF(x0 + w * j / last, y0 + h * (hi - val) / (hi - lo))
                    for j, val in enumerate(values)
                ]
                p.drawPolyline(G.QPolygonF(pts))
                p.setPen(G.QPen(G.QColor("white"), 1))
                p.setBrush(col)
                if i:
                    p.drawRect(C.QRectF(pts[active].x() - 3.6, pts[active].y() - 3.6, 7.2, 7.2))
                else:
                    p.drawEllipse(pts[active], 4, 4)
                msg = f"{values[active]:.5g}"
            yy = 42 + 22 * i
            p.setPen(pen)
            p.drawLine(xleg, yy - 4, xleg + 21, yy - 4)
            p.setPen(col)
            p.drawText(xleg + 29, yy, case_id(s, i))
            if rec is None:
                p.drawText(xleg + 50, yy, msg)
            else:
                number(p, C.QRectF(xleg + 40, yy - 13, 75, 18), msg)
                number(p, C.QRectF(xleg + 119, yy - 13, 54, 18), f"#{s.cases[i].data['ids'][rec[0]]}")
