"""Native orthographic VTK view. Each original field face owns exactly one VTK cell."""

import numpy as np
from PySide6 import QtWidgets as W, QtCore as C, QtGui as G
import pyvista as pv
import vtkmodules.vtkRenderingOpenGL2  # noqa: F401 - register the native rendering backend
from annotations import Overlay
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkInteractionWidgets import vtkCameraOrientationWidget
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkRenderer,
    vtkPolyDataMapper,
    vtkCellPicker,
    vtkWindowToImageFilter,
)
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from flac3d_workflow.viewport import rotate, rgb


def cells(pts, counts):
    n, k, _ = pts.shape
    flat = np.ascontiguousarray(pts.reshape(-1, 3))
    links = np.arange(n * k, dtype=np.int64).reshape((n, k))
    if counts is None:
        conn = np.column_stack((np.full(n, k), links)).ravel()
    else:
        conn = np.column_stack((counts, links))[np.arange(k + 1) <= counts[:, None]]
    return pv.PolyData(flat, conn, deep=True)


class Scene(QVTKRenderWindowInteractor):
    picked = C.Signal(int)
    hovered = C.Signal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self.setMinimumSize(130, 185)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.ren = r = vtkRenderer()
        self.rw = self.GetRenderWindow()
        self.rw.SetMultiSamples(0)
        # A full framebuffer underlay owns the annotation rails. The model renderer
        # is scissored to the central rectangle even while panning or magnifying.
        self.rails = vtkRenderer()
        self.rails.InteractiveOff()
        self.rails.SetBackground(0.116, 0.151, 0.193)
        self.rw.AddRenderer(self.rails)
        self.rw.AddRenderer(r)
        self.filtered = None
        self.face_map = None
        self.hidden = set()
        self.material_focus = None
        self.query = True
        self.setMouseTracking(True)
        self.cursor_timer = C.QTimer(self)
        self.cursor_timer.setSingleShot(True)
        self.cursor_timer.timeout.connect(self.inspect_hover)
        self.hover_at = None
        r.SetBackground(0.104, 0.135, 0.174)
        r.SetBackground2(0.209, 0.250, 0.298)
        r.GradientBackgroundOn()
        self.cam = r.GetActiveCamera()
        self.cam.ParallelProjectionOn()
        self.style = vtkInteractorStyleTrackballCamera()
        self.SetInteractorStyle(self.style)
        self.actor = vtkActor()
        self.mapper = vtkPolyDataMapper()
        self.actor.SetMapper(self.mapper)
        self.actor.GetProperty().LightingOff()
        self.actor.GetProperty().SetEdgeColor(0.13, 0.20, 0.245)
        self.actor.GetProperty().SetLineWidth(1.0)
        self.actor.GetProperty().SetEdgeOpacity(0.52)
        self.mapper.SetScalarModeToUseCellFieldData()
        self.mapper.SelectColorArray("RGB")
        self.mapper.SetColorModeToDirectScalars()
        self.mapper.SetInterpolateScalarsBeforeMapping(False)
        r.AddActor(self.actor)
        self.highlight = vtkActor()
        self.highlight.SetMapper(vtkPolyDataMapper())
        prop = self.highlight.GetProperty()
        prop.SetColor(1.0, 0.87, 0.18)
        prop.SetLineWidth(3.0)
        prop.LightingOff()
        prop.SetRepresentationToWireframe()
        self.highlight.GetMapper().SetResolveCoincidentTopologyToPolygonOffset()
        self.highlight.GetMapper().SetRelativeCoincidentTopologyLineOffsetParameters(-3, -3)
        self.highlight.VisibilityOff()
        self.highlight.PickableOff()
        r.AddActor(self.highlight)
        self.picker = vtkCellPicker()
        self.picker.SetTolerance(0.000005)
        self.picker.PickFromListOn()
        self.picker.AddPickList(self.actor)
        self.visibility_picker = vtkCellPicker()
        self.visibility_picker.SetTolerance(self.picker.GetTolerance())
        self.visibility_picker.PickFromListOn()
        self.visibility_picker.AddPickList(self.actor)
        self.preview = False
        self.s = None
        self.marker = vtkCameraOrientationWidget()
        self.marker.SetParentRenderer(r)
        self.marker.GetRepresentation().AnchorToLowerRight()
        self.marker.AnimateOff()
        self._axis_input = False
        self.marker.AddObserver("StartInteractionEvent", self.axis_press)
        self.marker.EnabledOn()
        self.overlay = Overlay(self)
        self.key = None
        self._subset_key = None
        self.start_at = None
        self._pending_press = None
        self._dragging = False
        self.s = None
        self.fitted = False
        self.setFocusPolicy(C.Qt.ClickFocus)

    def update_field(self, s, mode="结果", fit=False):
        self.s = s
        m = s.surface()
        preview = mode in ("建模", "网格")
        refit = preview != self.preview and self.fitted
        self.preview = preview
        key = (id(s), s.index, id(m))
        pts = m["faces"] if preview else s.points3d()
        if key != self.key:
            self.key = key
            self.mesh = cells(pts, m.get("counts"))
            self.mesh.cell_data["zone_id"] = m["ids"].copy()
            self.mapper.SetInputData(self.mesh)
        else:
            self.mesh.points = np.ascontiguousarray(pts.reshape(-1, 3))
        if preview:
            if "material" in m:
                table = np.array([rgb(a["color"]) for a in s.case.raw["strata"]], np.uint8)
                colors = table[m["material"]]
            else:
                colors = np.tile(np.array([94, 159, 172], np.uint8), (len(pts), 1))
        else:
            ramp, (lo, hi) = s.scale()
            idx = np.clip((s.values() - lo) / (hi - lo) * len(ramp), 0, len(ramp) - 1).astype(int)
            colors = np.asarray([rgb(x) for x in ramp], dtype=np.uint8)[idx]
        layers = m.get("material")
        if layers is None:
            layers = np.zeros(len(pts), dtype=int)
        if preview and self.material_focus is not None and "material" in m:
            colors[layers != self.material_focus] = [102, 115, 128]
        self.mesh.cell_data["RGB"] = colors
        self.mesh.Modified()
        # Keep the original cell arrays intact. A filtered draw list always
        # maps back to original face indices, including clip-cap polygons.
        visible_key = (key, frozenset(self.hidden))
        if self._subset_key != visible_key:
            self._subset_key = visible_key
            self.face_map = np.flatnonzero(~np.isin(layers, list(self.hidden))) if self.hidden else None
            self.filtered = None
            if self.face_map is not None and len(self.face_map):
                counts = m.get("counts")
                self.filtered = cells(
                    pts[self.face_map], None if counts is None else counts[self.face_map]
                )
                self.filtered.cell_data["zone_id"] = m["ids"][self.face_map]
            self.mapper.SetInputData(self.mesh if self.filtered is None else self.filtered)
        self.actor.SetVisibility(self.face_map is None or bool(len(self.face_map)))
        if self.filtered is not None:
            self.filtered.points = np.ascontiguousarray(pts[self.face_map].reshape(-1, 3))
            self.filtered.cell_data["RGB"] = colors[self.face_map]
            self.filtered.Modified()
        self.actor.GetProperty().SetEdgeVisibility(mode == "网格" or s.edges)
        if preview:
            self.actor.GetProperty().LightingOn()
            self.actor.GetProperty().SetAmbient(0.58)
            self.actor.GetProperty().SetDiffuse(0.42)
        else:
            self.actor.GetProperty().LightingOff()
        self.select(s.selected, False)
        if fit:
            self.orient(s.orientation)
        elif refit:
            self.fit()
        else:
            self.ren.ResetCameraClippingRange()
            self.rw.Render()

    def select(self, i, render=True):
        if i is not None and self.face_map is not None and i not in self.face_map:
            i = None
        self.highlight.SetVisibility(i is not None)
        if i is not None:
            ids = self.mesh.get_cell(i).points
            self.highlight.GetMapper().SetInputData(cells(ids[None], None))
        if render:
            self.rw.Render()

    def orient(self, angle):
        basis = rotate(angle)
        self.cam.SetFocalPoint(0, 0, 0)
        self.cam.SetPosition(*basis[2])
        self.cam.SetViewUp(*basis[1])
        self.fit()

    def fit(self):
        if self.s is None:
            return
        xyz = self.mesh.points
        cam = self.cam
        w, h = self.rw.GetSize()
        z = -np.array(cam.GetDirectionOfProjection())
        x = np.cross(cam.GetViewUp(), z)
        x /= np.linalg.norm(x)
        basis = np.array([x, np.cross(z, x), z])
        pts = xyz @ basis.T
        length = np.ptp(pts, axis=0)
        center = ((pts.max(0) + pts.min(0)) / 2) @ basis
        cam.SetFocalPoint(*center)
        cam.SetPosition(*(center + z * np.linalg.norm(length) * 2))
        self.layout_rails()
        w, h = self.ren.GetSize()
        cam.SetWindowCenter(0, 0)
        cam.SetParallelScale(0.536 * max(length[1], length[0] * h / max(1, w)))
        self.ren.ResetCameraClippingRange()
        self.rw.Render()
        self.fitted = True

    def layout_rails(self):
        w, h = self.rw.GetSize()
        if w < 2 or h < 2:
            return
        k = self.devicePixelRatioF()
        right = min(round(121 * k), w // 2)
        bottom = min(round(30 * k), h // 3)
        self.ren.SetViewport(0, bottom / h, 1 - right / w, 1)

    def zoom(self, multiplier):
        self.fitted = False
        self.cam.Zoom(multiplier)
        self.ren.ResetCameraClippingRange()
        self.rw.Render()

    def in_model(self, x, y):
        w, h = self.rw.GetSize()
        a, b = self.ren.GetOrigin()
        width, height = self.ren.GetSize()
        xx = x * w / self.width()
        yy = h - 1 - y * h / self.height()
        return a <= xx < a + width and b <= yy < b + height

    def original(self, index):
        if index < 0:
            return -1
        return index if self.face_map is None else int(self.face_map[index])

    def inspect_hover(self):
        if self.hover_at is not None and self.s is not None:
            self.hovered.emit(self.pick(*self.hover_at))

    def leaveEvent(self, e):
        self.cursor_timer.stop()
        self.hover_at = None
        self.hovered.emit(-1)
        super().leaveEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "marker"):
            k = self.devicePixelRatioF()
            extent = round(max(40, min(88, self.height() * 0.214)) * k)
            rep = self.marker.GetRepresentation()
            rep.SetSize(extent, extent)
            rep.SetPadding(round(62 * k - extent / 2), round(5 * k))
            self.layout_rails()
            self.marker.SquareResize()
        if getattr(self, "s", None) is not None and self.fitted:
            self.fit()

    def mouseDoubleClickEvent(self, e):
        if e.button() == C.Qt.LeftButton:
            if self.in_model(e.position().x(), e.position().y()):
                self.fit()
        else:
            super().mouseDoubleClickEvent(e)

    def _getPixelRatio(self):
        # VTK's Qt default consults the cursor screen, which may differ from this window.
        return self.devicePixelRatioF()

    def axis_press(self, *_):
        self._axis_input = True

    def mousePressEvent(self, e):
        self.start_at = e.position().toPoint() if e.button() == C.Qt.LeftButton else None
        self._axis_input = False
        self._pending_press = None
        self._dragging = False
        self._blocked = False
        self.cursor_timer.stop()
        if self.start_at is not None:
            # The orientation widget can consume a click using the previous hover.
            # Refresh the interactor position even on a click with no preceding move.
            ctrl, shift = self._GetCtrlShift(e)
            self._setEventInformation(e.position().x(), e.position().y(), ctrl, shift, chr(0), 0, None)
            renderer = self.marker.GetRepresentation().GetRenderer()
            if not renderer.IsInViewport(*self._Iren.GetEventPosition()):
                # Defer trackball capture. A hover between down and up must not move the camera.
                if not self.in_model(self.start_at.x(), self.start_at.y()):
                    self.start_at = None
                    self._blocked = True
                    return
                self._pending_press = e.clone()
                e.accept()
                return
            self._Iren.MouseMoveEvent()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if not e.buttons() and self.start_at is None:
            self.hover_at = (e.position().x(), e.position().y())
            if not self.cursor_timer.isActive():
                self.cursor_timer.start(60)
        if self.start_at is not None and not e.buttons() & C.Qt.LeftButton:
            return
        if self._pending_press is not None:
            if (e.position().toPoint() - self.start_at).manhattanLength() <= 3:
                return
            press = self._pending_press
            self._pending_press = None
            self._dragging = True
            ctrl, shift = self._GetCtrlShift(press)
            self._setEventInformation(
                press.position().x(), press.position().y(), ctrl, shift, chr(0), 0, None
            )
            self._Iren.MouseMoveEvent()
            super().mousePressEvent(press)
        if e.buttons():
            self.fitted = False
        super().mouseMoveEvent(e)

    def wheelEvent(self, e):
        if not self.in_model(e.position().x(), e.position().y()):
            return
        self.fitted = False
        super().wheelEvent(e)

    def mouseReleaseEvent(self, e):
        if getattr(self, "_blocked", False):
            self._blocked = False
            return
        if self._pending_press is not None and e.button() == C.Qt.LeftButton:
            self._pending_press = None
            origin = self.start_at
            self.start_at = None
            if self.query and (origin - e.position().toPoint()).manhattanLength() <= 3:
                self.picked.emit(self.pick(origin.x(), origin.y()))
            e.accept()
            return
        super().mouseReleaseEvent(e)
        if getattr(self, "_axis_input", False):
            self.fit()
            self.start_at = None
            return
        pos = e.position().toPoint()
        if (
            self.query
            and not self._dragging
            and self.start_at is not None
            and (self.start_at - pos).manhattanLength() <= 3
        ):
            self.picked.emit(self.pick(pos.x(), pos.y()))
        self.start_at = None

    def pick(self, x, y):
        if not self.actor.GetVisibility() or not self.in_model(x, y):
            return -1
        w, h = self.rw.GetSize()
        if not self.picker.Pick(x * w / self.width(), h - 1 - y * h / self.height(), 0, self.ren):
            return -1
        return self.original(int(self.picker.GetCellId()))

    def display_pos(self, xyz):
        w, h = self.rw.GetSize()
        self.ren.SetWorldPoint(*xyz, 1.0)
        self.ren.WorldToDisplay()
        x, y, _ = self.ren.GetDisplayPoint()
        return round(x * self.width() / w), round((h - 1 - y) * self.height() / h)

    def image(self):
        cap = vtkWindowToImageFilter()
        cap.SetInput(self.rw)
        cap.ReadFrontBufferOff()
        cap.Update()
        data = cap.GetOutput()
        w, h, _ = data.GetDimensions()
        a = np.ascontiguousarray(vtk_to_numpy(data.GetPointData().GetScalars()).reshape(h, w, 3)[::-1])
        return G.QImage(a.data, w, h, w * 3, G.QImage.Format_RGB888).copy()
