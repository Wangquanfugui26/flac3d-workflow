"""Interpret English FLAC3D 7 console output for ratio-average solves."""
import re
from typing import Optional

_SOLVE = re.compile(r"^(?:flac3d>\s*)?model\s+solve\b", re.I | re.M)
_ERROR = re.compile(r"^[ \t]*\*{3}(?!\*)", re.M)
_CYCLE = re.compile(r"^--- (?:Global cycle limit|Limit cycles)\b", re.I | re.M)
_QUIT = re.compile(r"^flac3d>\s*program\s+quit\b", re.I | re.M)
_RATIO = re.compile(
    r"^--- Limit ratio-average [^\n]*?mech\s+Zone\s+Main\s*"
    r"\((\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)\)", re.M | re.I
)


def classify_log(log: str, returncode: int) -> tuple[str, Optional[float]]:
    if returncode or _ERROR.search(log):
        return "solver_error", None
    stages = _SOLVE.split(log)
    if len(stages) == 1 or not re.match(r"\s*ratio-average\b", stages[-1], re.I):
        return "completed", None
    final = stages[-1]
    if _CYCLE.search(final):
        return "cycle_limit", None
    stop = _RATIO.search(final)
    if stop and _QUIT.search(final, stop.end()):
        return "converged", float(stop.group(1))
    return "incomplete", None
