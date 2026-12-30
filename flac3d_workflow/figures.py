"""Technical figures from the original arrays, independent of the window resolution."""

from dataclasses import dataclass
import math
import os
from pathlib import Path
import tempfile
import zipfile

import numpy as np

from .motion import STATE, displaced, projected, arrows, folded
from .monitor import COLORS, PAIR_COLORS
from .core.probes import paired_samples
from .viewport import field_colors, rotate, UNITS, LAYERS, FLAGS

INK = "#183348"
GREY = "#536778"


@dataclass(frozen=True)
class PairChart:
    """Snapshot a selected point before the desktop hands it to the render thread."""

    number: int
    point: tuple
    labels: tuple
    zones: tuple
    factors: tuple
    series: tuple

    @classmethod
    def capture(cls, pair, index, column):
        if not pair or index < 0:
            return None
        records = paired_samples(pair, index)
        if not any(records):
            return None
        return cls(
            index + 1,
            tuple(pair.probes[index]),
            pair.labels,
            tuple(c.data["ids"][r[0]] if r else None for c, r in zip(pair.cases, records)),
            tuple(c.stats["factor"] for c in pair.cases if not c.road),
            tuple(r[1][:, column].copy() if r else None for r in records),
        )


@dataclass
class FigureSpec:
    name: str
    data: dict
    motion: dict
    volume: dict
    stats: dict
    angle: object
    layer: int
    limits: dict
    stops: tuple
    divisions: int
    scale: float
    outline: bool
    vectors: bool
    mesh: bool
    points: list
    metric: str
    column: int
    frame: int
    kind: str
    grid: bool = False
    transparent: bool = False
    font: str = "Microsoft YaHei"
    side: str = "右侧"
    mesh_color: str = "#475866"
    pair_chart: PairChart = None


def caption(spec, frame):
    road = spec.kind == "road"
    stats = spec.stats
    if frame < 0:
        text = (
            f"开挖后平衡   /   顶底板移近量 {stats['closure']:.3f} mm"
            if road
            else f"失稳端   /   Fs = {stats['factor_of_safety']:.5f}"
        )
    else:
        case = "开挖卸荷" if road else f"固定折减 {stats['factor']:g}"
        text = f"{case}   /   计算步 {spec.data['steps'][frame]:04d}"
    if getattr(spec, "angle", None) is not None and "cut_axis" in spec.volume:
        axis = spec.volume["cut_axis"]
        side = ("+" if spec.volume["keep_high"] else "−") + axis
        text += f"   /   剖切 {axis} = {spec.volume['cut_at']:.3f} m   保留 {side}"
    scale = f"变形 ×{spec.scale:g}" if spec.scale else "原形"
    if spec.vectors and spec.angle is None:
        scale += f"   ·   矢量 ×{spec.scale or 1:g}"
    if spec.scale and folded(spec.data["xy"], displaced(spec.data, spec.motion, frame, spec.scale)):
        scale += "   /   剖面网格折叠"
    return text + "   /   " + scale


def legend(fig, key, spec, fonts):
    from matplotlib.colors import ListedColormap, BoundaryNorm
    from matplotlib.colorbar import ColorbarBase
    from matplotlib.patches import Patch

    if key is None:
        fig.legend(
            handles=[Patch(facecolor=c, label=t) for c, t in zip(FLAGS, STATE)],
            ncol=5,
            loc="lower center",
            frameon=False,
            prop={"family": fonts, "size": 10},
        )
        return
    ramp, lo, hi = key
    vertical = spec.side == "右侧"
    ax = fig.add_axes([0.836, 0.18, 0.023, 0.57] if vertical else [0.23, 0.105, 0.55, 0.033])
    unit = UNITS[spec.layer]
    name = LAYERS[spec.layer] + (f" ({unit})" if unit else "")
    if hi == lo:
        ax.set_facecolor(ramp[0])
        ax.set_xticks([])
        ax.set_yticks([])
        name += f"   {lo:g}"
    else:
        bounds = np.linspace(lo, hi, len(ramp) + 1)
        ticks = bounds[np.linspace(0, len(ramp), min(7, len(ramp) + 1), dtype=int)]
        bar = ColorbarBase(
            ax,
            cmap=ListedColormap(ramp),
            norm=BoundaryNorm(bounds, len(ramp)),
            ticks=ticks,
            orientation="vertical" if vertical else "horizontal",
            format="%.4g",
        )
        bar.ax.tick_params(labelsize=9, length=3, colors=INK)
    for t in ax.get_xticklabels() + ax.get_yticklabels():
        t.set_fontfamily(fonts)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title(name, fontsize=10, fontfamily=fonts, pad=8, color=INK)


