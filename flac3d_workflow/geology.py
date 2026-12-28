"""Native XZ stratigraphy editor. Persist only values in display units."""

from copy import deepcopy
import json
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

import numpy as np

from .cases import geometry, CASES
from .core.grid import preview
from .core.strata import BOUNDS, COLORS, LAWS, checked_line, elevation, material, plan_for
from .examples import layered_case, stratum
from .monitor import locate
from .profiles import dxf_lines, points as surface_points


def split_layers(raw, lines):
    """Insert interfaces bottom up. Material above a cut is retained on both sides."""
    items = deepcopy(raw.get("strata", [])) or [stratum(raw, "原岩", 0)]
    last = 0
    for points in lines:
        line = checked_line(points)
        last = sum(elevation(l["roof"], 0) < elevation(line, 0) for l in items[:-1])
        name = next(f"地层 {i}" for i in range(1, 14) if all(t["name"] != f"地层 {i}" for t in items))
        items.insert(
            last,
            dict(
                items[last],
                name=name,
                roof=[list(q) for q in line],
                color=COLORS[len(items) % len(COLORS)],
            ),
        )
        if len(items) > 12:
            raise ValueError("最多支持 12 层")
    return items, last


def read_strata(path, raw, motion, data, volume):
    if not raw.get("strata"):
        return
    if motion is None or volume is None:
        raise ValueError("缺少分层结果的单元索引")
    with np.load(path / "strata.npz", allow_pickle=False) as src:
        labels = src["labels"]
        if (
            not np.array_equal(src["zones"], motion["zone_ids"])
            or labels.shape != src["zones"].shape
            or labels.dtype.kind not in "iu"
            or set(labels.tolist()) != set(range(len(raw["strata"])))
        ):
            raise ValueError("材料分区索引不匹配")
        for key, fields in (("section", data), ("surface", volume)):
            fields["material"] = labels[motion[key + "_zones"]]


