"""Interactive mesh matrix and links to adjacent refinement checks."""

import tkinter as tk
from tkinter import ttk

from .core.study import PARAMETERS

INK = "#1a364c"
MUTED = "#53697b"
ACCENT = "#006c68"
WARN = "#a63b1e"
FONT = "Microsoft YaHei UI"


class Matrix:
    def __init__(self, notebook):
        self.frame = tk.Frame(notebook, bg="white")
        notebook.add(self.frame, text="  联合网格  ", state="hidden")
        top = tk.Frame(self.frame, bg="#e5edf2")
        top.pack(fill="x")
        tk.Label(top, text="着色", bg=top["bg"], fg=INK, font=(FONT, -13)).pack(side="left", padx=8)
        self.what = ttk.Combobox(top, state="readonly", width=22)
        self.what.pack(side="left", pady=6)
        self.what.bind("<<ComboboxSelected>>", self.draw)
        self.range = tk.Label(top, bg=top["bg"], fg=MUTED, font=(FONT, -13))
        self.range.pack(side="left", padx=12)
        self.canvas = tk.Canvas(self.frame, bg="white", highlightthickness=0, takefocus=True)
        self.canvas.pack(expand=True, fill="both")
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Key>", self.move)
        self.result = None
        self.boxes = []

    def show(self, result):
        self.result = result
        self.keys = result["design"]["keys"]
        self.what.configure(values=["基准安全系数  Fs"] + [PARAMETERS[k][0] + "  S" for k in self.keys])
        self.what.current(0)
        self.x = self.z = 3
        self.draw()

    def move(self, event):
        if not self.result:
            return
        dx, dz = {"Up": (0, 1), "Down": (0, -1), "Left": (-1, 0), "Right": (1, 0)}.get(
            event.keysym, (0, 0)
        )
        self.x = min(3, max(1, self.x + dx))
        self.z = min(3, max(1, self.z + dz))
        self.draw()

    def click(self, event):
        if not self.result:
            return
        self.canvas.focus_set()
        for x, z, x0, y0, x1, y1 in self.boxes:
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                self.x, self.z = x, z
                self.draw()
                break

    def draw(self, event=None):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if not self.result or min(w, h) < 100:
            return
        c.delete("all")
        cells = self.result["cells"]
        k = self.what.current()

        def metric(cell):
            if not k:
                return cell["base"]["fs"]
            return next(e["value"] for e in cell["effects"] if e["key"] == self.keys[k - 1])

        values = [metric(cell) for cell in cells.values()]
        lo, hi = min(values), max(values)
        self.range.config(text=f"浅 → 深     {lo:.5f}  –  {hi:.5f}          单击网格或按方向键查看明细")

        def text(x, y, s, size=13, color=INK, bold=False, anchor="w"):
            c.create_text(
                x,
                y,
                text=s,
                font=(FONT, -size, "bold" if bold else "normal"),
                fill=color,
                anchor=anchor,
            )

        right = w - 286
        dx, dy = (right - 87) / 3, (h - 92) / 3
        self.boxes = []
        text(16, 23, "目标层行数  ↑", 13, MUTED, True)
        text(right - 22, 23, "水平列数  →", 13, MUTED, True, "e")
        for i in (1, 2, 3):
            text(
                33,
                46 + (3.5 - i) * dy,
                f"Z{i}\n{cells[f'X1Z{i}']['rows']} 行",
                13,
                MUTED,
                False,
                "center",
            )
            text(
                66 + (i - 0.5) * dx,
                h - 23,
                f"X{i}   {cells[f'X{i}Z1']['base']['shape'][0]} 列",
                13,
                MUTED,
                False,
                "center",
            )
        for name, cell in cells.items():
            x, z = cell["x"], cell["z"]
            left, top = 66 + (x - 1) * dx, 46 + (3 - z) * dy
            box = left + 3, top + 3, left + dx - 3, top + dy - 3
            self.boxes.append((x, z, *box))
            v = metric(cell)
            t = (v - lo) / (hi - lo) if hi != lo else 0.5
            fill = "#" + "".join(
                f"{round(a + (b - a) * t):02x}" for a, b in zip((230, 245, 244), (0, 83, 102))
            )
            fg = "white" if t > 0.6 else "#0c2c3b"
            c.create_rectangle(*box, fill=fill, outline="")
            if x == self.x and z == self.z:
                c.create_rectangle(*box, outline="#cb610b", width=3)
            mid = top + dy / 2
            text(left + dx / 2, mid - 9, f"{v:.5f}", 18 if dx > 120 else 15, fg, True, "center")
            text(left + dx / 2, mid + 15, f"{cell['base']['zones']:,} 单元", 12, fg, False, "center")
        name = f"X{self.x}Z{self.z}"
        cell = cells[name]
        b = cell["base"]
        c.create_line(right, 14, right, h - 14, fill="#d7e1e8")
        x = right + 16
        text(x, 26, name, 17, INK, True)
        text(w - 18, 26, " × ".join(map(str, b["shape"])), 14, MUTED, False, "e")
        text(x, 62, f"Fs   {b['fs']:.5f}", 17, ACCENT, True)
        text(x, 88, f"稳定端 {b['lo']:.5f}     失稳端 {b['hi']:.5f}", 12, MUTED)
        text(x, 125, "敏感系数 S   /   搜索区间传播", 13, INK, True)
        step = min(27, (h - 220) / (len(cell["effects"]) + 2))
        y = 128
        for e in cell["effects"]:
            y += step
            text(x, y, PARAMETERS[e["key"]][2], 13, ACCENT, True)
            text(x + 32, y, f"{e['value']:+.4f}     [{e['lo']:+.4f}, {e['hi']:+.4f}]", 12)
        y += 36
        text(x, y, "加密到此网格   /   最不利变化上界", 13, INK, True)
        for axis in ("X", "Z"):
            y += step
            steps = [
                e
                for s in self.result["sweeps"]
                if s["axis"] == axis
                for e in s["steps"]
                if e["end"] == name
            ]
            if not steps:
                text(x, y, axis + "    无前一档", 12, MUTED)
            else:
                worst = max(steps, key=lambda item: item["hi"])
                text(x, y, f"{axis}    {worst['label']}", 12)
                text(
                    w - 18,
                    y,
                    f"≤ {worst['hi']:.3f}%",
                    13,
                    ACCENT if worst["hi"] <= self.result["design"]["tolerance"] else WARN,
                    True,
                    "e",
                )
        text(x, h - 22, "各扰动的完整区间见“网格检查”", 12, MUTED)