def plot_map(fig, spec, frame, fonts):
    from matplotlib.collections import PolyCollection, LineCollection

    solid = spec.angle is not None
    fields = spec.volume if solid else spec.data
    colors, key = field_colors(fields, spec.layer, frame, spec.limits, spec.stops, spec.divisions)
    horizontal = spec.side == "底部" or key is None
    ax = fig.add_axes([0.095, 0.255, 0.85, 0.545] if horizontal else [0.095, 0.145, 0.66, 0.65])
    ax.set_aspect("equal", adjustable="box")
    polys = displaced(fields, spec.motion, frame, spec.scale)
    if solid:
        basis = rotate(spec.angle)
        pts, _, ids = projected(polys, basis, fields.get("counts"))
        polys = pts[ids, :, :2]
        colors = colors[ids]
        base = (fields["faces"] @ basis.T)[:, :, :2]
        ax.set_axis_off()
        # Use the left margin so a turned model never covers the axes.
        ox, oy = 0.048, 0.33 if horizontal else 0.19
        aspect = fig.get_figwidth() / fig.get_figheight()
        for (x, y, _), letter, color in zip(basis.T, "XYZ", ("#cb3e22", "#008962", "#1464a2")):
            if x * x + y * y > 0.01:
                ax.annotate(
                    "",
                    xy=(ox + x * 0.026, oy + y * 0.026 * aspect),
                    xytext=(ox, oy),
                    xycoords="figure fraction",
                    arrowprops=dict(arrowstyle="->", color=color, lw=1),
                )
                ax.text(
                    ox + x * 0.035,
                    oy + y * 0.035 * aspect,
                    letter,
                    transform=fig.transFigure,
                    color=color,
                    ha="center",
                    va="center",
                    fontsize=8,
                )
    else:
        base = fields["xy"]
        ax.set_xlabel("X (m)", fontfamily=fonts)
        ax.set_ylabel("Z (m)", fontfamily=fonts)
        ax.set_axisbelow(True)
        if spec.grid:
            ax.grid(color="#dce3ea", lw=0.5, linestyle="--")
        if spec.outline and spec.scale:
            ax.add_collection(
                LineCollection(
                    spec.motion["outline"], colors=INK, linewidths=0.7, linestyles="dashed", zorder=4
                )
            )
        if spec.vectors and spec.motion:
            xy, d = arrows(spec.data, spec.motion, frame, spec.scale or 1.0)
            visible = np.linalg.norm(d, axis=1) > 0.004 * np.ptp(base[:, :, 0])
            ax.quiver(
                *xy[visible].T,
                *d[visible].T,
                angles="xy",
                scale_units="xy",
                scale=1,
                color="#162f43",
                width=0.0023,
                zorder=5,
                minlength=0,
            )
        for number, idx, _ in spec.points:
            xy = polys[idx].mean(0)
            color = COLORS[number % len(COLORS)]
            ax.scatter(*xy, s=25, c=color, edgecolor="white", lw=0.8, zorder=6)
            ax.annotate(
                f"M{number + 1}",
                xy=xy,
                xytext=(5, 5),
                textcoords="offset points",
                color="white",
                fontsize=8,
                bbox=dict(boxstyle="square,pad=.18", fc=INK, ec="none"),
                zorder=7,
            )
    ax.add_collection(
        PolyCollection(
            polys,
            facecolors=colors,
            edgecolors=spec.mesh_color if spec.mesh else "face",
            linewidth=0.26 if spec.mesh else 0.13,
            antialiased=bool(spec.mesh),
            zorder=2,
        )
    )
    a = base.min(axis=(0, 1))
    b = base.max(axis=(0, 1))
    extra = 0.0
    if spec.motion and spec.scale:
        displacement = spec.motion["disp"][:-1] if frame >= 0 else spec.motion["disp"][-1:]
        extra = np.linalg.norm(displacement, axis=2).max() * spec.scale
    margin = max((b - a) * 0.024) + extra
    ax.set_xlim(a[0] - margin, b[0] + margin)
    ax.set_ylim(a[1] - margin, b[1] + margin)
    if solid:
        unit = 10 ** math.floor(math.log10((b[0] - a[0]) / 4))
        length = max(i * unit for i in (1, 2, 5) if i * unit <= (b[0] - a[0]) / 4)
        x, y = b[0], a[1] - margin * 0.6
        ax.plot([x - length, x], [y, y], color=INK, lw=1.4)
        ax.annotate(
            f"{length:g} m",
            (x - length / 2, y),
            xytext=(0, -12),
            textcoords="offset points",
            ha="center",
            color=INK,
            fontsize=9,
        )
    legend(fig, key, spec, fonts)
    return ax


