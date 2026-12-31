"""Inspect native mesh values independently of display magnification."""

import tkinter as tk
from tkinter import ttk

import numpy as np

from .motion import STATE, arrows


FACTORS = ("原形", "自动", "1", "2", "5", "10", "20", "50", "100", "200", "500", "1000")


class Inspection:
    def setup_inspection(self):
        self.motion = None
        self.factor = tk.StringVar(value="原形")
        self.outline = tk.BooleanVar(value=True)
        self.vectors = tk.BooleanVar(value=False)
        self.readout = tk.StringVar()
        self.pin = None
        self.hits = {}
        self.cube_hits = {}
        self.dragging = False
        self.canvas.bind("<ButtonRelease-1>", self.pick_cell)
        self.canvas.bind("<Button-3>", self.context_menu)
        self.canvas.bind(
            "<Leave>", lambda _: self.show_cell(self.pin, self.pin_item) if self.mode else None
        )
        self.win.bind("<Escape>", lambda _: self.clear_pin())

    def inspector(self):
        panel = self.prop
        if self.motion is not None:
            line = tk.Frame(panel, bg="#e3e7eb")
            line.pack(fill="x")
            tk.Label(line, text="变形倍数", bg=line["bg"], fg="#203953", padx=6).pack(side="left")
            box = ttk.Combobox(
                line,
                textvariable=self.factor,
                state="readonly",
                width=14,
                values=FACTORS,
            )
            box.pack(side="right", padx=6, pady=3)
            box.bind("<<ComboboxSelected>>", lambda _: self.draw())
            line = tk.Frame(panel, bg="white")
            line.pack(fill="x")
            for label, v in (("剖面原轮廓", self.outline), ("剖面矢量", self.vectors)):
                tk.Checkbutton(line, text=label, bg="white", variable=v, command=self.draw).pack(
                    side="left"
                )
        else:
            tk.Label(
                panel,
                text="旧结果缺少节点记录，重算可看变形与应力",
                bg="white",
                fg="#935214",
                wraplength=240,
            ).pack(anchor="w")
        tk.Label(
            panel,
            text="单元查询   /   单击锁定，Esc 解除",
            anchor="w",
            bg="#ccd6df",
            fg="#21394c",
            padx=6,
            pady=4,
        ).pack(fill="x")
        tk.Label(
            panel,
            textvariable=self.readout,
            justify="left",
            anchor="w",
            font=("Microsoft YaHei UI", -13),
            bg="white",
            fg="#1c415f",
            padx=7,
            pady=4,
        ).pack(fill="x")

    @property
    def frame(self):
        return self.slider.get() if self.mode == 2 else -1

    @property
    def magnification(self):
        if not self.mode or not self.motion or self.factor.get() == "原形":
            return 0.0
        if self.factor.get() == "自动":
            auto = self.pair.auto if getattr(self, "pair", None) else self.motion["auto"]
            return auto[int(self.mode == 2)]
        return float(self.factor.get())

    def overlay_section(self):
        if not self.motion:
            return
        c = self.canvas
        ref = np.array([self.ox, self.oy])
        scale = np.array([self.scale, -self.scale])
        if self.outline.get() and self.magnification:
            for a, b in self.motion["outline"] * scale + ref:
                c.create_line(*a, *b, fill=self.ink, dash=(4, 3))
        if self.vectors.get():
            points, delta = arrows(self.data, self.motion, self.frame, self.magnification or 1)
            for xy, d in zip(ref + points * scale, delta * scale):
                if np.linalg.norm(d) > 4.5:
                    c.create_line(
                        *xy, *(xy + d), fill="#24344a", width=1.4, arrow="last", arrowshape=(5, 6, 2)
                    )

    def hit_cell(self, x, y):
        if not self.mode or y < 27:
            return None, None
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):
            if item in self.cube_hits:
                return None, None
            slot = self.face_at(item, x, y)
            if slot in self.hits:
                return self.hits[slot], slot
        return None, None

    def clear_pin(self):
        if self.draw_line is not None or self.line_drag is not None:
            self.draw_line = self.line_drag = None
            self.status.configure(text="已取消绘制")
            self.draw()
            return
        self.pin = self.pin_item = None
        self.show_cell(None, None)

    def pick_cell(self, e):
        if self.geology_release(e):
            return
        if not self.busy and not self.dragging:
            for key in reversed(self.canvas.find_overlapping(e.x, e.y, e.x, e.y)):
                if key in self.cube_hits:
                    self.change_view(self.cube_hits[key])
                    return
        if not self.mode or self.busy or self.picking or self.dragging:
            return
        i, item = self.hit_cell(e.x, e.y)
        self.pin, self.pin_item = (None, None) if i == self.pin else (i, item)
        self.show_cell(self.pin, self.pin_item)

    def show_cell(self, i, item):
        self.canvas.delete("highlight")
        if i is None or not self.mode:
            self.readout.set("悬停查看面中心坐标和单元结果")
            return
        if item is not None:
            points = self.face_coords(item)
            if points:
                self.canvas.create_polygon(
                    points, fill="", outline="#ff9929", width=2, tags="highlight"
                )
        fields = self.volume if self.angle is not None else self.data
        t = self.frame
        row = fields["final"][i] if t < 0 else fields["values"][t, i]
        lines = []
        if self.motion is not None:
            x, y, z = fields["centers"][i]
            lines.extend(
                [
                    f"单元 {fields['ids'][i]}   ·   {STATE[int(row[2])]}"
                    + ("  ·  剖切面" if i >= fields.get("cap_start", len(fields["ids"])) else "")
                    + ("    锁定" if self.pin is not None else ""),
                    f"原坐标  {x:.3f}, {y:.3f}, {z:.3f} m",
                ]
            )
            nodes = fields["nodes"][i]
            if "counts" in fields:
                nodes = nodes[: fields["counts"][i]]
            ux, _, uz = fields.get("point_disp", self.motion["disp"])[t, nodes].mean(0) * 1000
            lines.append(f"X / Z    {ux:.5g} / {uz:.5g} mm")
            lines.append(f"竖向应力    {fields['stress'][t, i]:.5g} MPa")
        else:
            lines.append(f"显示面 {i + 1}   ·   {STATE[int(row[2])]}")
            lines.append(f"竖向位移    {row[3]:.5g} mm")
        lines.append(f"总位移        {row[0]:.5g} mm")
        lines.append(f"剪应变增量  {row[1]:.5g}")
        if "material" in fields:
            layer = self.strata[fields["material"][i]]
            lines.insert(1, layer["name"] + "   ·   " + layer.get("law", "Mohr-Coulomb"))
        self.readout.set("\n".join(lines))

    def context_menu(self, e):
        if self.draw_line is not None:
            self.finish_line()
            return
        if self.busy:
            return
        menu = tk.Menu(self.canvas, tearoff=False)
        layer = self.layer_at(e.x, e.y)
        if layer is not None and not self.picking:
            self.layer_commands(menu, layer)
            menu.add_separator()
        elif self.hidden_layers and not self.mode:
            menu.add_command(label="全部显示", command=lambda: self.layer_action("all"))
        idx, item = self.hit_cell(e.x, e.y)
        if idx is not None:

            def lock():
                self.pin, self.pin_item = idx, item
                self.show_cell(idx, item)

            menu.add_command(label="锁定单元读数", command=lock)
            if self.angle is None:

                def add():
                    if not self.picking:
                        self.toggle_points()
                    self.add_point(self.data["xy"][idx].mean(axis=0).tolist())

                menu.add_command(label="在此添加测点", command=add)
        if self.pin is not None:
            menu.add_command(label="解除锁定", command=self.clear_pin)
        menu.add_command(label="适合窗口", command=self.fit)
        menu.add_checkbutton(label="单元边线", variable=self.mesh, command=self.draw)
        menu.add_command(label="显示与色阶…", command=self.appearance)
        if self.mode:
            menu.add_command(label="科研出图…", command=self.export_dialog)
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.destroy()
