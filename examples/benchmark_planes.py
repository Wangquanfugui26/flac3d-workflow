"""Measure the native section controls against an existing result. No solver is launched."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import tkinter as tk

import numpy as np

from flac3d_workflow.desktop import Workbench


def benchmark(window, result, local):
    errors = []
    window.report_callback_exception = lambda *error: errors.append(error[1])
    app = Workbench(window, local)
    window.geometry("1260x840")
    window.update()

    def measure(action, steps):
        times = []
        for i in steps:
            start = perf_counter()
            action(i)
            window.update()
            times.append((perf_counter() - start) * 1000)
            if errors:
                raise errors[0]
        median, p95 = np.percentile(times, [50, 95])
        print(
            f"{action.__name__}  n={len(times)}  median={median:.1f} ms  p95={p95:.1f} ms", flush=True
        )

    def reopen(i):
        app.load(result)
        if app.mode != 1 or not app.motion or "bricks" not in app.motion or app.folder != result:
            raise ValueError("Use a workbench result with brick data")

    app.mesh.set(True)
    measure(reopen, range(3))
    print("zones", app.stats["zones"])
    app.toggle_cut()
    window.update()
    sizes = []

    def slide(i):
        app.cut_slider.set(i)
        app.apply_cut()
        window.update_idletasks()
        if app.cut_source is None:
            raise ValueError(app.status["text"])
        sizes.append(len(app.hits))

    def replay(i):
        app.slider.set(i)
        window.update_idletasks()
        if app.frame != i:
            raise ValueError("Unexpected replay frame")

    def rotate(i):
        app.angle = (yaw + i, pitch)
        app.draw()

    def pan(i):
        app.pan = [i * 2, 0]
        app.draw()

    for axis in "XYZ":
        app.show(1)
        app.factor.set("原形")
        app.set_layer(0)
        app.change_view("轴测")
        app.cut_axis.current("XYZ".index(axis))
        app.cut_axis.event_generate("<<ComboboxSelected>>")
        window.update()
        print(axis)
        sizes.clear()
        measure(slide, range(2, 98, 4))
        print("drawn faces", min(sizes), max(sizes))
        app.center_cut()
        app.show(2)
        app.factor.set("自动")
        app.set_layer(4)
        app.slider.set(0)
        window.update()
        measure(replay, range(1, 31))
        yaw, pitch = app.angle
        measure(rotate, range(24))
        measure(pan, range(24))
    try:
        import psutil
    except ImportError:
        return
    peak = getattr(psutil.Process().memory_info(), "peak_wset", None)
    if peak:
        print(f"Peak working set {peak / 2**20:.1f} MiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    options = parser.parse_args()
    root = tk.Tk()
    root.attributes("-alpha", 0)
    try:
        with TemporaryDirectory() as folder:
            benchmark(root, options.result, Path(folder))
    finally:
        root.destroy()