def plot_pair(fig, ax, spec, fonts):
    from matplotlib.lines import Line2D

    pair = spec.pair_chart
    for i, values in enumerate(pair.series):
        color = PAIR_COLORS[i]
        style = "--" if i else "-"
        y = 0.745 - 0.23 * i
        if values is not None:
            ax.plot(
                spec.data["steps"],
                values,
                color=color,
                lw=1.7,
                ls=style,
                marker="s" if i else "o",
                ms=3,
                markevery=3,
            )
            fig.add_artist(
                Line2D([0.77, 0.815], [y, y], transform=fig.transFigure, color=color, ls=style, lw=1.7)
            )
        fig.text(
            0.825,
            y,
            "工况 " + "AB"[i],
            va="center",
            color=color,
            fontsize=11,
            fontfamily=fonts,
            weight="bold",
        )
        fig.text(
            0.77, y - 0.075, pair.labels[i], fontsize=9.5, fontfamily=fonts, color=INK, parse_math=False
        )
        cell = "无对应单元" if values is None else f"单元 #{pair.zones[i]}"
        fig.text(0.77, y - 0.13, cell, fontsize=9.5, fontfamily=fonts, color=GREY)
    ax.set_xlim(0, spec.data["steps"][-1])
    x, z = pair.point
    info = f"中剖面   /   X = {x:.4f} m    Z = {z:.4f} m"
    if pair.factors:
        a, b = pair.factors
        info += f"   /   固定折减 {a:g}" if a == b else f"   /   折减不同    A {a:g}    B {b:g}"
    else:
        info += "   /   开挖回放"
    return info


