"""Explicit, in-process solver registration. No plugin discovery or path imports."""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from ..core import SolverResult


@dataclass(frozen=True)
class Backend:
    templates: tuple[str, ...]
    default_script: str
    generate: Callable[[str, dict, Path], None]
    solve: Callable[[str, Path, Optional[str], int], SolverResult]
    batch: Optional[Callable[[str, Iterable[dict], Path, Optional[str], int], dict]] = None
    fos: Optional[Callable[[dict, Path, str, float, int], dict]] = None
    fields: Optional[Callable[[Path, Path, str, str, float, int], dict]] = None
    workstation: Optional[Callable[[str, dict, Path, str, Callable[[str], None]], dict]] = None
    study_case: Optional[Callable[..., dict]] = None

    def require(self, command: str, template: Optional[str] = None) -> None:
        if command not in (
            "generate",
            "solve",
            "batch",
            "fos",
            "fields",
            "workstation",
            "study_case",
        ) or not callable(getattr(self, command)):
            raise ValueError(f"Unsupported solver operation: {command}")
        if template is not None and template not in self.templates:
            raise ValueError(f"Unsupported template: {template}")


def _flac3d() -> Backend:
    from .flac3d import backend

    return backend


_factories = {"flac3d": _flac3d}


def register(name: str, factory: Callable[[], Backend]) -> None:
    if not name.isidentifier() or name in _factories or not callable(factory):
        raise ValueError(f"Invalid or duplicate solver: {name}")
    _factories[name] = factory


def available() -> tuple[str, ...]:
    return tuple(sorted(_factories))


def resolve(name: str = "flac3d") -> Backend:
    if name not in _factories:
        raise ValueError(f"Unknown solver: {name}")
    return _factories[name]()
