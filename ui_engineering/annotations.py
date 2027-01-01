"""Screen-size annotations in the VTK window. They never participate in picking."""

import math
import numpy as np
from PySide6 import QtCore as C, QtGui as G
from vtkmodules.vtkRenderingCore import vtkActor2D, vtkImageMapper
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.util.numpy_support import numpy_to_vtk
from flac3d_workflow.motion import STATE
from results import FIELDS
from typography import font, number
from flac3d_workflow.viewport import rotate

VIEWS = {
    "轴测": (26, 19),
    "正视": (0, 0),
    "背视": (180, 0),
    "左视": (-90, 0),
    "右视": (90, 0),
    "俯视": (0, 90),
    "仰视": (0, -90),
}
DIRECTIONS = {tuple(np.round(-np.asarray(rotate(angle)[2]), 5)): name for name, angle in VIEWS.items()}


def paint(w, h, ratio):
    image = G.QImage(max(1, round(w * ratio)), max(1, round(h * ratio)), G.QImage.Format_RGBA8888)
    image.fill(C.Qt.transparent)
    p = G.QPainter(image)
    p.scale(ratio, ratio)
    p.setRenderHint(G.QPainter.Antialiasing)
    return image, p


class Note:
    def __init__(self, ren):
        self.mapper = vtkImageMapper()
        self.mapper.SetColorWindow(255)
        self.mapper.SetColorLevel(127.5)
        self.actor = vtkActor2D()
        self.actor.SetMapper(self.mapper)
        self.actor.PickableOff()
        self.key = None
        self.actor.VisibilityOff()
        ren.AddViewProp(self.actor)

    def draw(self, image, key):
        self.key = key
        w, h = image.width(), image.height()
        rgba = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(h, w, 4)
        data = vtkImageData()
        data.SetDimensions(w, h, 1)
        data.GetPointData().SetScalars(
            numpy_to_vtk(np.ascontiguousarray(rgba[::-1].reshape(-1, 4)), deep=True)
        )
        self.mapper.SetInputData(data)

    def move(self, x, y):
        self.actor.SetPosition(round(x), round(y))
        self.actor.VisibilityOn()

    def hide(self):
        self.actor.VisibilityOff()


