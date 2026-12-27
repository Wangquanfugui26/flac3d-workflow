"""Shared slope inputs in SI units with angles in degrees."""
import math
from dataclasses import asdict, dataclass, fields
from typing import Mapping


@dataclass(frozen=True)
class SlopeSpec:
    height: float = 30.
    angle: float = 45.
    width: float = 60.
    depth: float = 20.
    cohesion: float = 25000.
    friction: float = 30.
    dilation: float = 0.
    tensile: float = 0.
    density: float = 2500.
    young: float = 1e7
    poisson: float = .25
    converge_ratio: float = 1e-5
    max_steps: int = 10000
    mesh_scale: int = 1

    @classmethod
    def from_mapping(cls, params: Mapping) -> "SlopeSpec":
        if not isinstance(params, Mapping) or not all(isinstance(k, str) for k in params):
            raise ValueError("Expected named slope parameters")
        unknown = set(params) - {item.name for item in fields(cls)}
        if unknown:
            raise ValueError(f"Unknown slope parameters: {sorted(unknown)}")
        return cls(**params)

    def __post_init__(self):
        p = asdict(self)
        for key, value in p.items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{key} must be a finite number")
        if min(p[k] for k in ("height", "width", "depth", "young", "density")) <= 0:
            raise ValueError("Dimensions, density and Young's modulus must be positive")
        if not (0 < p["angle"] < 90 and -1 < p["poisson"] < .5
                and 0 <= p["dilation"] <= p["friction"] < 90
                and min(p["cohesion"], p["tensile"]) >= 0):
            raise ValueError("Invalid slope angle or material properties")
        if not (0 < p["converge_ratio"] < 1 and type(p["max_steps"]) is int
                and p["max_steps"] > 0):
            raise ValueError("Invalid solve limits")
        scale = p["mesh_scale"]
        if type(scale) is not int or not 1 <= scale <= 3:
            raise ValueError("mesh_scale must be 1, 2 or 3")
        if math.radians(self.angle) == 0 or self.run >= self.width:
            raise ValueError("Width must exceed horizontal slope run")

    @property
    def run(self) -> float:
        return self.height / math.tan(math.radians(self.angle))

    @property
    def bench(self) -> float:
        return (self.width - self.run) / 2
