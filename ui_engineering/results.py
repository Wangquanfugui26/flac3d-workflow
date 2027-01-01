"""Read-only view of 0.20 data. A result never changes when an input is edited in Tk."""

from pathlib import Path
from functools import lru_cache

from flac3d_workflow.comparison_view import read_result
from flac3d_workflow.core.comparison import Pair
from flac3d_workflow.core.probes import sample, locate, write_pair_csv
from flac3d_workflow.core.section import cut_axis
from flac3d_workflow.cut_view import plane_coordinate
from flac3d_workflow.motion import displaced
from flac3d_workflow.viewport import LAYERS, UNITS, RAMPS, palette
from flac3d_workflow.workspace import read_workspace
from strength import changed_layer
from flac3d_workflow.study import write_atomic, save_json
from flac3d_workflow.pair_report import PairReport

from matplotlib import colormaps
from matplotlib.colors import to_hex

SAFE_RAMPS = {"Cividis": "cividis", "Viridis": "viridis", "Magma": "magma"}
# Discrete categories are also named in the legend and the inspector.
STATE_RGB = ("#dae4ed", "#67869e", "#0072b2", "#f2c547", "#bc5394")


@lru_cache(maxsize=64)
def ramp_table(name, n):
    cm = colormaps[SAFE_RAMPS[name]]
    return tuple(to_hex(cm(i / (n - 1))) for i in range(n))


SPECTRUM = (
    "#334799",
    "#256ecc",
    "#009eca",
    "#11bcaa",
    "#85cf80",
    "#f5e16f",
    "#ffa54c",
    "#ed573a",
    "#a42c46",
)
FIELDS = list(zip(LAYERS, UNITS))
COLORS = ("#1674c6", "#cb620f")


def label(i):
    name, unit = FIELDS[i]
    return f"{name}  ({unit})" if unit else name


def title(c):
    return c.raw.get("name") or ("地下巷道" if c.road else "边坡")


def key_value(c):
    return f"移近量   {c.value():.3f} mm" if c.road else f"Fs   {c.value():.5f}"


def tail(c):
    """Read bounded excerpts only. Skip the long numeric zone exports."""
    out = []
    for name in ("initial", "excavate") if c.road else ("bound", "replay"):
        file = c.path / (name + ".log")
        if not file.is_file():
            continue
        with file.open("rb") as f:
            first = f.read(128 * 1024)
            if f.seek(0, 2) > len(first):
                f.seek(-min(f.tell() - len(first), 32768), 2)
                first += b"\n...\n" + f.read()
        rows = [
            x.strip()[:235]
            for x in first.decode("utf8", "replace").splitlines()
            if x.strip() and not x.startswith(("Z,", "S,", "N,", "G,", "P,"))
        ]
        out.extend(
            [name + ".log    /    日志节选", *rows[:16], *rows[-8:]]
            if len(rows) > 24
            else [name + ".log", *rows]
        )
    return "\n".join(out) or "工作区未附求解日志。可从「项目」打开原计算目录查看日志。"


