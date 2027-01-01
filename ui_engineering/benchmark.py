"""Acceptance on existing FLAC3D results, without dispatching solver work.

Use the Tk 0.20 interpreter for tk and the isolated preview interpreter for qt.
Arguments: tk|qt, width, height, effective percentage, output directory.
"""

from pathlib import Path
import sys, json, ctypes, time, traceback, os
import numpy as np

HOME = Path.home() / "FLAC3D-Workflow"
dense = Path("build/三向剖切16/圆形巷道")
paired = Path("build/workspace20/巷道双工况.fwz")
profile = HOME / "projects" / "0.20-边坡-三维剖切.fwz"
failures = []


def error(*args):
    failures.append(str(args[1]))
    traceback.print_exception(*args)


def faces(m):
    y = m["faces"][:, :, 1]
    ix = np.flatnonzero(np.all(y == y.min(), axis=1))
    assert len(ix) == 2720
    return ix[np.linspace(20, len(ix) - 21, 48, dtype=int)]


def timing(fn, draw, n):
    durations = []
    for i in range(n):
        t = time.perf_counter()
        fn(i)
        draw()
        durations.append((time.perf_counter() - t) * 1000)
    return [round(float(x), 2) for x in np.percentile(durations, [50, 95])]


def old(w, h, scale, out):
    import tkinter as tk
    from flac3d_workflow.desktop import Workbench
    from flac3d_workflow import __version__

    assert __version__ == "0.20.0"
    root = tk.Tk()
    root.attributes("-alpha", 0.01)
    root.tk.call("tk", "scaling", scale * 96 / 72)
    root.report_callback_exception = error
    a = Workbench(root, out / "temp", executable="offline")
    root.geometry(f"{w}x{h}+5+5")
    update = root.update
    update()
    r = {
        "version": __version__,
        "dpi": round(float(root.tk.call("tk", "scaling")) * 72, 2),
        "size": [root.winfo_width(), root.winfo_height()],
    }
    try:
        r["open"] = timing(lambda i: a.load(dense), update, 3)
        a.mesh.set(True)
        a.layers[4].invoke()
        a.change_view("正视 −Y")
        update()
        ok = [a.stats["zones"] == 5440 and a.layer == 4]
        r["canvas"] = [a.canvas.winfo_width(), a.canvas.winfo_height()]
        look = {i: item for item, i in a.hits.items()}
        pick = []
        for idx in faces(a.volume):
            expected = int(a.motion["zone_ids"][a.motion["surface_zones"][idx]])
            if idx not in look:
                pick.append([expected, None])
                continue
            x, y = np.rint(np.array(a.face_coords(look[idx])).reshape(-1, 2).mean(axis=0)).astype(int)
            for action in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                a.canvas.event_generate(action, x=int(x), y=int(y))
            update()
            pick.append([expected, None if a.pin is None else int(a.volume["ids"][a.pin])])
        r["pick"] = pick
        a.clear_pin()
        a.open_cut(50, True, axis="Y")
        a.change_view("正视 −Y")
        update()
        cut_picks = []
        face_ids = {
            int(a.volume["ids"][i]): item for item, i in a.hits.items() if i >= a.volume["cap_start"]
        }
        for idx in np.linspace(24, len(a.data["ids"]) - 25, 24, dtype=int):
            expected = int(a.data["ids"][idx])
            if expected not in face_ids:
                cut_picks.append([expected, None])
                continue
            x, y = np.rint(
                np.array(a.face_coords(face_ids[expected])).reshape(-1, 2).mean(axis=0)
            ).astype(int)
            for action in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                a.canvas.event_generate(action, x=int(x), y=int(y))
            update()
            hit = a.pin
            cut_picks.append(
                [
                    expected,
                    None if hit is None or hit < a.volume["cap_start"] else int(a.volume["ids"][hit]),
                ]
            )
        r["cut_pick"] = cut_picks
        a.clear_pin()
        a.toggle_cut()
        update()

        def turn(i):
            a.angle = (30 + i * 3, 24)
            a.draw()

        r["rotate"] = timing(turn, update, 24)
        a.toggle_cut()
        a.open_cut(35, False, axis="X", orient=True)

        def cut(i):
            a.cut_slider.set(35 + i)
            a.apply_cut()

        r["clip"] = timing(cut, update, 24)
        ok.append(a.volume["cut_axis"] == "X" and np.isclose(a.volume["cut_at"], 23.2))
        r["reopen"] = timing(lambda i: a.open_project(paired), update, 3)
        ok.append(a.active_case == 1 and a.frame == 19 and a.layer == 4)
        r["switch"] = timing(lambda i: a.compare_result(), update, 12)
        ok.append(a.active_case == 1 and a.frame == 19 and a.volume["cut_axis"] == "X")
        a.toggle_points()
        a.point.current(1)
        a.point.event_generate("<<ComboboxSelected>>")
        update()
        ok.append(a.capture().pair_chart.zones == (None, 2448))
        a.open_project(profile)
        update()
        ok.append(
            a.volume["cut_axis"] == "Y" and a.frame == 19 and a.stats["factor_of_safety"] == 2.52344
        )
        r["ok"] = list(map(bool, ok))
    finally:
        root.destroy()
    return r


