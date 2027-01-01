"""Qt controls for submitting one current case or an exported input to FLAC3D."""

from datetime import datetime
import json, os, shutil, sys
from pathlib import Path

from PySide6 import QtCore as C, QtWidgets as W
from solve_worker import validate_input
from strength import COMPARISON, save_comparison
from controls import icon, case_id
from flac3d_workflow.study import write_atomic
import math

HOME = Path.home() / "FLAC3D-Workflow"
RUNS = HOME / "qt-runs"


def valid_console(p):
    return bool(
        p
        and p.is_file()
        and p.suffix.lower() == ".exe"
        and p.name.lower().startswith("flac3d")
        and "console" in p.stem.lower()
    )


def configured_console():
    choices = [os.getenv("FLAC3D_CONSOLE")]
    for p in (HOME / "console.txt",):
        if p.is_file():
            try:
                choices.append(p.read_text(encoding="utf-8-sig").strip())
            except (OSError, UnicodeError):
                pass
    choices.append(shutil.which("flac3d700_console.exe"))
    return next((Path(x).resolve() for x in choices if x and valid_console(Path(x))), None)


def run_item(folder):
    marker = folder / "qt-run.json"
    if not marker.is_file() or not (folder / "summary.json").is_file():
        return None
    try:
        raw = json.loads(marker.read_text(encoding="utf8"))
        if (
            not isinstance(raw, dict)
            or raw.get("origin") not in ("A", "B")
            or not isinstance(raw.get("name"), str)
        ):
            return None
        points = raw["points"]
        if not isinstance(points, list) or any(
            not isinstance(p, list)
            or len(p) != 2
            or not all(type(x) in (int, float) and math.isfinite(x) for x in p)
            for p in points
        ):
            return None
        compare = raw.get("comparison") is True and (folder / COMPARISON).is_file()
        return dict(
            files=[str(folder / COMPARISON if compare else folder)],
            origin=raw["origin"],
            points=points,
            name=raw["name"],
            run=True,
            comparison=compare,
        )
    except (OSError, ValueError, KeyError, OverflowError):
        return None


