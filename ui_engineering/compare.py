"""Read-only harness for matched Windows client sizes and camera/solver states."""

import ctypes, json, os, sys, subprocess, time, traceback, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "build/font-review"


def capture(version, width, height, scale):
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    os.environ["QT_SCALE_FACTOR"] = str(scale * 0.96 / ctypes.windll.user32.GetDpiForSystem())
    sys.path.insert(0, str(ROOT / ("ui_cae_v4" if version == "original" else "ui_engineering")))
    from preview import Workbench, catalog
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    import numpy as np

    dest = OUTPUT / f"{version}-{width}-{scale}"
    dest.mkdir(exist_ok=True, parents=True)
    errors = []
    sys.excepthook = lambda *v: (traceback.print_exception(*v), errors.append(str(v[1])))
    app = QApplication([])
    a = Workbench(catalog())
    a.setWindowFlag(Qt.WindowTransparentForInput, True)
    a.setWindowOpacity(0.01)
    dpr = a.devicePixelRatioF()
    assert abs(dpr - scale / 100) < 1e-6
    a.resize(round(width / dpr), round(height / dpr))
    a.show()
    a.begin()

    def update():
        QTest.qWait(45)
        app.processEvents()
        a.view.rw.WaitForCompletion()
        app.processEvents()
        assert not errors, errors

    def dock(want):
        if a.stack.isHidden() == want or (want and a.tab != "曲线"):
            a.bottom_tab("曲线" if want else a.tab, want)
        update()
        assert a.stack.isVisible() == want

    def field(i):
        assert a.switch_source(i)
        a.set_field(4)
        if not a.s.edges:
            a.meshbtn.click()
        a.seek(19)
        update()

    records = {}

    def record(key):
        a.tree.verticalScrollBar().setValue(0)
        a.scroll.verticalScrollBar().setValue(0)
        update()
        v = a.view
        s = a.s
        img = a.snapshot(a)
        assert abs(img.width() - width) <= 1 and abs(img.height() - height) <= 1, (img.size(), key)
        assert img.save(str(dest / (key + ".png")))
        axis = v.marker.GetRepresentation().GetRenderer()
        assert axis.GetOrigin()[0] >= v.ren.GetSize()[0]
        if not v.preview:
            assert v.overlay.legend.actor.GetPosition()[0] >= v.ren.GetSize()[0]

        def sha(x):
            return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()

        state = dict(
            cases=[c.stats["zones"] for c in s.cases],
            case=s.index,
            stage=a.stage,
            field=s.field,
            step=s.frame,
            mag=float(s.magnification),
            cut=s.cut,
            plane=[s.axis, s.pct, s.high],
            edges=s.edges,
            layer=v.material_focus,
            point=s.probe,
            selection=None if s.selected is None else int(s.surface()["ids"][s.selected]),
            direction=list(np.round(v.cam.GetDirectionOfProjection(), 7)),
            docks=[x.isVisible() for x in (a.left, a.right, a.bottom, a.stack)],
            ids=sha(s.surface()["ids"]),
            values=sha(s.values()),
            points=sha(v.mesh.points),
            colors=sha(v.mesh.cell_data["RGB"]),
        )
        w, h = v.ren.GetSize()
        records[key] = dict(
            dpi=dpr * 96,
            raster=[img.width(), img.height()],
            window=list(v.rw.GetSize()),
            viewport=[w, h],
            origin=v.ren.GetOrigin(),
            pixels=w * h,
            ratio=w * h / (img.width() * img.height()),
            camera_scale=v.cam.GetParallelScale(),
            state=state,
        )
        if version != "original":
            from font_checks import inspect

            records[key]["fonts"] = inspect(a)

    try:
        update()
        field(0)
        a.choose_material(2)
        dock(False)
        a.orient("轴测")
        record("material")
        field(1)
        a.set_factor(-1)
        dock(True)
        a.orient("轴测")
        record("slope")
        field(0)
        dock(True)
        a.select_point(0)
        a.locate()
        update()
        a.view.zoom(2.9)
        assert int(a.s.surface()["ids"][a.s.selected]) == 2531
        record("tunnel")
        a.focusbtn.click()
        record("focus")
        a.focusbtn.click()
        field(2)
        dock(False)
        a.orient("正视")
        record("dense")
        field(0)
        a.goto("求解")
        a.orient("轴测")
        record("log")
        assert not errors
        (dest / "measurements.json").write_text(
            json.dumps(records, indent=2, ensure_ascii=False), encoding="utf8"
        )
        print(dest.name, {k: x["pixels"] for k, x in records.items()}, flush=True)
    finally:
        a.close()
        app.processEvents()


if __name__ == "__main__":
    if len(sys.argv) == 5:
        capture(sys.argv[1], *map(int, sys.argv[2:]))
    else:
        for version in sys.argv[1:] or ["original", "type"]:
            assert version in ("original", "type", "final")
            for w, h in ((1366, 768), (1920, 1080)):
                for scale in (150, 125, 100):
                    print(time.strftime("%T"), version, w, scale, flush=True)
                    r = subprocess.run(
                        [sys.executable, "-B", "-E", __file__, version, str(w), str(h), str(scale)],
                        cwd=ROOT,
                        check=False,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        timeout=120,
                    )

                    print(r.stdout.decode("utf-8", errors="replace"), flush=True)
                    r.check_returncode()
