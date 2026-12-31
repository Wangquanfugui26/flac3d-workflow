"""Native A/B result switching within one orthographic viewport."""

import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog

import numpy as np

from .cases import CASES, prepare
from .core.comparison import Result, Pair, RESULT_UNITS
from .geology import read_strata
from .motion import read_motion
from .viewport import read_volume


def validate_project(kind, raw):
    if kind not in CASES or not isinstance(raw, dict):
        raise ValueError("工程类型或参数无效")
    prepare(kind, raw)
    probes = raw.get("probes", [])
    if not isinstance(probes, list) or any(
        not isinstance(point, list) or len(point) != 2 or not all(np.isfinite(float(v)) for v in point)
        for point in probes
    ):
        raise ValueError("测点坐标无效")
    name = raw.get("name", "")
    if not isinstance(name, str) or "\x00" in name:
        raise ValueError("工程名称无效")


def read_result(path):
    """Read and check a candidate archive before changing the current workspace."""
    path = Path(path)
    info = json.loads((path / "inputs.json").read_text(encoding="utf8"))
    stats = json.loads((path / "summary.json").read_text(encoding="utf8"))
    kind, raw = info["kind"], info["params"]
    validate_project(kind, raw)
    with np.load(path / "section.npz", allow_pickle=False) as src:
        data = {key: src[key] for key in ("xy", "steps", "values", "final")}
    n = stats["zones"] // 2
    if (
        data["xy"].shape != (n, 4, 2)
        or data["final"].shape != (n, 4)
        or data["values"].shape != (31, n, 4)
        or data["steps"].shape != (31,)
        or not all(np.isfinite(v).all() for v in data.values())
    ):
        raise ValueError("剖面记录不完整")
    for v in (data["final"], data["values"]):
        if np.any((v[..., 2] < 0) | (v[..., 2] > 4)) or np.any(v[..., :2] < 0):
            raise ValueError("Invalid field data")
    if np.any(data["xy"].max(axis=(0, 1)) <= 0):
        raise ValueError("Invalid geometry")
    vol = read_volume(path / "surface.npz")
    motion = read_motion(path / "motion.npz", data, vol, stats["zones"])
    if "brick_format" in stats and (stats["brick_format"] != 1 or not motion or "bricks" not in motion):
        raise ValueError("体单元索引缺失或版本不支持")
    read_strata(path, raw, motion, data, vol)
    if stats.get("result_units", RESULT_UNITS) != RESULT_UNITS:
        raise ValueError("结果单位不匹配，请核对坐标、位移和竖向应力")
    record = Result(path, kind, raw, data, stats, vol, motion)
    if "brick_format" in stats:
        record.check()
    return record