class Session:
    def __init__(self, source):
        self.source = source
        self.index = 0
        self.field = 0
        self.frame = -1
        self.edges = False
        self.factor = 0.0
        self.cut = False
        self.axis = "Y"
        self.pct = 50
        self.high = True
        self.ramp = "Cividis"
        self.divisions = 32
        self.limits = {}
        self.orientation = (26, 19)
        self.selected = None
        self.probe = -1
        self.points = []
        paths = [Path(p) for p in source["files"]]
        self.workspace = len(paths) == 1 and paths[0].suffix.lower() == ".fwz"
        if self.workspace:
            state, self.cases, self.pair = read_workspace(paths[0])
            self.index = state["active"]
            self.field = state["layer"]
            self.frame = state["frame"] if state["mode"] == 2 else -1
            self.edges = state["mesh"]
            self.factor = {"自动": -1.0, "原形": 0.0}.get(state["factor"], None)
            if self.factor is None:
                self.factor = float(state["factor"])
            self.points = list(state["probes"])
            self.probe = state["point"]
            self.ramp = state["ramp"]
            self.custom = state["custom"]
            self.divisions = state["divisions"]
            self.limits = {int(k): v for k, v in state["limits"].items()}
            self.orientation = state["camera"]["angle"] or (0, 0)
            plane = state["camera"].get("cut")
            if plane:
                self.cut = True
                self.high = plane["keep_high"]
                self.pct = plane["percent"]
                self.axis = plane["axis"]
            elif state["camera"]["angle"] is None:
                self.cut = True
        else:
            self.cases = [read_result(p) for p in paths]
            for c in self.cases:
                c.check()
            self.pair = Pair(*self.cases) if len(paths) == 2 else None
            self.index = len(paths) - 1
            self.points = list(self.pair.probes if self.pair else self.case.raw.get("probes", []))
            for point in source.get("points", []):
                if point not in self.points:
                    self.points.append(point)
            self.probe = 0 if self.points else -1
        self.strength_layer = None
        if self.pair:
            self.pair.probes = self.points
            if self.workspace:
                self.strength_layer = changed_layer(*self.cases)
                if self.strength_layer is not None:
                    self.pair.labels = ("原工况", "新工况")
                    if source.get("comparison") or state.get("qt_strength_compare"):
                        self.ramp = "Cividis"
                    if source.get("comparison"):
                        self.cases[1].path = paths[0].parent
        # No global references to result arrays after closing a project.
        self._cut = lru_cache(maxsize=4)(self._make_cut)
        self._samples = lru_cache(maxsize=32)(self._sample)
        self._logs = lru_cache(maxsize=2)(lambda i: tail(self.cases[i]))

    @property
    def case(self):
        return self.cases[self.index]

    @property
    def step(self):
        if self.frame < 0:
            return "开挖终态" if self.case.road else "终态"
        return f"第 {int(self.case.data['steps'][self.frame])} 步"

    @property
    def magnification(self):
        if self.factor >= 0:
            return self.factor
        return (self.pair.auto if self.pair else self.case.motion["auto"])[int(self.frame >= 0)]

    def _make_cut(self, index, axis, pct, high):
        c = self.cases[index]
        pos = plane_coordinate(c.volume, c.motion, axis, pct)
        return cut_axis(c.motion, axis, pos, high)

    def surface(self):
        return self._cut(self.index, self.axis, self.pct, self.high) if self.cut else self.case.volume

    def points3d(self):
        return displaced(self.surface(), self.case.motion, self.frame, self.magnification)

    def values(self):
        m = self.surface()
        if self.field == 4:
            return m["stress"][self.frame]
        data = m["final"] if self.frame < 0 else m["values"][self.frame]
        return data[:, self.field]

    def scale(self):
        if self.field == 2:
            return list(STATE_RGB), (-0.5, 4.5)
        ranges = self.pair.ranges if self.pair else self.case.motion["cut_ranges"]
        lo, hi = self.limits.get(self.field, ranges[self.frame < 0][self.field])
        if self.ramp in SAFE_RAMPS:
            return ramp_table(self.ramp, self.divisions), (lo, hi if hi > lo else lo + 1e-10)
        stops = {"工程谱": SPECTRUM, "自定义": getattr(self, "custom", SPECTRUM), **RAMPS}[self.ramp]
        return palette(stops, self.divisions), (lo, hi if hi > lo else lo + 1e-10)

    def _sample(self, index, x, z):
        c = self.cases[index]
        return sample(c.data, c.motion, (x, z))

    def traces(self):
        if self.probe < 0:
            return []
        return [self._samples(i, *self.points[self.probe]) for i in range(len(self.cases))]

    def add_probe(self):
        if self.selected is None:
            raise ValueError("请先在模型上单击单元")
        xyz = self.surface()["centers"][self.selected]
        p = [float(xyz[0]), float(xyz[2])]
        if locate(self.case.data["xy"], *p) is None:
            raise ValueError("该面的中心沿 Y 投影到空洞，请选择其他面")
        if p not in self.points:
            self.points.append(p)
        self.probe = self.points.index(p)

    def export(self, path):
        if self.pair and path.suffix.lower() in (".html", ".zip"):
            PairReport(self.pair, self.frame).save(path)
        elif path.suffix.lower() == ".csv" and self.probe >= 0 and self.pair:
            write_atomic(
                path, lambda stream: write_pair_csv(stream, self.pair, self.probe), encoding="utf-8-sig"
            )
        elif path.suffix.lower() == ".json":
            save_json(path, {"kind": self.case.kind, "params": {**self.case.raw, "probes": self.points}})
        else:
            raise ValueError("文件类型不匹配")

    def release(self):
        self._cut.cache_clear()
        self._samples.cache_clear()
        self._logs.cache_clear()
