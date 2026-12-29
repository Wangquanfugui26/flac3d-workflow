"""Reproducible study graphics. Uses Agg figures without a Tk event loop."""

from pathlib import Path
from tempfile import TemporaryDirectory

from .core.study import PARAMETERS

INK = "#16364a"
GREY = "#506979"
TEAL = "#007b77"
COLORS = ["#1466ae", "#cd581f", "#007b77", "#8357a5", "#93680c"]


def interpretation(result):
    d = result["design"]
    base = [c for c in result["cases"] if c["key"] == "base"]
    worst = result["worst"]
    order = " > ".join(PARAMETERS[k][2] for k in result["ranks"][-1]["order"])
    return [
        "基准 Fs    " + "  →  ".join(f"{c['fs']:.5f}" for c in base),
        f"网格判据 {result['status']}    /    容差 {d['tolerance']:g}%    /    最大变化上界 {worst['hi']:.2f}%    ·    {worst['label']}   M{worst['mesh'] - 1} → M{worst['mesh']}",
        f"细网格 |S| 点估计    {order}    /    {result['order']}",
    ]


def plot(result):
    from matplotlib.figure import Figure
    from matplotlib.font_manager import fontManager

    families = {f.name for f in fontManager.ttflist}
    font = next(
        (
            name
            for name in ("Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "PingFang SC")
            if name in families
        ),
        "DejaVu Sans",
    )
    fig = Figure(figsize=(12.8, 7.1), facecolor="white")

    def label(x, y, s, size=11, color=INK, weight="normal", align="left"):
        fig.text(
            x,
            y,
            s,
            fontsize=size,
            color=color,
            fontfamily=font,
            fontweight=weight,
            ha=align,
            parse_math=False,
        )

    d = result["design"]
    lines = interpretation(result)
    title = str(d["params"].get("name", "边坡"))[:22].replace("$", "＄").replace("\n", " ")
    label(0.052, 0.928, "边坡安全系数   /   网格与参数敏感性", 18, weight="bold")
    label(0.95, 0.93, f"{len(result['cases'])} 工况     ·     FLAC3D 7", 12, TEAL, "bold", "right")
    label(
        0.052,
        0.87,
        f"{title}      /      {result['target'].replace('$', '＄')}      /      {result['axis']}      /      单因素扰动 ±{d['percent']:g}%      /      搜索分辨率 {d['resolution']:g}",
        10,
        GREY,
    )
    for i, text in enumerate(["安全系数 Fs", "归一化敏感系数 S"]):
        label(0.052 + i * 0.492, 0.791, text, 13, weight="bold")
    base = [r for r in result["cases"] if not r["sign"]]
    ticks = [f"M{t['mesh']}   {t['zones']:,}" for t in base]
    axes = [fig.add_axes([x, 0.325, 0.392, 0.415]) for x in [0.09, 0.58]]
    for ax in axes:
        ax.set_xlim(0.78, 3.22)
        ax.set_xticks([1, 2, 3])
        ax.set_xticklabels(ticks)
        ax.grid(axis="y", color="#dde5e9", linewidth=0.7)
        ax.set_axisbelow(True)
        for spine in ax.spines.values():
            spine.set_color("#cfdae2")
        ax.tick_params(colors=GREY, length=0, pad=7, labelsize=9)
    axes[0].set_xlabel("网格档位与总单元数", fontfamily=font, color=GREY, labelpad=8, fontsize=10)
    axes[1].set_xlabel("网格档位与总单元数", fontfamily=font, color=GREY, labelpad=8, fontsize=10)

    def series(ax, records, key, color, style, tag):
        vals = [r[key] for r in records]
        err = [[max(0, r[key] - r["lo"]) for r in records], [max(0, r["hi"] - r[key]) for r in records]]
        ax.errorbar(
            [1, 2, 3],
            vals,
            yerr=err,
            color=color,
            linestyle=style,
            marker="o",
            ms=4,
            capsize=4,
            elinewidth=1.3,
            lw=1.75,
            label=tag,
        )

    series(axes[0], base, "fs", INK, "-", "Base")
    for k, color in zip(d["keys"], COLORS):
        symbol = PARAMETERS[k][2]
        for sign, style, tag in [(-1, "--", "−"), (1, "-", "+")]:
            cases = [r for r in result["cases"] if r["key"] == k and r["sign"] == sign]
            series(axes[0], cases, "fs", color, style, symbol + tag)
        series(axes[1], [r for r in result["effects"] if r["key"] == k], "value", color, "-", symbol)
    for ax in axes:
        ax.margins(y=0.24 if len(d["keys"]) > 2 else 0.19)
        ax.legend(
            loc="lower right",
            ncol=6,
            fontsize=8,
            framealpha=0.94,
            edgecolor="#e1e9ed",
            handlelength=1.6,
            columnspacing=0.8,
        )
    label(0.052, 0.19, lines[0], 11, weight="bold")
    label(0.544, 0.19, lines[2], 11, TEAL, "bold")
    label(0.052, 0.13, lines[1], 11, TEAL if result["status"] == "通过" else "#aa411a", "bold")
    label(
        0.052,
        0.06,
        "误差棒为强度折减搜索区间及其传播范围。仅检验给定方向与参数范围，未验证边界独立性，不能据此判断现场安全。",
        9,
        GREY,
    )
    return fig


def markdown(result):
    d = result["design"]
    name = result["target"].replace("|", "／").replace("<", "‹").replace(">", "›")
    notes = [
        "# 边坡安全系数对照试验",
        "",
        f"{name} · {result['axis']} · 各参数单独扰动 ±{d['percent']:g}% · 搜索分辨率 {d['resolution']:g}",
        "",
    ]
    notes += ["- " + s for s in interpretation(result)]
    notes += [
        "",
        "![网格和敏感性](comparison.png)",
        "",
        "## 参数敏感性",
        "",
        "|网格|参数|S|下界|上界|方向|按绝对值的点估计排序|",
        "|---|---|---:|---:|---:|---|---:|",
    ]
    for e in result["effects"]:
        notes.append(
            f"|M{e['mesh']}|{PARAMETERS[e['key']][0]}|{e['value']:.4f}|{e['lo']:.4f}|{e['hi']:.4f}|{e['direction']}|{e['rank']}|"
        )
    notes += [
        "",
        "## 同一参数的 S 随网格变化的幅度",
        "",
        "|参数|三档 S 极差|极差下界|极差上界|",
        "|---|---:|---:|---:|",
    ]
    for e in result["drift"]:
        notes.append(f"|{PARAMETERS[e['key']][0]}|{e['spread']:.4f}|{e['lo']:.4f}|{e['hi']:.4f}|")
    notes += [
        "",
        "极差为三档 S 点估计的最大值减最小值。下界为零时，当前搜索区间不足以区分三档的敏感系数。",
    ]
    notes += [
        "",
        "## 各工况网格变化",
        "",
        "|工况|前后网格|相对变化|下界|上界|判定|",
        "|---|---|---:|---:|---:|---|",
    ]
    for e in result["steps"]:
        notes.append(
            f"|{e['label']}|M{e['mesh'] - 1} → M{e['mesh']}|{e['change']:.3f}%|{e['lo']:.3f}%|{e['hi']:.3f}%|{e['state']}|"
        )
    notes += [
        "",
        "## 原始计算",
        "",
        "|工况|X × Y × Z|输入值|Fs|稳定端|失稳端|重力不平衡比|",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for c in result["cases"]:
        v = f"{c['value']:g} {PARAMETERS[c['key']][1]}" if c["sign"] else "基准"
        notes.append(
            f"|{c['name']}|{' × '.join(map(str, c['shape']))}|{v}|{c['fs']:.5f}|{c['lo']:.5f}|{c['hi']:.5f}|{c['gravity_ratio']:.3g}|"
        )
    notes += [
        "",
        "## 计算和限制",
        "",
        "- 各档重新平衡并执行 FLAC3D 原生强度折减。每个工况只改一个输入，内摩擦角按度数扰动。未估计参数交互或材料随机性。",
        "- 设 p 为相对扰动幅度，S = (Fs₊ − Fs₋) / (2 p Fs₀)。用同档基准归一化，按 |S| 排序。区间跨零时不能确认方向，绝对值区间重叠时不确认先后。",
        "- 网格变化率 = |Fs新 / Fs前 − 1| × 100%。将各次搜索的稳定端和失稳端组合，取保守范围。它不包含网格误差，也不具有统计置信含义。",
        "- 每一工况的两次加密均须变化上界不超过容差。下界超过容差即超限，其余跨阈值的情况待辨别。总判定优先报告超限，其次待辨别。",
        "- 判据只描述本组网格下的 Fs 变化。排序一致也不能直接说明数值已经收敛。尚需复核局部化形态、计算域和其他加密方向。仅用作研究练习。",
        "- study.json 保存设计，每个工况目录的 project.json 可在工作台打开，原始求解记录见 gravity/solver.log 和 solver.log。",
    ]
    return "\n".join(notes) + "\n"


def export_report(path, result):
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = plot(result)
    FigureCanvasAgg(fig)
    with TemporaryDirectory(dir=path) as tmp:
        tmp = Path(tmp)
        for ext in ("png", "pdf"):
            fig.savefig(tmp / ("comparison." + ext), dpi=160)
        (tmp / "report.md").write_text(markdown(result), encoding="utf8")
        for file in tmp.iterdir():
            file.replace(path / file.name)
    fig.clear()