class ComparisonView:
    def setup_comparison(self, viewport):
        self.pair = None
        self.active_case = 0
        self.compare_label = tk.StringVar(value="工况对比…    F8")
        self.pair_bar = bar = tk.Frame(viewport, bg="#e0e9ee")
        self.pair_buttons = []
        for i in range(2):
            btn = tk.Button(
                bar,
                width=20,
                bd=0,
                relief="flat",
                pady=5,
                cursor="hand2",
                font=("Microsoft YaHei UI", -13, "bold"),
                command=lambda j=i: self.switch_case(j),
            )
            btn.pack(side="left", fill="x", expand=True, padx=2, pady=3)
            self.pair_buttons.append(btn)
        self.delta = tk.Label(bar, bg=bar["bg"], fg="#203953", font=("Microsoft YaHei UI", -13))
        self.delta.pack(side="left", padx=7)
        ttk.Button(bar, text="结束对比", width=10, command=self.end_comparison).pack(
            side="right", padx=4
        )

    def open_pair_report(self):
        from .pair_report_view import ReportWindow
        from .pair_report import PairReport

        if self.busy:
            return
        if not self.pair:
            self.status.configure(text="请先按 F8 配对两份计算结果，再按 F9 查看报告")
            return
        self.stop()
        try:
            report = PairReport(self.pair, self.frame)
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            self.status.configure(text="无法生成对比报告    ·    " + str(exc)[:120], fg="#a52c1d")
            return
        return ReportWindow(self.win, report, self.capture() if self.pair.probes else None)

    def pair_letter(self):
        return "AB"[self.active_case]

    def list_companions(self):
        menu = self.compare_recent
        menu.delete(0, "end")
        menu.add_command(label="浏览计算目录…", command=self.choose_companion)
        if self.data is None:
            return
        first = self.pair.cases[0].path if self.pair else self.folder
        for item in sorted(
            self.base.glob("*/summary.json"), key=lambda p: p.stat().st_mtime, reverse=True
        )[:20]:
            path = item.parent
            if path.resolve() != first.resolve():
                menu.add_command(
                    label=path.name, command=lambda folder=path: self.compare_result(folder)
                )

    def choose_companion(self):
        path = filedialog.askdirectory(
            title="选择对照工况 B 的计算目录", initialdir=self.base, parent=self.win
        )
        if path:
            self.compare_result(Path(path))

    def current_result(self):
        full = self.cut_source if self.cut_source is not None else self.volume
        return Result(
            self.folder, self.kind, self.raw(), self.data, self.stats, full, self.motion, self.project
        )

    def compare_result(self, path=None):
        if self.busy:
            return
        if self.data is None:
            self.status.configure(text="请先打开或计算工况 A，再按 F8 选择对照工况 B")
            return
        self.stop()
        if path is None:
            if self.pair:
                self.switch_case(1 - self.active_case)
            else:
                self.choose_companion()
            return
        try:
            primary = (
                self.pair.cases[0] if self.pair and self.active_case == 1 else self.current_result()
            )
            # Preserve temporary measurements when the operator replaces B.
            candidate = Pair(primary, read_result(path), points=self.pair.probes if self.pair else None)
        except Exception as exc:
            self.status.configure(text="无法对比    ·    " + str(exc)[:120], fg="#a52c1d")
            return
        if self.dirty and not self.leave():
            return
        if not self.mode:
            self.show(1)
        if self.pair and self.active_case == 1:
            self.switch_case(0)
        candidate.cases[0] = self.current_result()
        self.bind_pair(candidate, 0)
        self.note("对比 A    " + primary.path.name + "    /    B    " + candidate.cases[1].path.name)
        self.switch_case(1)

    def bind_pair(self, pair, active):
        self.pair = pair
        self.active_case = active
        self.compare_label.set("切换工况 A / B    F8")
        anchor = self.cut_bar if self.cut_source is not None else self.canvas
        self.pair_bar.pack(side="top", fill="x", before=anchor)

    def refresh_pair(self):
        if not self.pair:
            return
        for i, (btn, case) in enumerate(zip(self.pair_buttons, self.pair.cases)):
            value = f"{case.value():.3f} mm" if case.road else f"Fs {case.value():.5f}"
            btn.configure(text=f"{'AB'[i]}   {self.pair.labels[i]}    {value}")
            self.mark(btn, i == self.active_case)
        self.delta.configure(text=self.pair.summary(self.mode == 2))

    def install_result(self, case):
        self.project, self.folder = case.project, case.path
        self.data, self.stats, self.volume, self.motion = (
            case.data,
            case.stats,
            case.volume,
            case.motion,
        )
        self.metric.configure(values=self.metric_names(self.motion is not None))

    def switch_case(self, index):
        if self.busy or not self.pair or self.active_case == index:
            return
        self.stop()
        cut = None
        if self.cut_source is not None:
            self.apply_cut()
            if self.cut_source is not None:
                cut = (self.volume["cut_axis"], self.cut_slider.get(), self.volume["keep_high"])
        self.pair.cases[self.active_case] = self.current_result()
        case = self.pair.cases[index]
        mode, angle, view = self.mode, self.angle, self.view.get()
        factor, metric = self.factor.get(), self.metric.get()
        self.active_case = index
        self.form(case.kind, raw=case.raw, swapping=True)
        self.install_result(case)
        self.metric.set(metric)
        self.factor.set(factor)
        self.angle = angle
        self.view.set(view)
        self.show(mode)
        if cut:
            axis, percent, high = cut
            self.open_cut(percent, high, axis=axis)
        self.status.configure(
            text=f"工况 {self.pair_letter()}    /    {case.path.name}    ·    共用视角、色阶和变形倍数    ·    F8 切换",
            fg="#00796e",
        )

    def end_comparison(self, *, redraw=True):
        if self.pair is None:
            return
        self.pair = None
        self.active_case = 0
        self.pair_bar.pack_forget()
        self.sync_points()
        self.compare_label.set("工况对比…    F8")
        if redraw:
            self.editor_result()
            self.draw()
            self.status.configure(
                text="已结束对比，保留当前工况    /    " + self.folder.name, fg="#00796e"
            )
