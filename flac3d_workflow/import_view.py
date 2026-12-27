"""Interactive section selection and manual raster calibration."""

import math
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageOps, ImageTk

from .profiles import coordinates, dxf_lines, points, read_csv


def traced(clicks, distance):
    if len(clicks) < 4:
        raise ValueError("先点标尺两端，再沿地表点击至少两个折点")
    length = math.dist(*clicks[:2])
    if length < 5 or not 0 < float(distance) < 1e6:
        raise ValueError("请检查标尺距离和标定点")
    scale = float(distance) / length
    x0, y0 = clicks[2]
    return coordinates(
        points(coordinates([((x - x0) * scale, (y0 - y) * scale) for x, y in clicks[2:]]))
    )


class SectionPicker:
    def __init__(self, parent, path):
        self.path = path
        self.text = None
        self.index = 0
        self.clicks = []
        self.cad = path.suffix.lower() == ".dxf"
        if self.cad:
            self.lines, unit = dxf_lines(path)
        else:
            with Image.open(path) as src:
                if src.width * src.height > 40000000:
                    raise ValueError("图片太大，请先裁剪至剖面区域")
                self.image = ImageOps.exif_transpose(src).convert("RGB")
        top = self.top = tk.Toplevel(parent, bg="#f2f5f7")
        top.title("选择地表折线" if self.cad else "标定比例与描绘地表")
        top.geometry(
            f"{min(1100, parent.winfo_screenwidth() - 80)}x{min(790, parent.winfo_screenheight() - 100)}"
        )
        top.transient(parent)
        top.grab_set()
        top.minsize(740, 460)
        line = tk.Frame(top, bg="white")
        line.pack(fill="x")
        self.number = tk.StringVar(value=str(unit) if self.cad and unit else "")
        if self.cad:
            selector = ttk.Combobox(line, state="readonly", width=34, values=[x[0] for x in self.lines])
            selector.current(0)
            selector.pack(side="left", padx=16)
            selector.bind("<<ComboboxSelected>>", lambda _: self.choose(selector.current()))
        else:
            self.action(line, "撤销上一点", self.undo).pack(side="right", padx=12)
            self.action(line, "重新标定", self.reset).pack(side="right")
        tk.Label(
            line,
            text="每图纸单位对应米数" if self.cad else "标尺实际长度 (m)",
            bg="white",
            font=("Microsoft YaHei UI", -14),
        ).pack(side="left", padx=12, pady=16)
        tk.Entry(
            line,
            textvariable=self.number,
            width=10,
            font=("Segoe UI", -16),
            bg="#ebf0f5",
            bd=3,
            relief="flat",
        ).pack(side="left")
        self.action(top, "确认轮廓，进入几何检查   →", self.accept).pack(side="bottom", pady=12)
        self.hint = tk.Label(top, bg=top["bg"], fg="#116657", font=("Microsoft YaHei UI", -15, "bold"))
        self.hint.pack(pady=10)
        self.canvas = tk.Canvas(top, bg="white", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True, padx=16)
        self.canvas.bind("<Configure>", self.draw)
        if not self.cad:
            self.canvas.bind("<Button-1>", self.click)

    def action(self, parent, text, fn):
        return tk.Button(
            parent,
            text=text,
            command=fn,
            bg="#00685b",
            fg="white",
            relief="flat",
            bd=0,
            font=("Microsoft YaHei UI", -14, "bold"),
            padx=14,
            pady=9,
            cursor="hand2",
        )

    def choose(self, index):
        self.index = index
        self.draw()

    def undo(self):
        if self.clicks:
            self.clicks.pop()
        self.draw()

    def reset(self):
        self.clicks.clear()
        self.draw()

    def click(self, event):
        x, y = (event.x - self.x) / self.s, (event.y - self.y) / self.s
        if 0 <= x <= self.image.width and 0 <= y <= self.image.height:
            self.clicks.append((x, y))
            self.draw()

    def draw(self, event=None):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < 60:
            return
        c.delete("all")
        if self.cad:
            rows = self.lines[self.index][1]
            xs, ys = zip(*rows)
            scale = min(
                (w - 60) / max(1e-9, max(xs) - min(xs)), (h - 60) / max(1e-9, max(ys) - min(ys))
            )
            line = [(30 + (x - min(xs)) * scale, h - 30 - (y - min(ys)) * scale) for x, y in rows]
            self.hint.configure(text="选择一条开放的地表折线，确认单位换算。图纸 XY 对应剖面 XZ。")
            c.create_line(line, fill="#097468", width=3)
        else:
            self.s = min(w / self.image.width, h / self.image.height)
            a, b = max(1, int(self.s * self.image.width)), max(1, int(self.s * self.image.height))
            self.x, self.y = (w - a) / 2, (h - b) / 2
            if event or not hasattr(self, "photo"):
                self.photo = ImageTk.PhotoImage(self.image.resize((a, b), Image.Resampling.LANCZOS))
            c.create_image(self.x, self.y, anchor="nw", image=self.photo)
            line = [(self.x + x * self.s, self.y + y * self.s) for x, y in self.clicks]
            if len(line) >= 2:
                c.create_line(line[:2], fill="#ee6d23", width=3)
            if len(line) >= 4:
                c.create_line(line[2:], fill="#0a9f83", width=3)
            self.hint.configure(
                text="① 点击已知长度的两个端点，填写实际长度。请使用横纵等比例图。"
                if len(line) < 2
                else f"② 从左到右点击地表折点，已选 {len(line) - 2} 点。仅描地表，不要闭合。"
            )
        for i, (x, y) in enumerate(line):
            c.create_oval(
                x - 4,
                y - 4,
                x + 4,
                y + 4,
                fill="#ee6d23" if not self.cad and i < 2 else "#007463",
                outline="white",
            )

    def accept(self):
        try:
            factor = float(self.number.get())
            if not 0 < factor < 1e6:
                raise ValueError("请填写有效的正数比例")
            if self.cad:
                scaled = [(x * factor, y * factor) for x, y in self.lines[self.index][1]]
                self.text = coordinates(points(coordinates(scaled)))
            else:
                self.text = traced(self.clicks, factor)
            self.top.destroy()
        except ValueError as exc:
            self.hint.configure(
                text=str(exc) if self.number.get() else "请先输入比例或标尺长度", fg="#b44920"
            )


def import_surface(parent, path):
    if path.suffix.lower() in (".csv", ".txt"):
        return read_csv(path)
    picker = SectionPicker(parent, path)
    parent.wait_window(picker.top)
    return picker.text