def recent_runs():
    try:
        markers = sorted(RUNS.glob("*/qt-run.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [entry for p in markers[:12] if (entry := run_item(p.parent))]
    except OSError:
        return []


class Solve(C.QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.ui = owner
        self.executable = configured_console()
        self.root = RUNS
        self.proc = None
        self.last = None
        self.variant = None
        self.folder = None
        self.lines = []
        self.owner = None
        self.lock = None
        self.buffer = b""
        self.elapsed = C.QElapsedTimer()
        self.pulse = C.QTimer(self)
        self.pulse.setInterval(1000)
        self.pulse.timeout.connect(self.status)

    @property
    def busy(self):
        return self.proc is not None

    def configure(self):
        if self.busy:
            return False
        path, _ = W.QFileDialog.getOpenFileName(
            self.ui,
            "选择本机 FLAC3D 控制台",
            str(self.executable or HOME),
            "FLAC3D (flac3d*console*.exe)",
        )
        if not path:
            return False
        if not valid_console(Path(path)):
            self.ui.msg("控制台路径无效，请选择 flac3d700_console.exe")
            return False
        self.executable = Path(path)
        self.ui.msg(f"本次会话使用 {path}")
        return True

    def activate(self):
        if self.busy:
            self.confirm_stop()
        else:
            self.current()

    def current(self):
        a = self.ui
        if self.busy or not a.s:
            return
        if a.strength.dirty:
            a.strength.review()
            return
        case = a.s.case
        origin = case_id(a.s, a.s.index)
        ident = "工况 " + origin
        self.start(
            case.kind, case.raw, ident + "  " + str(case.raw.get("name") or case.kind), a.s.points, origin
        )

    def file(self):
        if self.busy:
            return
        a = self.ui
        f, _ = W.QFileDialog.getOpenFileName(a, "选择已导出的工程输入", str(HOME), "工程输入 (*.json)")
        if not f:
            return
        try:
            doc = json.loads(Path(f).read_text(encoding="utf-8-sig"))
            kind, raw = doc["kind"], doc["params"]
            validate_input(kind, raw)
        except Exception as exc:
            a.msg(f"输入文件无效，未启动求解   ·   {exc}")
            return
        question = W.QMessageBox.question(
            a,
            "从输入计算",
            f"用 FLAC3D 计算{'巷道' if kind == 'road' else '边坡'}工程 {Path(f).name}？\n结果保存在新目录。当前画面会保留到校验完成。",
        )
        if question == W.QMessageBox.Yes:
            self.start(kind, raw, Path(f).name, raw.get("probes", []))

    def start(self, kind, raw, label, points, origin="A", variant=None):
        if self.busy:
            return False
        a = self.ui
        try:
            validate_input(kind, raw)
            if not valid_console(self.executable) and not self.configure():
                a.msg("未选择有效的 FLAC3D 控制台，未启动计算")
                return False
            self.root.mkdir(parents=True, exist_ok=True)
            now = datetime.now()
            folder = self.root / f"{kind}-{now:%Y%m%d-%H%M%S-%f}"
            payload = json.dumps(
                dict(
                    kind=kind,
                    params=raw,
                    folder=str(folder),
                    executable=str(self.executable),
                    owner=os.getpid(),
                ),
                allow_nan=False,
            ).encode("ascii")
            lock = C.QLockFile(str(self.root / "active.lock"))
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                a.msg("无法取得求解锁，请检查其他 Qt 窗口是否正在计算及目录权限")
                return False
        except Exception as exc:
            a.msg("未启动求解   ·   " + str(exc))
            return False
        self.variant = variant
        self.lock = lock
        self.folder = folder
        self.kind = kind
        self.origin = origin
        self.name = ("巷道" if kind == "road" else "边坡") + f" {origin} · {now:%m%d %H%M%S}"
        if variant:
            self.name = f"边坡对比 · {now:%m%d %H%M%S}"
        self.points = [list(p) for p in points]
        self.owner = (a.current, a.s.index)
        self.finished_ok = False
        self.cancel_requested = False
        self.failure = ""
        self.lines = []
        self.buffer = b""
        self.last = "running"
        self.proc = proc = C.QProcess(self)
        proc.setWorkingDirectory(str(self.root))
        proc.started.connect(lambda: self.send(proc, payload))
        proc.readyReadStandardOutput.connect(self.read)
        proc.errorOccurred.connect(self.process_error)
        proc.finished.connect(self.finished)
        self.elapsed.start()
        self.step = "正在启动 FLAC3D"
        a.goto("求解")
        a.bottom_tab("日志", True)
        self.log(f"{label}   ·   {self.executable}")
        self.log(f"新目录  {folder}")
        self.log("求解期间视口显示原结果，校验通过后自动切换。")
        self.status()
        self.pulse.start()
        proc.start(
            str(Path(sys.executable).with_name("python.exe")),
            ["-I", "-B", "-u", str(Path(__file__).with_name("solve_worker.py"))],
        )
        return True

    def send(self, proc, data):
        if proc is self.proc:
            if self.cancel_requested:
                proc.kill()
            else:
                proc.write(data)
                proc.closeWriteChannel()

    def status(self):
        if self.busy:
            self.ui.msg(f"{self.step}   ·   {self.elapsed.elapsed() // 1000} s   ·   视口保留原结果")

    def log(self, text):
        row = f"{datetime.now():%H:%M:%S}  {text}"
        self.lines.append(row)
        if self.ui.log.isVisible():
            self.ui.log.appendPlainText(row)

    def read(self):
        if not self.proc:
            return
        self.buffer += bytes(self.proc.readAllStandardOutput())
        while b"\n" in self.buffer:
            row, self.buffer = self.buffer.split(b"\n", 1)
            if not row.strip():
                continue
            try:
                event, text = json.loads(row)
            except (ValueError, UnicodeError):
                self.log(row.decode("utf8", "replace")[:300])
                continue
            if event == "error":
                self.failure = text
            elif event == "completed":
                self.finished_ok = True
                text = f"后端完成归档   ·   {text} 个单元"
            elif event == "stage":
                self.step = text
                self.status()
            self.log(text)

    def process_error(self, error):
        if self.proc and error == C.QProcess.FailedToStart:
            self.failure = self.proc.errorString()
            self.finished(-1, C.QProcess.CrashExit)

    def finished(self, code, status):
        if not self.proc:
            return
        self.pulse.stop()
        self.read()
        a = self.ui
        proc, self.proc = self.proc, None
        diagnostic = bytes(proc.readAllStandardError()).decode("utf8", "replace").strip()
        proc.deleteLater()
        self.lock.unlock()
        self.lock = None
        a.update_tools()
        if self.cancel_requested:
            try:
                self.folder.with_suffix(".stop").unlink(missing_ok=True)
            except OSError:
                pass
            self.last = "cancelled"
            return self.retain("已停止本次求解，保留原结果")
        if code or status != C.QProcess.NormalExit or not self.finished_ok:
            self.last = "error"
            return self.retain(
                "计算未通过   ·   " + (self.failure or diagnostic[-350:] or f"进程退出码 {code}")
            )
        meta = dict(name=self.name, origin=self.origin, points=self.points)
        target = self.folder
        if self.variant:
            from flac3d_workflow.comparison_view import read_result

            try:
                if self.owner != (a.current, a.s.index):
                    raise ValueError("原工况已切换")
                target = save_comparison(
                    self.folder, a.s.case, read_result(self.folder), self.variant, self.points
                )
                meta["comparison"] = True
                self.log("已保存 A/B 对比工作区   ·   " + str(target))
            except Exception as exc:
                self.last = "error"
                return self.retain(f"新结果已另存，未自动配对   ·   {exc}")
        item = dict(files=[str(target)], run=True, **meta)
        old = a.current
        a.catalog.append(item)
        a.library.addItem(self.name)
        if not a.switch_source(len(a.catalog) - 1):
            detail = a.foot.text()
            a.catalog.pop()
            a.library.removeItem(a.library.count() - 1)
            a.library.setCurrentIndex(old)
            self.last = "error"
            return self.retain(detail)
        self.last = "done"
        self.owner = (a.current, a.s.index)
        seconds = self.elapsed.elapsed() / 1000
        self.log(f"已载入计算结果  ·  {seconds:.1f} s")
        if self.variant:
            self.log(a.s.pair.summary(False))
        try:
            write_atomic(
                self.folder / "qt-run.json",
                lambda f: json.dump(meta, f, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            self.log(f"结果已保存，但最近计算索引未写入   ·   {exc}")
        a.msg(f"FLAC3D 完成   ·   {self.name}   ·   {a.s.case.stats['zones']:,} 单元   ·   {seconds:.1f} s")
        if self.variant:
            a.msg(f"计算完成    ·    {a.s.pair.summary(False)}    ·    F8 切换 A/B 云图")
        a.foot.setToolTip(str(self.folder))

    def retain(self, text):
        self.log(text)
        a = self.ui
        a.goto("求解")
        a.bottom_tab("日志", True)
        a.msg(text)

    def transcript(self):
        if self.busy:
            return "\n".join(self.lines)
        a = self.ui
        archive = a.s._logs(a.s.index)
        if self.owner == (a.current, a.s.index):
            return (
                "\n".join(self.lines) + "\n\n" + ("原结果日志\n" if self.last != "done" else "") + archive
            )
        return archive

    def confirm_stop(self):
        current = self.proc
        if not current:
            return
        reply = W.QMessageBox.question(
            self.ui,
            "停止本次计算",
            "确定停止这次计算？\n原结果会保留，未完成目录不会载入。",
            W.QMessageBox.Yes | W.QMessageBox.No,
            W.QMessageBox.No,
        )
        if current is self.proc and reply == W.QMessageBox.Yes:
            self.cancel()

    def cancel(self):
        if self.proc and self.proc.state() != C.QProcess.NotRunning:
            self.cancel_requested = True
            self.step = "正在停止本次求解"
            if os.name == "nt":
                try:
                    self.folder.with_suffix(".stop").touch()
                except OSError:
                    self.cancel_requested = False
                    self.step = "无法写入停止请求，仍在求解"
                    self.log(self.step)
            else:
                self.proc.kill()

    def sync(self):
        a = self.ui
        b = a.commands["solve"]
        busy = self.busy
        a.strength.setEnabled(not busy)
        title = (
            "停止计算"
            if busy
            else "复制并计算"
            if a.strength.dirty
            else "计算工况 " + "AB"[a.s.index]
            if a.s.pair
            else "开始计算"
        )
        b.setText(title)
        b.setToolTip("只停止本窗口本次计算" if busy else title + "   ·   FLAC3D   F5")
        b.setAccessibleName(b.toolTip())
        b.setIcon(icon("stop" if busy else "run"))
        a.library.setEnabled(not busy)
        for w in a.ab:
            w.setEnabled(not busy)
        for key in ("open", "import", "geometry", "material", "density"):
            a.commands[key].setEnabled(not busy)
        for action in a.extra_actions.values():
            action.setEnabled(not busy)
