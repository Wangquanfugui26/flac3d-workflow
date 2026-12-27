"""Portable reports from FLAC3D crest histories or displacement CSV files."""
import base64
from io import BytesIO
from pathlib import Path

import numpy as np
from matplotlib.figure import Figure


def write_report(source: Path, output: Path, fmt="html"):
    vertical = source.suffix.lower() == ".his"
    if vertical:
        steps, values = np.loadtxt(source, skiprows=2, ndmin=2).T
        label = "Crest vertical displacement"
    else:
        from ..postprocess import ResultExtractor
        data = ResultExtractor(str(source)).extract_from_csv(str(source))
        values = data.displacement_total
        if values is None:
            raise ValueError("CSV needs a displacement_total column in metres")
        steps = np.arange(1, len(values) + 1)
        label = "Total displacement"
    if not len(values) or not np.isfinite(values).all() or not np.isfinite(steps).all():
        raise ValueError("Expected finite, nonempty history")
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = (f"{len(values)} samples | Last sample {steps[-1]:g} | "
               f"Last value {values[-1]:.6g} m | Peak magnitude {abs(values).max():.6g} m")
    note = "Teaching example only. Check solver.log for convergence. No factor of safety was calculated."
    fig = Figure(figsize=(9, 3.6), layout="constrained")
    ax = fig.subplots()
    ax.plot(steps, values, color="#007c78", linewidth=2.3)
    ax.fill_between(steps, values, color="#007c78", alpha=.09)
    ax.set(xlabel="Cycle" if vertical else "Sample", ylabel=label + " (m)")
    ax.grid(alpha=.2)
    ax.spines["right"].set_visible(False)
    ax.spines["top"].set_visible(False)
    if fmt == "markdown":
        chart = output.with_suffix(".png")
        fig.savefig(chart, dpi=140)
        report = f"# {label}\n\n{summary}\n\n![History](<{chart.name}>)\n\n{note}\n"
    else:
        buf = BytesIO()
        fig.savefig(buf, format="png", dpi=140)
        img = base64.b64encode(buf.getvalue()).decode("ascii")
        report = f"""<!doctype html><meta charset="utf-8"><title>{label}</title>
<style>body{{max-width:940px;margin:6% auto;padding:20px;color:#18334b;font:17px/1.6 sans-serif}}
strong{{color:#007c78}} img{{width:100%}}</style>
<strong>FLAC3D WORKFLOW / HISTORY</strong><h1>{label}</h1><p>{summary}</p>
<img alt="{label}" src="data:image/png;base64,{img}"><p>{note}</p>"""
    output.write_text(report, encoding="utf8")