class Overlay:
    def __init__(self, view):
        self.view = view
        self.legend = Note(view.rails)
        self.bar = Note(view.rails)
        self.badge = Note(view.ren)
        self.materials = Note(view.rails)
        self.orientation = Note(view.rails)
        self.count = Note(view.rails)
        self.length = 0
        self.span = 0
        self.handle = view.rails.AddObserver("StartEvent", self.layout)

    def current_view(self):
        return DIRECTIONS.get(tuple(np.round(self.view.cam.GetDirectionOfProjection(), 5)), "自由视角")

    def layout(self, *_):
        view = self.view
        if view.s is None or not hasattr(view, "mesh"):
            return
        w, h = view.rw.GetSize()
        d = view.devicePixelRatioF()
        if min(w, h) < 20:
            return
        s = view.s
        axis = view.marker.GetRepresentation().GetRenderer()
        above = axis.GetOrigin()[1] + axis.GetSize()[1]
        width = view.ren.GetSize()[0]
        if min(width, h) < 50 or h - above < 90 * d:
            return
        if view.preview:
            layers = s.case.raw.get("strata") or [{"name": "均质材料", "color": "#5e9fac"}]
            ht = min(35 + 24 * len(layers), int((h - above) / d) - 16)
            key = (
                d,
                ht,
                tuple((layer["name"], layer["color"]) for layer in layers),
                frozenset(view.hidden),
                view.material_focus,
            )
            if self.materials.key != key:
                img, p = paint(110, ht, d)
                p.setPen(G.QColor("#c1d1de"))
                p.setFont(font(12))
                p.drawText(6, 18, "材料分区")
                p.setPen(G.QColor("#465668"))
                p.drawLine(6, 26, 103, 26)
                for j, layer in enumerate(layers):
                    y = 43 + 24 * j
                    if y + 5 > ht:
                        break
                    active = j == view.material_focus
                    shown = j not in view.hidden
                    color = layer["color"] if view.material_focus is None or active else "#667380"
                    if shown:
                        p.fillRect(6, y - 9, 10, 10, G.QColor(color))
                    else:
                        p.setPen(G.QColor("#8e9ba5"))
                        p.drawLine(6, y, 16, y - 9)
                    p.setFont(font(12))
                    p.setPen(G.QColor("#f7fcff" if active else "#cfdae4" if shown else "#8796a3"))
                    p.drawText(23, y, p.fontMetrics().elidedText(layer["name"], C.Qt.ElideRight, 85))
                p.end()
                self.materials.draw(img, key)
            self.materials.move(w - 114 * d, h - (ht + 10) * d)
        else:
            self.materials.hide()
        direction = self.current_view()
        length = len(view.face_map) if view.face_map is not None else len(s.surface()["ids"])
        for note, x, align, val in [
            (self.orientation, 10 * d, C.Qt.AlignLeft, direction + "   /   正交投影"),
            (
                self.count,
                width - 150 * d,
                C.Qt.AlignRight,
                f"显示面   {length:,}" if length else "模型已隐藏",
            ),
        ]:
            if width < 375 * d:
                note.hide()
                continue
            if note.key != (d, val):
                img, p = paint(140, 25, d)
                p.setFont(font(12, mono=note is self.count))
                p.setPen(G.QColor("#bfced9"))
                p.drawText(C.QRectF(0, 0, 140, 25), align | C.Qt.AlignVCenter, val)
                p.end()
                note.draw(img, (d, val))
            note.move(x, 2 * d)
        if view.preview or h / d < 144:
            self.legend.hide()
        else:
            colors, (lo, hi) = s.scale()
            axis = view.marker.GetRepresentation().GetRenderer()
            above = axis.GetOrigin()[1] + axis.GetSize()[1]
            height = min(346, math.floor((h - above) / d) - 20)
            width = 102
            key = (s.field, tuple(colors), lo, hi, d, height)
            if key != self.legend.key:
                img, p = paint(width, height, d)
                p.setPen(G.QColor("#f2f8fc"))
                p.setFont(font(12))
                name, u = FIELDS[s.field]
                p.drawText(10, 19, name)
                if u:
                    p.setPen(G.QColor("#b2cbde"))
                    p.setFont(font(12))
                    p.drawText(10, 34, u)
                y = 45 if u else 31
                bar_h = height - 15 - y
                p.setFont(font(12))
                p.setPen(G.QColor("#edf6ff"))
                if s.field == 2:
                    for i, (flag, c) in enumerate(zip(STATE, colors)):
                        at = round(y + (i + 0.5) * bar_h / 5)
                        p.fillRect(11, at - 5, 11, 11, G.QColor(c))
                        p.drawText(31, at + 4, f"{i}  {flag}")
                else:
                    p.save()
                    p.setRenderHint(G.QPainter.Antialiasing, False)
                    for i, c in enumerate(reversed(colors)):
                        start = y + round(bar_h * i / len(colors))
                        p.fillRect(
                            11, start, 12, y + round(bar_h * (i + 1) / len(colors)) - start, G.QColor(c)
                        )
                    p.setPen(G.QColor("#8799ad"))
                    p.setBrush(C.Qt.NoBrush)
                    p.drawRect(10, y - 1, 13, bar_h + 1)
                    p.restore()
                    n = max(2, min(8, int(bar_h / 29)))
                    for i in range(n + 1):
                        at = round(y + i * bar_h / n)
                        p.setPen(G.QColor("#c9d6e5"))
                        p.drawLine(24, at, 29, at)
                        v = hi - (hi - lo) * i / n
                        p.setPen(G.QColor("#f1f7fc"))
                        val = f"{v if abs(v) > 1e-13 else 0:.4g}"
                        number(p, C.QRectF(32, at - 9, 69, 18), val)
                p.end()
                self.legend.draw(img, key)
            self.legend.move(w - (width + 11) * d, max((h - height * d) / 2, above + 9 * d))
        px_per_m = view.ren.GetSize()[1] / (2 * view.cam.GetParallelScale())
        max_len = min(111 * d, w * 0.22)
        raw = max_len / px_per_m
        if raw <= 0 or not math.isfinite(raw):
            return
        decade = 10 ** math.floor(math.log10(raw))
        m = next(a * decade for a in (5, 2, 1) if a * decade <= raw * 1.0000001)
        span = px_per_m * m / d
        self.span = span * d
        self.length = m
        key = (d, round(span * d, 1), m)
        if self.bar.key != key:
            img, p = paint(span + 16, 29, d)
            p.setFont(font(12, mono=True))
            p.setPen(G.QColor("#dae8f3"))
            p.drawText(C.QRectF(0, 1, span + 16, 14), C.Qt.AlignCenter, f"{m:g} m")
            for i in range(4):
                p.fillRect(
                    C.QRectF(8 + span * i / 4, 18, span / 4, 4),
                    G.QColor("#deedf9" if i % 2 == 0 else "#536881"),
                )
            p.setPen(G.QPen(G.QColor("#cfdae8"), 0.9))
            p.drawRect(C.QRectF(8, 18, span, 4))
            p.end()
            self.bar.draw(img, key)
        if h / d >= 180:
            self.bar.move((view.ren.GetSize()[0] - (span + 16) * d) / 2, 0)
        else:
            self.bar.hide()
        i = s.selected
        if i is None or not view.highlight.GetVisibility():
            self.badge.hide()
            return
        pos = view.mesh.get_cell(i).center
        view.ren.SetWorldPoint(*pos, 1)
        view.ren.WorldToDisplay()
        x, y, _ = view.ren.GetDisplayPoint()
        if not (0 <= x < view.ren.GetSize()[0] and view.ren.GetOrigin()[1] <= y < h):
            self.badge.hide()
            return
        # A surface label must never appear through the back of a rotated model.
        if (
            not view.visibility_picker.Pick(x, y, 0, view.ren)
            or view.original(view.visibility_picker.GetCellId()) != i
        ):
            self.badge.hide()
            return
        limit = view.ren.GetSize()[0] - 2 * d
        if x >= limit:
            self.badge.hide()
            return
        left = x + 101 * d > limit
        below = y + 42 * d > h
        key = (d, int(s.surface()["ids"][i]), left, below)
        cx = 98 if left else 6
        cy = 6 if below else 38
        ax = 5 if left else 22
        ay = 18 if below else 3
        if key != self.badge.key:
            img, p = paint(104, 44, d)
            p.setPen(G.QPen(G.QColor("#152733"), 1.3))
            p.setBrush(G.QColor("#ffdb68"))
            p.drawEllipse(C.QPointF(cx, cy), 4, 4)
            p.setPen(G.QPen(G.QColor("#ffdb68"), 1.4))
            p.drawLine(
                cx + (-2 if left else 2), cy + (3 if below else -3), ax + (76 if left else 1), ay + 12
            )
            p.setPen(C.Qt.NoPen)
            p.drawRoundedRect(C.QRectF(ax, ay, 77, 23), 3, 3)
            p.setFont(font(12))
            p.setPen(G.QColor("#12263a"))
            number(p, C.QRectF(ax + 2, ay, 73, 23), f"#{key[1]}", 13, C.Qt.AlignHCenter)
            p.end()
            self.badge.draw(img, key)
        self.badge.move(x - cx * d, y - (44 - cy) * d - view.ren.GetOrigin()[1])
