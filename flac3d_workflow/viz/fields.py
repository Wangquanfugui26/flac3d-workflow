"""Offline 3D surfaces and a physical-scale center section for slope bricks."""
import numpy as np
from matplotlib.collections import PolyCollection
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Patch
import plotly.graph_objects as go

from ..fields import FACES, surfaces

INK = "#122C40"
GRAY = "#64788A"
DISP = ["#eef7f5", "#6bc8bd", "#148a91", "#155981", "#172852"]
SHEAR = ["#f5f0df", "#f8ce74", "#f18c4b", "#cf403f", "#701d55"]
FLAGS = ["#e4ebef", "#97adb9", "#198b8a", "#e3a238", "#923956"]
LABELS = ["Elastic", "Past only", "Shear", "Tension", "Both"]
BAND = ["#d9e5eb", "#bd3652"]


def category(bits):
    current = bits & 3
    return current + 1 if current else int(bool(bits & 12))


def draw_section(output, nodes, zones, band, stats):
    mid = (min(p[1] for p in nodes.values()) + max(p[1] for p in nodes.values())) / 2
    cells = []
    for i, (_, _, ids) in zones.items():
        quad = np.array([nodes[ids[k]] for k in FACES[0]])
        if np.allclose(quad[:, 1], mid, rtol=1e-5, atol=1e-9):
            cells.append((i, quad))
    if not cells:
        raise ValueError("Expected a center plane in the generated slope mesh")
    polygons = [q[:, [0, 2]] for _, q in cells]
    disp = [np.linalg.norm(q[:, 3:], axis=1).mean() * 1000 for _, q in cells]
    strain = [zones[i][0] for i, _ in cells]
    flags = [category(zones[i][1]) for i, _ in cells]
    mask = [int(i in band) for i, _ in cells]
    fig = Figure(figsize=(13, 10.8), facecolor="white")
    fig.text(.052, .956, "FLAC3D   /   STRENGTH REDUCTION", color="#147674", weight="bold", fontsize=11)
    fig.text(.948, .956, f"{stats['zones']:,} ZONES     /     Y = {mid:g} m", ha="right", color=GRAY, fontsize=11)
    fig.text(.05, .902, "Slope response at the " + stats["state"] + " bound", weight="bold", fontsize=25, color=INK)
    fig.text(.052, .867, f"Trial factor  {stats['trial_factor']:.6g}      |      Original coordinates in metres      |      Section on the positive Y side", color=GRAY, fontsize=12)
    panels = [
        ("Displacement magnitude", disp, DISP, "mm"),
        ("Shear strain increment", strain, SHEAR, "strain"),
        ("Plastic state", flags, FLAGS, LABELS),
        ("Candidate shear band", mask, BAND, ["Other", f"Connected group  /  P{stats['percentile']:g} threshold"]),
    ]
    for k, (title, values, colors, legend) in enumerate(panels):
        x, y = .079 + .485 * (k % 2), .528 - .39 * (k // 2)
        ax = fig.add_axes([x, y, .37, .274])
        ax.set_aspect("equal")
        ax.set_anchor("SW")
        fig.text(x, y + .292, title, color=INK, fontsize=15, weight="bold")
        if isinstance(legend, str):
            cmap = LinearSegmentedColormap.from_list("field", colors)
            pc = PolyCollection(polygons, cmap=cmap, array=np.asarray(values),
                                linewidths=.3, edgecolors="#34475933")
            pc.set_clim(0, max(max(values), 1e-12))
            bar = fig.colorbar(pc, cax=fig.add_axes([x, y-.053, .307, .011]), orientation="horizontal")
            bar.outline.set_visible(False)
            bar.ax.tick_params(labelsize=9, colors=GRAY, length=0)
            fig.text(x+.32, y-.053, legend, fontsize=10, color=GRAY)
        else:
            pc = PolyCollection(polygons, facecolors=[colors[j] for j in values],
                                linewidths=.45, edgecolors="#ffffff99")
            fig.legend([Patch(color=c) for c in colors], legend, loc="upper left",
                       bbox_to_anchor=(x, y-.04), ncol=len(colors), fontsize=9,
                       frameon=False, labelcolor=INK, borderaxespad=0, handlelength=1, columnspacing=.85)
        ax.add_collection(pc)
        ax.autoscale_view()
        ax.margins(0)
        ax.tick_params(labelsize=9, colors=GRAY, length=3)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.set_ylabel("Z (m)", color=GRAY)
        ax.set_xlabel("X (m)", color=GRAY, loc="right", labelpad=-1)
    contact = ", ".join(stats["boundary_contact"]) or "none detected"
    fig.text(.052, .028, f"Boundary contact (X or base): {contact}.   Displacement averages four face nodes.   Candidate band only, no verified slip surface.", fontsize=10, color=GRAY)
    fig.savefig(output / "section.png", dpi=165)


def render(output, nodes, zones, faces, band, stats):
    draw_section(output, nodes, zones, band, stats)
    fig = go.Figure()
    points = np.array(list(nodes.values()))
    lookup = {idx: k for k, idx in enumerate(nodes)}
    titles = ["Displacement", "Shear increment", "Plastic state"]
    if band:
        titles.append("Candidate band")
    for layer, title in enumerate(titles):
        shell = surfaces({i: zones[i] for i in sorted(band)})[0] if layer == 3 else faces
        triangles, owner = [], []
        for i, quad in shell:
            a, b, c, d = (lookup[j] for j in quad)
            triangles.extend([(a, b, c), (a, c, d)])
            owner.extend([i, i])
        options = {}
        if layer == 0:
            options.update(intensity=np.linalg.norm(points[:, 3:], axis=1)*1000,
                           colorscale=DISP, colorbar=dict(title="mm"), cmin=0,
                           cmax=stats["peak_displacement_mm"] or 1)
        elif layer == 1:
            options.update(intensitymode="cell", intensity=[zones[i][0] for i in owner],
                           colorscale=SHEAR, colorbar=dict(title="strain"), cmin=0,
                           cmax=stats["peak_shear_increment"] or 1)
        elif layer == 2:
            scale = [(edge/5, color) for j, color in enumerate(FLAGS) for edge in (j, j+1)]
            options.update(intensitymode="cell", intensity=[category(zones[i][1]) for i in owner],
                           colorscale=scale, cmin=-.5, cmax=4.5,
                           colorbar=dict(tickvals=list(range(5)), ticktext=LABELS))
        else:
            options["color"] = BAND[1]
        a, b, c = np.asarray(triangles).T
        fig.add_mesh3d(x=points[:, 0], y=points[:, 1], z=points[:, 2], i=a, j=b, k=c,
                       name=title, visible=layer == 0, flatshading=True,
                       lighting=dict(ambient=.85, diffuse=.35, specular=0),
                       hovertemplate="X %{x:.3g} m<br>Y %{y:.3g} m<br>Z %{z:.3g} m<extra></extra>",
                       **options)
    buttons = [dict(label=name, method="restyle", args=["visible", [k == j for j in range(len(titles))]])
               for k, name in enumerate(titles)]
    contact = ", ".join(stats["boundary_contact"]) or "none detected"
    fig.update_layout(
        title=dict(text=f"FLAC3D  /  {stats['state'].upper()}    ·    F = {stats['trial_factor']:.6g}    ·    {len(zones):,} zones", y=.97, yanchor="top"),
        font=dict(color=INK, family="Arial"), margin=dict(t=120, l=20, b=65, r=40),
        scene=dict(aspectmode="data", camera=dict(eye=dict(x=1.2, y=-2, z=.85)),
                   xaxis_title="X (m)", yaxis_title="Y (m)", zaxis_title="Z (m)"),
        updatemenus=[dict(type="buttons", buttons=buttons, direction="right", x=0, y=1.0,
                          xanchor="left", yanchor="bottom", bgcolor="white")],
        annotations=[dict(x=0, y=-.06, xref="paper", yref="paper", showarrow=False,
                          text=f"Drag to rotate  ·  P{stats['percentile']:g} screening  ·  {len(band)} candidate zones  ·  Boundary contact (X or base): {contact}<br>Screening only. No verified slip surface.")])
    fig.write_html(output / "model.html", include_plotlyjs=True, config={"displaylogo": False})
