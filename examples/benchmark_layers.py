"""Measure Tk geometry redraws locally. No solver, project writes or screenshot required."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import tkinter as tk

import numpy as np

from flac3d_workflow.core.grid import preview
from flac3d_workflow.desktop import Workbench
from flac3d_workflow.examples import layered_case, stratum


def benchmark(root, path, edges):
    kind, raw = layered_case("fitted")
    raw["density_level"] = "细"
    raw["strata"] = [
        stratum(raw, f"Layer {i + 1}", i, [[0, 2 + i * 2], [140, 8 + i * 7]] if i < 5 else [], rows=20)
        for i in range(6)
    ]
    app = Workbench(root, path, None)
    root.geometry("1260x840")
    root.update()
    app.mesh.set(edges)

    def reopen(n):
        app.form(kind, raw=raw)
        root.update()
        app.open_3d()
        root.update()

    def rotate(n):
        app.angle = (30 + n * 3, 24)
        app.draw()
        root.update_idletasks()

    def pan(n):
        app.pan = [n * 2, 0]
        app.draw()
        root.update_idletasks()

    def measure(action, count):
        times = []
        for i in range(count):
            start = perf_counter()
            action(i)
            times.append((perf_counter() - start) * 1000)
        med, p95 = np.percentile(times, [50, 95])
        print(f"{action.__name__}  n={count}  median={med:.1f} ms  p95={p95:.1f} ms")

    measure(reopen, 3)
    print("zones", len(preview(app.param, app.plan)) * 2, "mesh edges", edges)
    for single in (False, True):
        if single:
            app.layer_action("only", 1)
            root.update()
        print("isolated" if single else "all", "drawn faces", len(app.preview_hits))
        measure(rotate, 24)
        measure(pan, 24)
    app.layer_action("all")
    root.update()
    try:
        import psutil
    except ImportError:
        return
    peak = getattr(psutil.Process().memory_info(), "peak_wset", None)
    if peak:
        print(f"Peak working set {peak / 2**20:.1f} MiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mesh", action="store_true", help="Show individual mesh edges")
    options = parser.parse_args()
    window = tk.Tk()
    window.attributes("-alpha", 0)
    try:
        with TemporaryDirectory() as tmp:
            benchmark(window, Path(tmp), options.mesh)
    finally:
        window.destroy()