class Geology:
    def init_layers(self, raw):
        self.strata = deepcopy(raw.get("strata", []))
        self.fit_layers = raw.get("fit_layers", False)
        self.active_stratum = 0
        self.plan = self.draw_line = self.line_drag = None
        self.undo_layers, self.redo_layers = [], []

    def layer_example(self, key):
        if self.leave():
            kind, raw = layered_case(key)
            self.form(kind, raw=raw)
            self.focus_node("rock")
            self.active_stratum = 1

    def update_layers(self, items, index=0, fit=None, record=True):
        if self.busy:
            return False
        fit = self.fit_layers if fit is None else fit
        raw = dict(self.raw(), strata=items, fit_layers=fit)
        plan_for(geometry(self.kind, raw), raw)
        if record:
            self.undo_layers.append((self.strata, self.active_stratum, self.fit_layers))
            del self.undo_layers[:-40]
            self.redo_layers.clear()
        self.draw_line = self.line_drag = None
        self.strata, self.active_stratum, self.fit_layers = deepcopy(items), index, fit
        self.changed()
        self.editor("rock")
        return True

    def layer_history(self, redo=False):
        src, dst = self.undo_layers, self.redo_layers
        if redo:
            src, dst = dst, src
        if not src or self.busy or self.selected != "rock" or self.win.grab_current() is not None:
            return
        current = self.strata, self.active_stratum, self.fit_layers
        try:
            self.update_layers(*src[-1], record=False)
            src.pop()
            dst.append(current)
        except ValueError as e:
            self.status.configure(text=str(e), fg="#ad3220")

    def layer_panel(self):
        panel = self.prop

        def actions(*commands):
            line = tk.Frame(panel, bg="white")
            line.pack(fill="x", pady=1)
            for text, cmd in commands:
                tk.Button(
                    line,
                    text=text,
                    command=cmd,
                    bg="#e6edf3",
                    fg="#193951",
                    font=("Microsoft YaHei UI", -13),
                    bd=0,
                    pady=4,
                ).pack(side="left", fill="x", expand=True, padx=1)

        actions(("绘制分界线", self.start_line), ("导入 DXF", self.import_lines))
        if not self.strata:
            actions(
                ("材料库与分层设置…", lambda: self.edit_stratum(True)),
                ("撤销", self.layer_history),
                ("重做", lambda: self.layer_history(True)),
            )
            return
        tree = ttk.Treeview(
            panel, columns=("rows",), height=min(6, len(self.strata)), selectmode="browse"
        )
        tree.heading("#0", text="岩层  /  从上到下", anchor="w")
        tree.heading("rows", text="行数" if self.fit_layers else "顶界")
        tree.column("#0", width=140, minwidth=76)
        tree.column("rows", width=50, anchor="center", stretch=False)
        bar = ttk.Scrollbar(panel, command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        if len(self.strata) > 6:
            bar.pack(side="right", fill="y")
        tree.pack(fill="x", pady=3)
        tree.icons = []
        for i in reversed(range(len(self.strata))):
            item = self.strata[i]
            im = tk.PhotoImage(width=13, height=13)
            im.put(item["color"], to=(0, 0, 13, 13))
            tree.icons.append(im)
            roof = item.get("roof")
            tree.insert(
                "",
                "end",
                iid=str(i),
                text="  " + item["name"],
                image=im,
                values=(
                    item.get("rows", 4) if self.fit_layers else f"{len(roof)} 点" if roof else "地表",
                ),
            )
        tree.selection_set(str(self.active_stratum))
        tree.see(str(self.active_stratum))
        actions(
            ("编辑参数", self.edit_stratum),
            ("合并", self.merge_layer),
            ("撤销", self.layer_history),
            ("重做", lambda: self.layer_history(True)),
        )
        if self.kind != "road":
            fit = tk.BooleanVar(value=self.fit_layers)

            def switch():
                try:
                    self.update_layers(self.strata, self.active_stratum, fit.get())
                except ValueError as e:
                    fit.set(self.fit_layers)
                    messagebox.showwarning("贴层网格", str(e), parent=self.win)

            tk.Checkbutton(
                panel, text="贴层网格  /  按各层行数划分", variable=fit, command=switch, bg="white"
            ).pack(anchor="w")
        note = tk.Label(
            panel,
            bg="white",
            fg="#345875",
            font=("Microsoft YaHei UI", -13),
            anchor="w",
            justify="left",
        )
        note.pack(fill="x", padx=7, pady=3)

        def select(e=None):
            if not tree.selection() or self.busy:
                return
            self.active_stratum = int(tree.selection()[0])
            item = self.strata[self.active_stratum]
            text = f"{item.get('law', LAWS[0])}    E {item['young']} MPa"
            if item.get("law") != "弹性":
                text += f"\nc {item['cohesion']} kPa    φ {item['friction']}°"
            note.configure(text=text + "\n双击编辑  ·  拖动顶界控制点")
            self.draw()

        tree.bind("<<TreeviewSelect>>", select)
        tree.bind("<Double-1>", lambda e: self.edit_stratum())
        select()

    def merge_layer(self):
        i = self.active_stratum
        items = deepcopy(self.strata)
        if len(items) == 1:
            if not messagebox.askyesno(
                "恢复均质", "恢复分层前的均质材料参数？可撤销。", parent=self.win
            ):
                return
        items.pop(i)
        if items:
            items[-1]["roof"] = []
        try:
            self.update_layers(items, max(0, min(len(items) - 1, i)), self.fit_layers and bool(items))
        except ValueError as e:
            messagebox.showwarning("合并地层", str(e), parent=self.win)

    def edit_stratum(self, first=False):
        if self.busy:
            return
        i = self.active_stratum
        items = [stratum(self.raw(), "原岩", 0)] if first else deepcopy(self.strata)
        item = items[i]
        dlg = tk.Toplevel(self.win)
        dlg.title("岩层属性   /   " + item["name"])
        dlg.transient(self.win)
        dlg.grab_set()
        dlg.resizable(False, False)
        box = ttk.Frame(dlg, padding=14)
        box.pack()
        props = {
            k: tk.StringVar(value=item.get(k, self.raw().get(k, "")))
            for k in (*BOUNDS, "law", "name", "color", "rows")
        }
        library = self.base / "materials.json"
        try:
            db = json.loads(library.read_text(encoding="utf8")) if library.exists() else {}
            if not isinstance(db, dict):
                raise ValueError
        except (OSError, ValueError):
            messagebox.showwarning("材料库", "无法读取本地材料库，请检查 materials.json", parent=dlg)
            db = None
        ttk.Label(box, text="本机材料库").grid(row=0, column=0, sticky="w")
        combo = ttk.Combobox(box, values=sorted(db or {}), width=18)
        combo.grid(row=0, column=1, pady=5)
        combo.set(item["name"])

        def take(e):
            entry = (db or {}).get(combo.get())
            if not isinstance(entry, dict):
                return
            if self.kind != "road" and entry.get("law", LAWS[0]) != LAWS[0]:
                message.configure(text="边坡仅支持 Mohr-Coulomb")
                return
            for k in (*BOUNDS, "law", "color"):
                if k in entry:
                    props[k].set(entry[k])
            refresh()

        combo.bind("<<ComboboxSelected>>", take)

        def values():
            return {k: props[k].get().strip() for k in (*BOUNDS, "law", "color")}

        def save():
            name = combo.get().strip()
            try:
                if not 1 <= len(name) <= 32:
                    raise ValueError("请填写材料库名称，最多 32 字")
                data = values()
                material(data, self.kind == "road")
                if name in db and not messagebox.askyesno(
                    "材料库", f"替换材料「{name}」？", parent=dlg
                ):
                    return
                library.parent.mkdir(parents=True, exist_ok=True)
                tmp = library.with_suffix(".json.tmp")
                tmp.write_text(
                    json.dumps(dict(db, **{name: data}), ensure_ascii=False, indent=2), encoding="utf8"
                )
                tmp.replace(library)
                db[name] = data
                combo.configure(values=sorted(db))
                message.configure(text="已存到本机材料库")
            except (ValueError, OSError) as e:
                message.configure(text=str(e))

        ttk.Button(
            box, text="存入库", command=save, state="normal" if db is not None else "disabled"
        ).grid(row=0, column=2)
        ttk.Label(box, text="地层名").grid(row=1, column=0, sticky="w")
        ttk.Entry(box, textvariable=props["name"], width=21).grid(row=1, column=1)

        def color():
            c = colorchooser.askcolor(props["color"].get(), parent=dlg)[1]
            if c:
                props["color"].set(c)
                refresh()

        swatch = tk.Button(box, text="颜色", command=color, width=8, relief="flat")
        swatch.grid(row=1, column=2)
        ttk.Label(box, text="本构模型").grid(row=2, column=0, sticky="w")
        law = ttk.Combobox(
            box,
            textvariable=props["law"],
            values=LAWS if self.kind == "road" else LAWS[:1],
            state="readonly",
            width=18,
        )
        law.grid(row=2, column=1, pady=5)
        inputs = {}
        keys = {k: (title, unit) for k, title, unit, *_ in CASES[self.kind]}
        for n, k in enumerate(BOUNDS, 3):
            title, unit = keys[k]
            ttk.Label(box, text=title).grid(row=n, column=0, sticky="w")
            inputs[k] = ttk.Entry(box, textvariable=props[k], width=21, justify="right")
            inputs[k].grid(row=n, column=1, pady=2)
            ttk.Label(box, text=unit).grid(row=n, column=2)

        def refresh(e=None):
            try:
                swatch.configure(bg=props["color"].get())
            except tk.TclError:
                props["color"].set(item["color"])
            for k, w in inputs.items():
                w.configure(
                    state="disabled"
                    if props["law"].get() == "弹性" and k not in ("density", "young", "poisson")
                    else "normal"
                )

        law.bind("<<ComboboxSelected>>", refresh)
        refresh()
        if self.kind != "road":
            ttk.Label(box, text="贴层网格行数").grid(row=10, column=0, sticky="w")
            ttk.Spinbox(box, from_=1, to=24, textvariable=props["rows"], width=18).grid(
                row=10, column=1, pady=5
            )
        if i < len(items) - 1:
            ttk.Label(box, text="顶界  X, Z  (m)    /    两端水平延伸").grid(
                row=11, columnspan=3, sticky="w"
            )
            points = tk.Text(box, width=36, height=5)
            points.grid(row=12, columnspan=3, sticky="ew")
            points.insert("1.0", "\n".join(f"{x}, {z}" for x, z in item["roof"]))
        message = ttk.Label(box, foreground="#9c421a", wraplength=335)
        message.grid(row=13, columnspan=3, pady=4)

        def apply():
            try:
                item.update(
                    values(), name=props["name"].get().strip(), rows=props["rows"].get().strip()
                )
                if i < len(items) - 1:
                    line = checked_line(
                        [
                            q.replace(",", " ").replace("，", " ").split()
                            for q in points.get("1.0", "end").splitlines()
                            if q.strip()
                        ]
                    )
                    item["roof"] = [list(q) for q in line]
                self.update_layers(items, i)
                dlg.destroy()
            except ValueError as e:
                message.configure(text=str(e))

        ttk.Button(box, text="取消", command=dlg.destroy).grid(row=14, column=0)
        ttk.Button(box, text="应用", command=apply).grid(row=14, column=2)

    def start_line(self):
        if self.busy:
            return
        if self.draw_line is not None:
            self.finish_line()
            return
        if not self.param:
            self.status.configure(text="请先建立有效的几何模型")
            return
        if self.picking:
            self.toggle_points()
        self.change_view("中剖面")
        self.draw_line = []
        self.draw()
        self.status.configure(text="沿 X 方向逐点绘制顶界    |    右键完成    Esc 取消")

    def finish_line(self):
        if self.busy:
            return
        try:
            items, i = split_layers(self.raw(), [self.draw_line])
            self.update_layers(items, i)
        except ValueError as e:
            self.status.configure(text=str(e) + "    |    Esc 取消", fg="#ab4425")

    def dxf_offsets(self):
        if self.kind != "profile" or not self.param:
            return 0, 0
        surface = surface_points(self.entries["points"].get())
        return float(self.entries["margin"].get()) - surface[0][0], self.param.height / 2 - min(
            z for x, z in surface
        )

    def import_lines(self):
        if self.busy:
            return
        if not self.param:
            self.status.configure(text="请先建立有效的几何模型")
            return
        path = filedialog.askopenfilename(title="选择地层分界线", filetypes=[("DXF", "*.dxf")])
        if not path:
            return
        try:
            lines, scale = dxf_lines(path)
        except Exception as e:
            messagebox.showerror("无法读取 DXF", str(e), parent=self.win)
            return
        dlg = tk.Toplevel(self.win)
        dlg.transient(self.win)
        dlg.grab_set()
        dlg.title("DXF 分界线    /    XY 对应模型 XZ")
        box = ttk.Frame(dlg, padding=12)
        box.pack()
        ttk.Label(box, text="多选各层顶界，跳过地表线。每条线将新增一层。").pack(anchor="w")
        choices = tk.Listbox(box, selectmode="multiple", width=54, exportselection=False)
        choices.pack(fill="x", pady=6)
        for label, _ in lines:
            choices.insert("end", label)
        fields = []
        ox, oz = self.dxf_offsets()
        if self.kind == "profile":
            ttk.Label(box, text="已按当前地表折点预填平移值。请核对图纸原点。").pack(anchor="w", pady=4)
        for label, value in [
            ("比例  /  m 每图纸单位", scale or ""),
            ("X 平移  /  m", ox),
            ("Z 平移  /  m", oz),
        ]:
            row = ttk.Frame(box)
            row.pack(fill="x")
            ttk.Label(row, text=label).pack(side="left")
            w = ttk.Entry(row)
            w.insert(0, value)
            w.pack(side="right")
            fields.append(w)

        def apply():
            try:
                try:
                    factor, dx, dz = map(lambda w: float(w.get()), fields)
                except ValueError:
                    raise ValueError("请填写比例和偏移数值") from None
                if not factor > 0 or not choices.curselection():
                    raise ValueError("请选择分界线并填写正比例")
                selected = [
                    [[x * factor + dx, z * factor + dz] for x, z in lines[i][1]]
                    for i in choices.curselection()
                ]
                self.update_layers(*split_layers(self.raw(), selected))
                dlg.destroy()
            except ValueError as e:
                messagebox.showwarning("分界线", str(e), parent=dlg)

        ttk.Button(box, text="导入所选分界线", command=apply).pack(anchor="e", pady=6)

    def model_point(self, e):
        return [round((e.x - self.ox) / self.scale, 4), round((self.oy - e.y) / self.scale, 4)]

    def geology_press(self, e):
        if self.busy or self.mode or self.picking or self.angle is not None or not self.param:
            return
        if self.draw_line is not None:
            self.draw_line.append(self.model_point(e))
            self.draw()
        elif self.strata and self.selected == "rock":
            for j, (x, z) in enumerate(self.strata[self.active_stratum].get("roof", [])):
                if np.hypot(e.x - self.ox - x * self.scale, e.y - self.oy + z * self.scale) < 8:
                    self.line_drag = j
                    break

    def geology_drag(self, e):
        if self.line_drag is None:
            return self.draw_line is not None
        line = list(self.strata[self.active_stratum]["roof"])
        line[self.line_drag] = self.model_point(e)
        self.canvas.delete("ghost")
        self.canvas.create_line(
            [(self.ox + x * self.scale, self.oy - z * self.scale) for x, z in line],
            fill="#ffb029",
            width=2,
            tags="ghost",
        )
        return True

    def geology_release(self, e):
        if self.busy or self.mode or self.picking or self.angle is not None or not self.param:
            return False
        if self.draw_line is not None:
            return True
        if self.line_drag is not None:
            j, self.line_drag = self.line_drag, None
            if self.dragging:
                items = deepcopy(self.strata)
                items[self.active_stratum]["roof"][j] = self.model_point(e)
                try:
                    self.update_layers(items, self.active_stratum)
                except ValueError as exc:
                    self.draw()
                    self.status.configure(text=str(exc), fg="#ad3220")
            return True
        if self.plan and not self.dragging and e.y > 27:
            quads = preview(self.param, self.plan)
            idx = locate(quads, *self.model_point(e))
            if idx is not None:
                self.active_stratum = int(self.plan.cells(quads[idx : idx + 1])[0])
                if self.selected != "rock":
                    self.focus_node("rock")
                else:
                    self.editor("rock")
                return True
        return False

    def draw_geology(self, pt, polys, error):
        c = self.canvas
        if error:
            self.alert.configure(text="分层无效，计算已禁用   |   " + error)
        elif self.plan:
            mode = "贴层网格" if self.fit_layers else "按单元中心分层"
            count = int((self.plan.cells(polys) == self.active_stratum).sum() * 2)
            hint = "请对比不同网格下的安全系数" if self.kind != "road" else "示例参数仅供演示"
            self.alert.configure(
                text=f"{mode}    |    {self.strata[self.active_stratum]['name']}  ·  {count:,} 单元    |    {hint}"
            )
            for k, l in enumerate(reversed(self.plan.layers)):
                y = 48 + k * 21
                c.create_rectangle(39, y - 6, 51, y + 6, fill=l.color, outline=self.ink)
                c.create_text(
                    58, y, text=l.name, fill=self.ink, anchor="w", font=("Microsoft YaHei UI", -13)
                )
        if self.angle is not None:
            return
        if self.strata and self.selected == "rock" and not self.picking:
            points = self.strata[self.active_stratum].get("roof", [])
            if points:
                c.create_line([pt(*p) for p in points], fill="#ffce68", width=2, dash=(5, 3))
                for x, z in points:
                    a, b = pt(x, z)
                    c.create_rectangle(a - 4, b - 4, a + 4, b + 4, fill="#ffce68", outline="#43372d")
        if self.draw_line is not None:
            self.alert.configure(
                text="单击添加分界点    |    右键完成    Esc 取消    |    两端水平延伸"
            )
            if len(self.draw_line) > 1:
                c.create_line([pt(*p) for p in self.draw_line], fill="#ffaf25", width=2)
            for x, z in self.draw_line:
                a, b = pt(x, z)
                c.create_oval(a - 4, b - 4, a + 4, b + 4, fill="#ffaf25")
