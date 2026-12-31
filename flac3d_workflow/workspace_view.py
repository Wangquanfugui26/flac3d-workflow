"""Restore a complete result view, including temporary comparison probes."""

from pathlib import Path
from tkinter import filedialog
from zipfile import BadZipFile

from .workspace import FLAGS, read_workspace, save_workspace


class WorkspaceView:
    def snapshot(self):
        if not self.mode or self.data is None:
            raise ValueError("请先打开云图或回放。仅保存模型参数可用 Ctrl+S。")
        camera = self.camera_state()
        if camera is None:
            raise ValueError("当前剖切不可用")
        cases = list(self.pair.cases) if self.pair else [None]
        cases[self.active_case] = self.current_result()
        state = dict(
            format="flac3d-workflow/1",
            count=len(cases),
            active=self.active_case,
            mode=self.mode,
            frame=self.slider.get(),
            layer=self.layer,
            factor=self.factor.get(),
            camera=camera,
            probes=self.view_points,
            point=self.point.current(),
            metric=self.metric.get(),
            colors=self.colors,
            mesh_color=self.mesh_color,
            pattern=self.pattern,
            ramp=self.ramp,
            custom=self.custom,
            divisions=self.divisions,
            limits={str(k): v for k, v in self.limits.items()},
            picking=self.picking,
        )
        for k in FLAGS:
            if k != "picking":
                state[k] = getattr(self, k).get()
        return state, cases

    def save_analysis(self, path=None):
        if self.busy:
            return False
        self.stop()
        try:
            state, cases = self.snapshot()
            if not path:
                directory = self.base / "projects"
                directory.mkdir(parents=True, exist_ok=True)
                path = filedialog.asksaveasfilename(
                    parent=self.win,
                    title="保存分析工作区",
                    initialdir=directory,
                    initialfile=("双工况对比" if self.pair else self.name.get()) + ".fwz",
                    filetypes=[("分析工作区", "*.fwz")],
                    defaultextension=".fwz",
                )
                if not path:
                    return False
            self.status.configure(text="正在保存分析工作区…")
            self.win.update_idletasks()
            save_workspace(path, state, cases)
        except Exception as exc:
            self.status.configure(text="工作区未保存    ·    " + str(exc)[:160], fg="#a52c1d")
            return False
        self.dirty = False
        self.status.configure(text="已保存分析工作区    /    " + Path(path).name, fg="#00796e")
        return True

    def open_analysis(self, path):
        if self.busy:
            return False
        try:
            self.status.configure(text="正在核对工作区数据…")
            self.win.update_idletasks()
            state, records, pair = read_workspace(path)
        except Exception as exc:
            reason = "文件不完整或已损坏" if isinstance(exc, BadZipFile) else str(exc)[:120]
            self.status.configure(text="无法打开工作区，保留当前工程    ·    " + reason, fg="#a52c1d")
            return False
        if not self.leave():
            return False
        self.stop()
        if self.picking:
            self.toggle_points()
        case = records[state["active"]]
        self.form(case.kind, raw=case.raw)
        self.install_result(case)
        if pair:
            self.bind_pair(pair, state["active"])
        # Restore view-local choices without rewriting the user's preference file.
        self.colors, self.custom = tuple(state["colors"]), tuple(state["custom"])
        self.mesh_color = state["mesh_color"]
        self.pattern, self.ramp = state["pattern"], state["ramp"]
        self.divisions = state["divisions"]
        self.limits = {int(k): tuple(v) for k, v in state["limits"].items()}
        for key in FLAGS:
            if key != "picking":
                getattr(self, key).set(state[key])
        self.factor.set(state["factor"])
        self.metric.set(state["metric"])
        self.sync_points()
        if self.view_points:
            self.point.current(state["point"])
        self.slider.set(state["frame"])
        self.layer = state["layer"]
        self.show(state["mode"])
        if state["picking"]:
            self.toggle_points()
        if not self.apply_camera(state["camera"]):
            return False
        self.note("工作区    /    " + Path(path).name)
        self.status.configure(text="已恢复分析工作区    /    " + Path(path).name, fg="#00796e")
        return True
