"""Parameter management for parametric FLAC3D modeling."""

from dataclasses import dataclass, field
from typing import Any, Iterator
import itertools
import json


@dataclass
class ParamSet:
    """A single parameter set (one combination of parameter values)."""
    params: dict[str, Any] = field(default_factory=dict)
    label: str = ""

    def get(self, key: str, default: Any = None) -> Any:
        return self.params.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.params[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.params[key] = value

    def to_dict(self) -> dict:
        return {"label": self.label, "params": self.params}


class ParamManager:
    """Manages parameter grids for batch solving."""

    def __init__(self) -> None:
        self._param_defs: dict[str, list[Any]] = {}
        self._param_sets: list[ParamSet] = []

    def add_param(self, name: str, values: list[Any]) -> "ParamManager":
        """Add a parameter with its possible values."""
        self._param_defs[name] = values
        return self

    def build_grid(self) -> "ParamManager":
        """Build Cartesian product of all parameter combinations."""
        if not self._param_defs:
            return self

        names = list(self._param_defs.keys())
        value_lists = [self._param_defs[n] for n in names]

        self._param_sets = []
        for combo in itertools.product(*value_lists):
            ps = ParamSet(params=dict(zip(names, combo))
                         )
            ps.label = "_".join(f"{n}={v}" for n, v in zip(names, combo))
            self._param_sets.append(ps)

        return self

    @property
    def param_sets(self) -> list[ParamSet]:
        return self._param_sets

    @property
    def total_combinations(self) -> int:
        return len(self._param_sets)

    def __iter__(self) -> Iterator[ParamSet]:
        return iter(self._param_sets)

    def __len__(self) -> int:
        return len(self._param_sets)

    def to_dict(self) -> dict:
        return {
            "param_defs": self._param_defs,
            "param_sets": [ps.to_dict() for ps in self._param_sets],
        }

    def save(self, filepath: str) -> None:
        """Save parameter grid to JSON file."""
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)

    @classmethod
    def load(cls, filepath: str) -> "ParamManager":
        """Load parameter grid from JSON file."""
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        pm = cls()
        pm._param_defs = data.get("param_defs", {})
        pm._param_sets = [
            ParamSet(params=ps["params"], label=ps.get("label", ""))
            for ps in data.get("param_sets", [])
        ]
        return pm

    @classmethod
    def from_yaml(cls, filepath: str) -> "ParamManager":
        """Load parameter grid from YAML file."""
        import yaml
        with open(filepath, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        pm = cls()
        if isinstance(data, dict):
            for key, values in data.items():
                if isinstance(values, list):
                    pm.add_param(key, values)
                else:
                    pm.add_param(key, [values])
        pm.build_grid()
        return pm