def modern(w, h, scale, out):
    # Windows screen here uses 125% (120 DPI). Request per-process scaling only.
    base = ctypes.windll.user32.GetDpiForSystem() / 96
    os.environ["QT_SCALE_FACTOR"] = str(scale / base)
    import preview
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    sys.excepthook = error
    sources = preview.catalog() + [
        dict(name="巷道 · 工作区", files=[str(paired)]),
        dict(name="边坡 · 工作区", files=[str(profile)]),
    ]
    a = preview.Workbench(sources)
    a.setWindowFlag(Qt.WindowTransparentForInput, True)
    a.setWindowOpacity(0.01)
    dpr = a.devicePixelRatioF()
    a.resize(round(w / dpr), round(h / dpr))
    a.show()
    a.begin(2)

    def update():
        app.processEvents()
        a.view.rw.WaitForCompletion()
        app.processEvents()

    update()

    def shot(label):
        update()
        image = a.snapshot(a)
        assert image.save(str(out / (label + ".png")))
        assert abs(image.width() - w) <= 1 and abs(image.height() - h) <= 1, (
            image.width(),
            image.height(),
            label,
        )
        r["raster"] = [image.width(), image.height()]

    r = {
        "dpi": dpr * 96,
        "size": [round(a.width() * dpr), round(a.height() * dpr)],
        "logical": [a.width(), a.height()],
    }
    try:
        r["open"] = timing(lambda i: a.switch_source(2), update, 3)
        a.meshbtn.click()
        a.field_box.activated.emit(4)
        a.orient("正视")
        update()
        ok = [a.s.case.stats["zones"] == 5440 and a.s.field == 4]
        r["canvas"] = list(a.view.rw.GetSize())
        r["renderer"] = a.view.rw.GetClassName()
        r["opengl"] = a.view.rw.SupportsOpenGL()
        pick = []
        c = a.s.case
        for idx in faces(c.volume):
            expected = int(c.motion["zone_ids"][c.motion["surface_zones"][idx]])
            x, y = a.view.display_pos(c.volume["faces"][idx].mean(0))
            QTest.mouseClick(a.view, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
            update()
            hit = a.s.selected
            pick.append([expected, None if hit is None else int(a.view.mesh.cell_data["zone_id"][hit])])
        r["pick"] = pick
        shot("dense")
        a.focusbtn.click()
        update()
        r["focus"] = list(a.view.rw.GetSize())
        assert a.right.isHidden() and a.left.isHidden() and a.bottom.isHidden()
        a.focusbtn.click()
        update()
        assert not a.right.isHidden() and not a.left.isHidden() and not a.bottom.isHidden()
        assert (
            a.view.pick(*a.view.display_pos(c.volume["faces"][faces(c.volume)[-1]].mean(0)))
            == faces(c.volume)[-1]
        )
        a.pick(-1)
        a.cutbtn.click()
        update()
        cut_picks = []
        for idx in np.linspace(24, len(c.data["ids"]) - 25, 24, dtype=int):
            expected = int(c.data["ids"][idx])
            x, y = a.view.display_pos(c.data["centers"][idx])
            QTest.mouseClick(a.view, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
            update()
            hit = a.s.selected
            cut_picks.append(
                [
                    expected,
                    None
                    if hit is None or hit < a.s.surface()["cap_start"]
                    else int(a.view.mesh.cell_data["zone_id"][hit]),
                ]
            )
        r["cut_pick"] = cut_picks
        a.pick(-1)
        a.cutbtn.click()
        update()

        def turn(i):
            a.view.orient((30 + i * 3, 24))

        r["rotate"] = timing(turn, update, 24)
        a.cutbtn.click()
        a.ax.activated.emit(0)
        a.side.click()
        r["clip"] = timing(lambda i: a.pct.setValue(35 + i), update, 24)
        ok.append(a.s.axis == "X" and np.isclose(a.s.surface()["cut_at"], 23.2))
        r["reopen"] = timing(lambda i: a.switch_source(len(sources) - 2), update, 3)
        ok.append(a.s.index == 1 and a.s.frame == 19 and a.s.field == 4)
        r["switch"] = timing(lambda i: a.ab[1 - a.s.index].click(), update, 12)
        ok.append(a.s.index == 1 and a.s.frame == 19 and a.s.surface()["cut_axis"] == "X")
        a.bottom_tab("曲线", True)
        a.points.activated.emit(1)
        a.locatebtn.click()
        update()
        ok.append(a.s.traces()[0] is None and int(a.s.surface()["ids"][a.s.selected]) == 2448)
        shot("missing")
        a.switch_source(len(sources) - 1)
        update()
        ok.append(a.s.axis == "Y" and a.s.frame == 19 and a.s.case.stats["factor_of_safety"] == 2.52344)
        shot("slope")
        assert all(
            a.readout.fontMetrics().horizontalAdvance(row) <= a.readout.width() - 10
            for row in a.readout.text().splitlines()
        ), a.readout.text()
        r["ok"] = list(map(bool, ok))
        r["fit"] = all(
            v.width() >= v.minimumSizeHint().width() - 1
            for v in [a.cutbtn, a.meshbtn, a.probebtn, a.fitbtn, *a.steps.values()]
        )
        r["effective"] = [round(a.width() * dpr), round(a.height() * dpr)]
        from review_checks import exercise

        r.update(exercise(a, update, shot))
        from workspace_checks import exercise_workspace

        r["workspace"] = exercise_workspace(a, update, shot)
    finally:
        a.close()
        app.processEvents()
    return r


if __name__ == "__main__":
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    variant, w, h, dpi, path = sys.argv[1:]
    target = Path(path)
    target.mkdir(exist_ok=True, parents=True)
    result = (old if variant == "tk" else modern)(int(w), int(h), int(dpi) / 100, target)
    result["errors"] = failures
    result["matched"] = sum(a == b for a, b in result["pick"])
    result["cut_matched"] = sum(a == b for a, b in result["cut_pick"])
    print(
        variant,
        w,
        h,
        dpi,
        {
            k: v
            for k, v in result.items()
            if k
            not in ["pick", "cut_pick", "profile_pick", "profile_cut", "profile_legend", "road_legend"]
        },
    )
    (target / "benchmark.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    assert not failures and all(result["ok"])
    if variant == "qt":
        assert result["fit"] and result["matched"] == 48 and result["cut_matched"] == 24
