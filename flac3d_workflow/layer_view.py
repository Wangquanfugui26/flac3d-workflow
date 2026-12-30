"""Transient material visibility and picking for geometry previews."""

import tkinter as tk

import numpy as np

from .viewport import hex_color, rgb


def swatch(color, visible):
    image = tk.PhotoImage(width=36, height=16)
    image.put("#546c80", to=(1, 1, 15, 15))
    image.put("#087c74" if visible else "white", to=(2, 2, 14, 14))
    if visible:
        for x, y in [(4, 7), (5, 8), (6, 9), (7, 10), (8, 9), (9, 8), (10, 7), (11, 6), (12, 5)]:
            image.put("white", to=(x, y - 1, x + 1, y + 1))
    image.put("#647586", to=(20, 1, 34, 15))
    image.put(color, to=(21, 2, 33, 14))
    return image


class LayerView:
    def setup_layer_tree(self):
        t = self.tree
        self.layer_icons = {}
        t.tag_configure("off", foreground="#687d8e")
        t.bind("<Button-1>", self.tree_press)
        t.bind("<Double-1>", self.tree_edit)
        t.bind("<Button-3>", self.tree_menu)
        for seq, action in [
            ("<space>", "toggle"),
            ("<Key-i>", "only"),
            ("<Key-a>", "all"),
            ("<Key-f>", "fit"),
        ]:
            t.bind(seq, lambda e, a=action: None if e.state & 0xC else self.layer_key(a))

    def sync_layer_tree(self):
        t = self.tree
        nodes = [f"stratum{i}" for i in reversed(range(len(self.strata)))]
        if tuple(nodes) != t.get_children("rock"):
            height = 189 + 26 * min(len(nodes), 4)
            # Keep space for the property editor on smaller screens.
            self.sidebar.sash_place(0, 0, min(height, max(189, self.sidebar.winfo_height() - 250)))
            t.delete(*t.get_children("rock"))
            t.item("rock", open=True)
            for key in nodes:
                t.insert("rock", "end", key)
        colors = {s["color"] for s in self.strata}
        self.layer_icons = {key: im for key, im in self.layer_icons.items() if key[0] in colors}
        for i, s in enumerate(self.strata):
            visible = i not in self.hidden_layers
            k = s["color"], visible
            if k not in self.layer_icons:
                self.layer_icons[k] = swatch(*k)
            t.item(
                f"stratum{i}",
                text=" " + s["name"],
                image=self.layer_icons[k],
                tags=() if visible else ("off",),
            )

    def layer_node(self, key):
        if key and key.startswith("stratum"):
            return int(key[7:])
        return None

    def tree_press(self, e):
        if self.busy:
            return "break"
        i = self.layer_node(self.tree.identify_row(e.y))
        if i is not None and self.tree.identify_element(e.x, e.y).endswith("image"):
            self.tree.focus_set()
            self.layer_action("toggle", i)
            return "break"

    def tree_edit(self, e):
        i = self.layer_node(self.tree.identify_row(e.y))
        if i is None:
            return
        if not self.busy and not self.tree.identify_element(e.x, e.y).endswith("image"):
            self.active_stratum = i
            self.edit_stratum()
        return "break"

    def tree_menu(self, e):
        i = self.layer_node(self.tree.identify_row(e.y))
        if i is None or self.busy:
            return
        menu = tk.Menu(self.tree, tearoff=False)
        self.layer_commands(menu, i)
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.destroy()

    def layer_commands(self, menu, i):
        actions = [
            ("显示本层" if i in self.hidden_layers else "隐藏本层", "toggle"),
            ("仅看本层", "only"),
            ("定位本层", "fit"),
            ("全部显示", "all"),
        ]
        for name, action in actions:
            menu.add_command(label=name, command=lambda a=action: self.layer_action(a, i))

    def layer_key(self, action):
        selection = self.tree.selection()
        i = self.layer_node(selection[0]) if selection else None
        if i is not None:
            self.layer_action(action, i)
            return "break"

    def layer_action(self, action, index=None):
        if self.busy or not self.strata:
            return
        i = self.active_stratum if index is None else index
        if not 0 <= i < len(self.strata):
            return
        if self.draw_line is not None or self.line_drag is not None:
            self.status.configure(text="请先完成分界线或按 Esc 取消")
            return
        if self.picking:
            self.toggle_points()
        hidden = set(self.hidden_layers)
        if action == "only":
            hidden = set(range(len(self.strata))) - {i}
        elif action == "toggle":
            hidden.symmetric_difference_update({i})
        elif action == "all":
            hidden.clear()
        elif action == "fit":
            hidden.discard(i)
        if len(hidden) == len(self.strata):
            self.status.configure(text="至少保留一层可见。选择其他地层或点击“全部显示”。")
            return
        if hidden != self.hidden_layers:
            self.hidden_layers = hidden
            self.solid = None
            self.sync_layer_tree()
        self.active_stratum = i
        key = f"stratum{i}"
        if self.tree.selection() != (key,):
            self.focus_node(key)
        self.editor("rock")
        self.show(0)
        if action == "fit":
            self.locate_layer(i)
        self.status.configure(
            text="几何预览    /    显隐不影响计算    ·    空格 显隐    I 隔离    A 全部    F 定位"
        )

    def locate_layer(self, index):
        # Top and bottom views may show no face of an interior layer.
        if self.angle is not None and self.plan and index not in self.preview_hits.values():
            self.change_view("正视 −Y")
        coords = [self.face_coords(item) for item, owner in self.preview_hits.items() if owner == index]
        if not coords:
            return
        points = np.array(coords).reshape(-1, 2)
        size = np.array([self.canvas.winfo_width(), self.canvas.winfo_height()])
        step = min((size - 140) / np.maximum(np.ptp(points, axis=0), 1e-9))
        zoom = min(30, max(0.25, self.zoom * step))
        shift = (points.min(0) + points.max(0) - size) / 2
        self.pan = ((self.pan - shift) * (zoom / self.zoom)).tolist()
        self.zoom = zoom
        self.draw()

    def reset_visibility(self):
        if self.hidden_layers:
            self.hidden_layers = set()
            self.solid = None
            self.sync_layer_tree()

    def layer_at(self, x, y):
        if self.mode or not self.plan or y < 27:
            return None
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):
            if item in self.cube_hits:
                return None
            if item in self.legend_hits:
                return self.legend_hits[item]
            slot = self.face_at(item, x, y)
            if slot in self.preview_hits:
                return self.preview_hits[slot]
        return None

    def preview_colors(self):
        colors = [layer.color for layer in self.plan.layers]
        if self.selected == "rock" and self.active_stratum not in self.hidden_layers:
            background = rgb(self.colors[0])
            for i, color in enumerate(colors):
                if i != self.active_stratum:
                    colors[i] = hex_color(0.55 * rgb(color) + 0.45 * background)
        return colors