def figure(spec, dpi, frame, chart=False):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fonts = ["Times New Roman", spec.font, "DejaVu Sans"]
    fig = Figure(figsize=(9.6, 5.4), dpi=dpi, facecolor="white")
    FigureCanvasAgg(fig)
    title = spec.name if len(spec.name) <= 21 else spec.name[:20] + "…"
    if chart:
        ax = fig.add_axes([0.12, 0.15, 0.61 if spec.pair_chart else 0.68, 0.64])
        if spec.pair_chart:
            title = f"M{spec.pair_chart.number} 同坐标工况对比"
            label = spec.metric
            info = plot_pair(fig, ax, spec, fonts)
        else:
            for number, idx, v in spec.points:
                ax.plot(
                    spec.data["steps"],
                    v[:, spec.column],
                    lw=1.7,
                    marker="o",
                    ms=3,
                    markevery=3,
                    label=f"M{number + 1}",
                    color=COLORS[number % len(COLORS)],
                )
            ax.legend(
                loc="upper left",
                bbox_to_anchor=(1.01, 1),
                frameon=False,
                prop={"family": fonts, "size": 10},
            )
            label = "监测曲线"
            info = "开挖卸荷" if spec.kind == "road" else f"固定折减 {spec.stats['factor']:g}"
            info += "   /   中剖面   /   计算步 0 – 1200"
        ax.grid(lw=0.6, color="#dfe5e9")
        ax.set_xlabel("计算步", fontfamily=fonts)
        ax.set_ylabel(spec.metric, fontfamily=fonts)
    else:
        ax = plot_map(fig, spec, frame, fonts)
        scene = "中剖面"
        if spec.angle is not None:
            scene = "三维剖切" if "cut_axis" in spec.volume else "三维外表面"
        label = LAYERS[spec.layer] + "   ·   " + scene
        info = caption(spec, frame)
    fig.text(
        0.065,
        0.915,
        title + "   /   " + label,
        color=INK,
        fontsize=15,
        fontfamily=fonts,
        parse_math=False,
    )
    fig.text(0.065, 0.852, info, color=GREY, fontsize=10.5, fontfamily=fonts)
    for key, spine in ax.spines.items():
        spine.set_color("#718493")
        if key in ("top", "right"):
            spine.set_visible(False)
    ax.tick_params(labelsize=9, color=GREY, labelcolor=INK)
    for t in ax.get_xticklabels() + ax.get_yticklabels():
        t.set_fontfamily(fonts)
    return fig


def export_figure(spec, path, dpi=300, chart=False, fps=5, progress=lambda _: None):
    """Write atomically. Never feed user paths to the codec as shell input."""
    from PIL import Image

    path = Path(path)
    suffix = path.suffix.lower()
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        target = Path(work) / ("plot" + suffix)
        if suffix in (".png", ".tif", ".tiff", ".svg", ".pdf"):
            if chart and not spec.points and not spec.pair_chart:
                raise ValueError("请先添加有效测点")
            fig = figure(spec, dpi, spec.frame, chart)
            fig.savefig(target, transparent=spec.transparent, dpi=dpi)
            fig.clear()
        elif suffix in (".mp4", ".gif", ".zip"):
            if chart or spec.frame < 0:
                raise ValueError("请切换到回放再导出动画")
            frames = []
            pipe = archive = None
            try:
                if suffix == ".mp4":
                    try:
                        import imageio_ffmpeg
                    except ImportError:
                        raise ValueError("导出 MP4 需安装可选依赖 imageio-ffmpeg") from None
                    pipe = imageio_ffmpeg.write_frames(
                        str(target),
                        (1536, 864),
                        fps=fps,
                        codec="libx264",
                        quality=8,
                        output_params=["-movflags", "faststart"],
                        macro_block_size=16,
                    )
                    pipe.send(None)
                if suffix == ".zip":
                    archive = zipfile.ZipFile(target, "w")
                for j, step in enumerate(spec.data["steps"]):
                    progress(f"绘制计算步 {step}    {j + 1}/31")
                    fig = figure(spec, 100 if suffix == ".gif" else 160, j)
                    fig.canvas.draw()
                    pixels = np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()
                    fig.clear()
                    if pipe:
                        pipe.send(pixels.tobytes())
                    elif archive:
                        name = f"step_{int(step):04d}.png"
                        file = Path(work) / name
                        Image.fromarray(pixels).save(file)
                        archive.write(file, name)
                    else:
                        frames.append(Image.fromarray(pixels).quantize(colors=256))
            finally:
                if pipe:
                    pipe.close()
                if archive:
                    archive.close()
            if suffix == ".mp4":
                count, _ = imageio_ffmpeg.count_frames_and_secs(str(target))
                if count != len(spec.data["steps"]):
                    raise ValueError("MP4 编码帧数不完整")
            if frames:
                frames[0].save(
                    target,
                    save_all=True,
                    append_images=frames[1:],
                    duration=round(1000 / fps),
                    loop=0,
                    disposal=2,
                )
        else:
            raise ValueError("未知的输出格式")
        if not target.is_file() or target.stat().st_size < 100:
            raise ValueError("图件或视频编码失败，请检查输出目录")
        os.replace(target, path)
