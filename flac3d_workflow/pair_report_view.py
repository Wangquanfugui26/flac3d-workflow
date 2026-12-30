"""Native review and export of a paired calculation."""

from io import BytesIO
import tkinter as tk
from tkinter import ttk, filedialog

from .pair_report import COLUMNS, DATUM, GUIDE


class ReportWindow:
    def __init__(self, parent, report, spec=None):
        self.report = report
        self.spec = spec
        self.chart = None
        top = self.top = tk.Toplevel(parent)
        top.transient(parent)
        top.title("对比报告    /    " + report.title)
        top.geometry(
            f"{min(966, top.winfo_screenwidth() - 72)}x{min(665, top.winfo_screenheight() - 100)}"
        )
        top.minsize(740, 480)
        top.configure(bg="#edf1f4")
        top.bind("<Escape>", lambda _: top.destroy())
        top.grab_set()

        header = tk.Frame(top, bg="#20394c")
        header.pack(fill="x")
        tk.Label(
            header,
            text=report.title + "    /    " + report.summary,
            bg=header["bg"],
            fg="white",
            font=("Microsoft YaHei UI", -16, "bold"),
        ).pack(side="left", padx=14, pady=10)
        tk.Label(
            header, text=report.info, bg=header["bg"], fg="#d8eaf3", font=("Microsoft YaHei UI", -13)
        ).pack(side="right", padx=14)

        buttons = tk.Frame(top, bg=top["bg"])
        buttons.pack(side="bottom", fill="x", padx=12, pady=(6, 10))
        self.status = tk.Label(
            buttons,
            text=(
                f"附 M{spec.pair_chart.number} · {spec.metric}曲线。 "
                if spec and spec.pair_chart
                else ""
            )
            + "复算包内含工程参数和坐标。",
            fg="#3c5367",
            bg=top["bg"],
            anchor="w",
            justify="left",
            wraplength=360,
            font=("Microsoft YaHei UI", -13),
        )
        for title, command in (
            ("关闭", top.destroy),
            ("导出复算包…", lambda: self.save("zip")),
            ("导出报告…", lambda: self.save("html")),
        ):
            ttk.Button(buttons, text=title, command=command).pack(side="right", padx=(6, 0))
        self.status.pack(fill="x", expand=True, side="left")

        self.detail = tk.Label(
            top,
            text="",
            bg="white",
            anchor="w",
            justify="left",
            wraplength=740,
            padx=10,
            pady=7,
            font=("Microsoft YaHei UI", -13),
            fg="#254862",
        )
        self.detail.pack(side="bottom", fill="x", padx=12, pady=(6, 0))
        if report.notes:
            text = "   ".join(report.notes[:3])
            if len(report.notes) > 3:
                text += f"   另有 {len(report.notes) - 3} 条，请查看导出报告。"
            tk.Label(
                top,
                text=text,
                bg="#fff2db",
                fg="#7b3a06",
                wraplength=710,
                anchor="w",
                justify="left",
                padx=12,
                pady=6,
                font=("Microsoft YaHei UI", -13),
            ).pack(fill="x")
        self.tabs = tabs = ttk.Notebook(top)
        tabs.pack(fill="both", expand=True, padx=12, pady=(10, 0))
        self.trees = []
        style = ttk.Style(top)
        style.configure("Pair.Treeview", rowheight=28, font=("Microsoft YaHei UI", -13))
        style.configure("Pair.Treeview.Heading", font=("Microsoft YaHei UI", -13, "bold"))
        for title, rows in (
            (f"输入差异 ({len(report.changes)})", report.changes),
            ("全部输入", report.inputs),
            ("计算结果", report.results),
            (f"测点与回放 ({len(report.pair.probes)})", report.probes),
        ):
            page = ttk.Frame(tabs)
            tabs.add(page, text="  " + title + "  ")
            tree = ttk.Treeview(
                page, columns=COLUMNS, show="headings", style="Pair.Treeview", selectmode="browse"
            )
            self.trees.append(tree)
            for i, (column, width) in enumerate(zip(COLUMNS, (125, 202, 64, 245, 245))):
                tree.heading(column, text=column, anchor="w" if i < 3 else "e")
                tree.column(
                    column, width=width, minwidth=55, anchor="w" if i < 3 else "e", stretch=i != 2
                )
            tree.tag_configure("alternate", background="#f4f7fa")
            tree.tag_configure("change", background="#fff4df", foreground="#833a05")
            tree.tag_configure("gap", foreground="#a52c1d")
            bar = ttk.Scrollbar(page, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            tree.pack(fill="both", expand=True)
            for i, row in enumerate(rows):
                tag = "alternate" if i % 2 else "normal"
                if rows is report.inputs and row.changed:
                    tag = "change"
                if "无对应单元" in (row.a, row.b):
                    tag = "gap"
                tree.insert("", "end", values=row.cells(), tags=(tag,))
            if not rows:
                ttk.Label(
                    page,
                    text="列出的有效输入相同" if rows is report.changes else "请回到中剖面布设测点",
                ).place(relx=0.5, rely=0.5, anchor="center")
            tree.bind("<<TreeviewSelect>>", lambda _: self.show_detail())
        tabs.bind("<<NotebookTabChanged>>", lambda _: self.show_detail())
        self.show_detail()

    def show_detail(self):
        index = self.tabs.index("current")
        tree = self.trees[index]
        if tree.selection():
            group, field, unit, a, b = tree.item(tree.selection()[0], "values")
            unit = "  " + unit if unit else ""
            text = f"{group}   /   {field}{unit}      ·      A    {a}      /      B    {b}"
        else:
            text = (
                DATUM,
                DATUM,
                "平衡与强度折减结果单独列出。回放步数用于对齐采样，不代表物理时间。",
                GUIDE,
            )[index]
        self.detail.configure(text=text)

    def save(self, kind):
        title = "复算包" if kind == "zip" else "对比报告"
        path = filedialog.asksaveasfilename(
            parent=self.top,
            title="导出" + title,
            filetypes=[(title, "*." + kind)],
            defaultextension="." + kind,
            initialfile=self.report.title + "-" + title + "." + kind,
        )
        if not path:
            return
        try:
            if not path.lower().endswith("." + kind):
                raise ValueError("文件名需以 ." + kind + " 结尾")
            if self.spec and self.spec.pair_chart and self.chart is None:
                from .figures import figure

                fig = figure(self.spec, 150, self.spec.frame, chart=True)
                try:
                    buf = BytesIO()
                    fig.savefig(buf, format="png", dpi=150)
                    self.chart = buf.getvalue()
                finally:
                    fig.clear()
            self.report.save(path, self.chart)
            self.status.configure(text="已导出" + title, fg="#007963")
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            self.status.configure(text="导出失败   " + str(exc)[:100], fg="#a52c1d")
