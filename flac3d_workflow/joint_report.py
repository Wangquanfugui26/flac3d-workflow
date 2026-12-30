"""Export the full set of independently varied X and Z grids."""

from pathlib import Path
from tempfile import TemporaryDirectory
from .core.study import PARAMETERS
from .study import save_table


def plot(result):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    import numpy as np

    cells = result["cells"]
    keys = result["design"]["keys"]
    count = 1 + len(keys)
    rows = 1 if count <= 3 else 2
    cols = (count + rows - 1) // rows
    fig = Figure(figsize=(4.4 * cols, 4.60 * rows + 0.95), layout="constrained")
    fig.get_layout_engine().set(h_pad=0.145, w_pad=0.12)
    FigureCanvasAgg(fig)
    fig.suptitle("Mesh sensitivity   /   FLAC3D strength reduction", fontsize=16, color="#16364a")
    for i, key in enumerate(["base", *keys]):
        ax = fig.add_subplot(rows, cols, i + 1)

        def metric(c):
            if not i:
                return c["base"]["fs"]
            return next(e["value"] for e in c["effects"] if e["key"] == key)

        values = np.array([[metric(cells[f"X{x}Z{z}"]) for x in range(1, 4)] for z in range(1, 4)])
        im = ax.imshow(values, origin="lower", cmap="GnBu", interpolation="nearest")
        ax.set_title("Baseline Fs" if not i else "Normalized S  /  " + key, fontsize=12, pad=12)
        ax.set_xticks(range(3), [cells[f"X{x}Z1"]["base"]["shape"][0] for x in range(1, 4)])
        ax.set_yticks(range(3), result["design"]["rows"])
        ax.set_xlabel("Horizontal columns")
        ax.set_ylabel("Rows in target layer")
        for (z, x), v in np.ndenumerate(values):
            ax.text(
                x,
                z,
                f"{v:.5f}",
                ha="center",
                va="center",
                color="white" if im.norm(v) > 0.66 else "#122d41",
                fontsize=12,
            )
    fig.supxlabel(
        "Independent color range per panel. See mesh.csv for the bracket checks.", fontsize=10
    )
    return fig


def report(result):
    d = result["design"]
    steps = [e for sweep in result["sweeps"] for e in sweep["steps"]]
    counts = "，".join(
        f"{sum(e['state'] == s for e in steps)} 项{s}" for s in ("通过", "待辨别", "超限")
    )
    lines = [
        "# 联合网格与局部敏感性",
        "",
        f"目标层 {d['layer'] + 1}，扰动 ±{d['percent']:g}%，搜索分辨率 {d['resolution']:g}，相邻变化容差 {d['tolerance']:g}%。",
        "",
        f"共 {len(result['cases'])} 个工况。相邻对照中{counts}。加密到 X3Z3 的两条路径{result['corner_status']}，变化上界最大为 {result['worst_corner']:.3f}%。九组敏感性{result['order']}。",
        "",
        "![联合网格](comparison.png)",
        "",
        "|网格|水平列数|目标层行数|总单元数|基准 Fs|稳定端|失稳端|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, cell in result["cells"].items():
        b = cell["base"]
        lines.append(
            f"|{name}|{b['shape'][0]}|{cell['rows']}|{b['zones']}|{b['fs']:.5f}|{b['lo']:.5f}|{b['hi']:.5f}|"
        )
    lines += [
        "",
        "## 固定另一方向后逐档加密",
        "",
        "|方向|固定档位|全部工况判定|最大变化上界|对应步骤|工况|",
        "|---|---|---|---:|---|---|",
    ]
    for s in result["sweeps"]:
        other = "Z" if s["axis"] == "X" else "X"
        e = max(s["steps"], key=lambda r: r["hi"])
        lines.append(
            f"|{s['axis']}|{other}{s['fixed']}|{s['status']}|{e['hi']:.3f}%|{e['start']} → {e['end']}|{e['label']}|"
        )
    lines += [
        "",
        "## 判读和复算",
        "",
        "- X 和 Z 分别表示水平列数、目标层行数的三个档位。Y 和其他地层行数保持不变。只比较相邻档位，同一次对照只改变一个方向。",
        "- 各工况独立平衡并折减。相邻变化为 |Fs新 / Fs前 − 1| × 100%。用两次搜索区间估计变化范围。上界不超过容差为通过，下界超过容差为超限，其他情况待辨别。",
        "- 两条末步路径指 X2Z3 → X3Z3 和 X3Z2 → X3Z3，涵盖基准与所有扰动。单独通过这两步仍需核查其他对照、局部化形态和边界效应。",
        "- 取 p 为相对扰动幅度，S = (Fs₊ − Fs₋) / (2 p Fs₀)。按同档 |S| 排序，区间重叠时不确认先后。每张子图独立着色。区间仅反映强度折减搜索精度。",
        "- joint.json 保存方案。cases.csv 给出输入、单元数和 Fs，mesh.csv 列出逐项判定，sensitivity.csv 给出 S 及其区间。可用“打开研究”从原始日志复核。仅供研究练习。",
    ]
    return "\n".join(lines) + "\n"


def export_joint(path, result):
    fig = plot(result)
    with TemporaryDirectory(dir=path) as tmp:
        tmp = Path(tmp)
        save_table(
            tmp / "mesh.csv",
            [["axis", "from", "to", "case", "change_pct", "min_pct", "max_pct", "status"]]
            + [
                [s["axis"], e["start"], e["end"], e["name"], e["change"], e["lo"], e["hi"], e["state"]]
                for s in result["sweeps"]
                for e in s["steps"]
            ],
        )
        save_table(
            tmp / "sensitivity.csv",
            [["grid", "parameter", "symbol", "S", "lower", "upper", "abs_rank_point", "direction"]]
            + [
                [
                    name,
                    e["key"],
                    PARAMETERS[e["key"]][2],
                    e["value"],
                    e["lo"],
                    e["hi"],
                    e["rank"],
                    e["direction"],
                ]
                for name, c in result["cells"].items()
                for e in c["effects"]
            ],
        )
        for ext in ("png", "pdf"):
            fig.savefig(tmp / ("comparison." + ext), dpi=160)
        (tmp / "report.md").write_text(report(result), encoding="utf8")
        for file in tmp.iterdir():
            file.replace(path / file.name)
    fig.clear()
